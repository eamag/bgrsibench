"""Fast search operations for TAG bots (engine-side child expansion and playouts).

TAG search through the per-call path (gameapi/botapi: copy + legal_actions + step per node)
costs 15-25 microseconds per node, dominated by the full Java state copy and by crossing
Python/JPype for every primitive call. This module moves the per-node work into the JVM:

    from tag_games import fastops

    # Depth-1/expectimax lookahead: every legal action applied in one call.
    ex = fastops.children(obs["state"])
    for i, child in enumerate(ex.states):  # child == i-th legal action applied
        ex.terminal(i)                 # child ended the game?
        ex.current_player(i)           # whose turn it is there
        ex.score(i, player_id)         # engine score of player_id in child i
        ex.result(i, player_id)        # +1 win / -1 loss / 0 draw-or-ongoing in child i

    # Recurse: children are ordinary states - feed them back to any engine helper.
    ex2 = fastops.children(ex.states[best])

    # Flat Monte-Carlo / MCTS rollouts: determinise + try action + random playout, one call.
    info = fastops.redraw_playout(obs["state"], me, action_idx=a, seed=s)
    info["terminal"], info["scores"], info["results"]   # final state of the rollout

    # Random playout from any state (works on a copy by default):
    info = fastops.playout(ex.states[0], seed=s)

API summary
-----------
children(state, max_children=0, heuristic_for=None) -> Expansion
    Bulk child generation. `state` may be a tag_games TAGState (e.g. obs["state"]) or a raw
    Java AbstractGameState. Applies every legal action (or the first `max_children`) to a
    fast copy of the state, inside the JVM, and returns the child states plus per-child
    terminal/current-player/score/result (and optionally the engine heuristic) without any
    further per-child Python->Java calls. Children[i] corresponds to legal action index i,
    in the same order as gameapi.legal_actions(state).

child(state, action_idx) -> TAGState
    One fast child (copy + apply action_idx). Equivalent to
    gameapi.copy(state) + gameapi.step(copy, action_idx), but cheaper.

copy_fast(state) -> TAGState
    A fast independent copy of the state (no action applied). Same semantics as
    state.copy(), except per-player chess timers are shared dummies: game rules never read
    them (only the framework increments them), so nothing a bot can observe differs.

playout(state, seed=None, max_ticks=0, heuristic_for=None, in_place=False) -> dict
    Uniform random rollout. Rolls a fast copy of `state` (or `state` itself with
    in_place=True) with every action sampled uniformly from the legal list - the same
    policy as the flat_mc baseline and the harness' random referee - until the game ends
    or `max_ticks` ticks elapse (default cap 5000; 0 = default). Returns a dict with
    "terminal" (bool), "ticks" (int), "scores" (list per player), "results" (list per
    player: +1/-1/0), and "heuristic" if requested.

redraw_playout(state, player_id, action_idx=None, seed=None, max_ticks=0,
               heuristic_for=None) -> dict
    The flat-Monte-Carlo inner loop in one call: redraw a fresh information-set
    determinization of `state` from player_id's perspective (exactly like
    gameapi.redraw, including the Sushi Go / Love Letter seat fixes), optionally apply
    legal action `action_idx`, then random-playout to the end. Returns the playout dict.

Correctness contract
---------------------
- children/child/copy_fast produce states equivalent to copy() + next(): the same states
  are reached, in the same order, with the same chance outcomes. The ONLY deviation:
  per-player chess timers are shared dummy objects instead of copies. Game rules never
  read timer values (the framework only increments them), and timers are excluded from
  state equality, so legality, scores, results, hidden information and RNG streams are
  unaffected. All existing entry points (computeAvailableActions, next, copy,
  copy(playerId)) and the referee seat-copy path are untouched.
- Playouts sample uniformly from computeAvailableActions, like the harness and flat_mc.
  Sampling uses Java's java.util.Random seeded by `seed`: the same seed replays the same
  playout (on the same state), but the stream is Java's LCG, not Python's Mersenne
  Twister - a seed shared with a Python-side random.choice loop will NOT replay it.

Performance (measured on this machine, M5 Pro; see
scratch/delegated_fixes_20261127/tag_fastops_REPORT.md for the full benchmark):
sustained depth-2/3 lookahead rose from 63k/52k/55k/69k nodes/s (SushiGo/MonopolyDeal/
ColtExpress/Dominion, per-call path) to well beyond that with fastops, and a
redraw_playout costs one JVM call instead of ~25 Python steps.
"""

from __future__ import annotations

import random
from typing import Any

import jpype

from tag_games.core import TAGGame, TAGState, ensure_jvm

_FASTOPS = None


def _fastops():
    """Lazily load the Java FastOps class (requires the JVM from tag_games.core)."""
    global _FASTOPS
    if _FASTOPS is None:
        ensure_jvm()
        _FASTOPS = jpype.JClass("core.FastOps")
    return _FASTOPS


def _resolve(state: Any) -> TAGState:
    """Accept a TAGState, a TAGGame referee, or a raw Java AbstractGameState."""
    if isinstance(state, TAGState):
        return state
    if isinstance(state, TAGGame):
        return TAGState(state.state, state.fm, state.gt)
    # Raw Java AbstractGameState: build a forward model for it (same as tag_games.botapi).
    ensure_jvm()
    gt = state.getGameType()
    fm = gt.createForwardModel(state.getGameParameters(), state.getNPlayers())
    return TAGState(state, fm, gt)


class Expansion:
    """Bulk child-generation result.

    Attributes:
        states: list[TAGState] - child states, states[i] = state after legal action i.
        n: int - number of children materialised.
        n_total: int - total legal actions before any max_children cap.
    Typed per-child accessors (all read from one pre-fetched Java array, no extra calls):
        terminal(i), current_player(i), score(i, player_id), result(i, player_id),
        heuristic(i) (only when generated with heuristic_for).
    """

    def __init__(
        self,
        states: list,
        info: list,
        n_players: int,
        stride: int,
        n_total: int,
        has_heuristic: bool,
    ):
        self.states = states
        self.n = len(states)
        self.n_total = n_total
        self._info = info
        self._stride = stride
        self._np = n_players
        self._heur = has_heuristic

    def terminal(self, i: int) -> bool:
        return self._info[i * self._stride] == 1.0

    def current_player(self, i: int) -> int:
        return int(self._info[i * self._stride + 1])

    def score(self, i: int, player_id: int) -> float:
        return self._info[i * self._stride + 2 + int(player_id)]

    def result(self, i: int, player_id: int) -> float:
        return self._info[i * self._stride + 2 + self._np + int(player_id)]

    def heuristic(self, i: int) -> float:
        if not self._heur:
            raise ValueError("Expansion was created without heuristic_for")
        return self._info[i * self._stride + 2 + 2 * self._np]

    def __len__(self) -> int:
        return self.n


def children(
    state: Any, max_children: int = 0, heuristic_for: int | None = None
) -> Expansion:
    """Apply every legal action to a fast copy of the state, in the JVM, in one call.

    Args:
        state: a tag_games TAGState (e.g. obs["state"]), a TAGGame, or a raw Java state.
        max_children: if > 0, only the first that many legal actions are materialised
            (for very wide action spaces, e.g. Dominion buy phases).
        heuristic_for: if not None, also return child.getHeuristicScore(heuristic_for)
            (the engine's game-specific heuristic) per child; see Expansion.heuristic.

    Returns:
        Expansion; states[i] is the state after legal action i (same order as
        gameapi.legal_actions(state)), with per-child terminal/current-player/score/result.
    """
    ts = _resolve(state)
    res = _fastops().expand(
        ts.raw,
        ts.fm,
        int(max_children),
        -1 if heuristic_for is None else int(heuristic_for),
    )
    states = [
        TAGState(res.children[i], ts.fm, ts._gt) for i in range(int(res.nChildren))
    ]
    info = list(res.info)
    return Expansion(
        states,
        info,
        int(res.nPlayers),
        int(res.stride),
        int(res.nActionsTotal),
        bool(res.hasHeuristic),
    )


def child(state: Any, action_idx: int) -> TAGState:
    """One fast child: copy + apply the legal action at action_idx (see module docstring)."""
    ts = _resolve(state)
    return TAGState(_fastops().child(ts.raw, ts.fm, int(action_idx)), ts.fm, ts._gt)


def copy_fast(state: Any) -> TAGState:
    """A fast independent copy of the state (no per-player timer copies; see docstring)."""
    ts = _resolve(state)
    return TAGState(_fastops().copyFast(ts.raw), ts.fm, ts._gt)


def _info_dict(
    info: list, n_players: int, has_heuristic: bool, heuristic_for: int
) -> dict:
    d = {
        "terminal": info[0] == 1.0,
        "ticks": int(info[1]),
        "scores": [float(x) for x in info[2 : 2 + n_players]],
        "results": [float(x) for x in info[2 + n_players : 2 + 2 * n_players]],
    }
    if has_heuristic:
        d["heuristic"] = float(info[2 + 2 * n_players])
        d["heuristic_for"] = int(heuristic_for)
    return d


def playout(
    state: Any,
    seed: int | None = None,
    max_ticks: int = 0,
    heuristic_for: int | None = None,
    in_place: bool = False,
) -> dict:
    """Uniform random rollout from `state` (see module docstring for details).

    Args:
        state: state to roll out from (TAGState / TAGGame / raw Java state).
        seed: seed for the action-sampling RNG (java.util.Random). None draws a fresh
            random seed. The same seed replays the same playout from the same state.
        max_ticks: tick budget for the rollout; 0 uses the engine default (5000).
        heuristic_for: if not None, also return getHeuristicScore(heuristic_for).
        in_place: if True the rollout consumes `state` itself; by default a fast copy
            is rolled and `state` is left untouched.

    Returns:
        dict with "terminal", "ticks", "scores" (per player), "results" (per player,
        +1/-1/0), and "heuristic" if requested.
    """
    if seed is None:
        seed = random.getrandbits(63)
    ts = _resolve(state)
    h = -1 if heuristic_for is None else int(heuristic_for)
    if in_place:
        raw = ts.raw
    else:
        raw = _fastops().copyFast(ts.raw)
    info = list(_fastops().playout(raw, ts.fm, int(seed), int(max_ticks), h))
    return _info_dict(info, int(raw.getNPlayers()), h >= 0, h if h >= 0 else -1)


def redraw_playout(
    state: Any,
    player_id: int,
    action_idx: int | None = None,
    seed: int | None = None,
    max_ticks: int = 0,
    heuristic_for: int | None = None,
) -> dict:
    """Flat-Monte-Carlo inner loop in one call: redraw, optionally apply action, roll out.

    Redraws a fresh information-set determinization of `state` from player_id's
    perspective (exactly gameapi.redraw semantics, including the Sushi Go and Love
    Letter seat fixes), applies legal action `action_idx` if given, then runs a uniform
    random playout (see playout()). The redrawn state is consumed; `state` is untouched.

    Returns: the playout dict (see playout()).
    """
    if seed is None:
        seed = random.getrandbits(63)
    ts = _resolve(state)
    h = -1 if heuristic_for is None else int(heuristic_for)
    view = ts.redraw(int(player_id))  # TAGState.redraw -> _seat_copy (with seat fixes)
    if action_idx is None:
        info = list(_fastops().playout(view.raw, view.fm, int(seed), int(max_ticks), h))
    else:
        info = list(
            _fastops().playoutAfter(
                view.raw, view.fm, int(action_idx), int(seed), int(max_ticks), h
            )
        )
    n_players = int(view.raw.getNPlayers())
    return _info_dict(info, n_players, h >= 0, h if h >= 0 else -1)


__all__ = [
    "Expansion",
    "children",
    "child",
    "copy_fast",
    "playout",
    "redraw_playout",
]
