"""Seat views for OpenSpiel games.

`OSState` wraps a pyspiel state that one seat may look at and step freely. For perfect-information games it is
a clone of the real state. For imperfect-information games everything the seat has not seen is resampled
consistently with what it has seen (`resample_seat_view`), so `raw.history()` and every string or tensor of the
view describe a sampled world, never the real one.

Chance nodes are resolved inside `step` with the view's own random generator, so a bot only ever sees decision
nodes or terminal states.
"""

from __future__ import annotations

import random
import re
from collections.abc import Callable
from typing import Any

import pyspiel


class SeatViewUnsupported(RuntimeError):
    """The game has no sound way to resample hidden information (e.g. go_fish, dark_hex)."""


# ---------------------------------------------------------------------------------------------------------------
# Resampling hidden information
# ---------------------------------------------------------------------------------------------------------------

_GIN_SUITS = "scdh"
_GIN_RANKS = "A23456789TJQK"
_GIN_CARD = re.compile(r"([A2-9TJQK])([scdh])")


def _gin_hands(state) -> list[set[int]]:
    """Parse both hands from GinRummyState.ToString (the C++ fields are not exposed to Python)."""
    text = str(state)
    i0, i1 = text.index("Player0:"), text.index("Player1:")
    blocks = [text[i0 : text.index("Stock size", i0)], text[i1:]]
    hands = []
    for block in blocks:
        cards = set()
        for rank, suit in _GIN_CARD.findall(
            block.split("\n", 1)[1] if "\n" in block else ""
        ):
            cards.add(_GIN_SUITS.index(suit) * 13 + _GIN_RANKS.index(rank))
        hands.append(cards)
    return hands


def _resample_gin_rummy(state, player: int, rng: random.Random):
    """OpenSpiel's GinRummyState::ResampleFromInfostate redeals the opponent's unknown cards but keeps the true
    action history, so `history()` and the opponent's information-state string still reveal the real deal. Rebuild
    the sample with a matching history instead: swap each real hidden card for its resampled replacement in the
    chance outcomes, then replay. Cards that move into the opponent's hand come from the stock, which has never
    appeared in the history, so the swap is a bijection on chance outcomes only."""
    sampled = state.resample_from_infostate(player, rng.random)
    opp = 1 - player
    true_hand = _gin_hands(state)[opp]
    new_hand = _gin_hands(sampled)[opp]
    out_cards = sorted(true_hand - new_hand)
    in_cards = sorted(new_hand - true_hand)
    if len(out_cards) != len(in_cards):
        raise RuntimeError("gin_rummy resample changed the opponent's hand size")
    rng.shuffle(in_cards)
    swap = {}
    for a, b in zip(out_cards, in_cards):
        swap[a], swap[b] = b, a
    game = state.get_game()
    rebuilt = game.new_initial_state()
    for pa in state.full_history():
        action = pa.action
        if pa.player == pyspiel.PlayerId.CHANCE:
            action = swap.get(action, action)
        rebuilt.apply_action(action)
    if rebuilt.information_state_string(player) != state.information_state_string(
        player
    ):
        raise RuntimeError(
            "gin_rummy seat view is inconsistent with the seat's information state"
        )
    return rebuilt


# Games whose generic ResampleFromInfostate leaks or is missing get an entry here (keyed by short game name).
_RESAMPLERS: dict[str, Callable[[Any, int, random.Random], Any]] = {
    "gin_rummy": _resample_gin_rummy,
}


def resample_seat_view(state, player: int, rng: random.Random):
    """Return a pyspiel state that `player` cannot tell apart from `state`, with every hidden detail redrawn.

    Perfect-information games: a clone. Imperfect-information games: a game-specific resampler if one is
    registered, otherwise OpenSpiel's `resample_from_infostate`; games where neither exists raise
    SeatViewUnsupported.
    """
    game = state.get_game()
    gtype = game.get_type()
    if gtype.information == pyspiel.GameType.Information.PERFECT_INFORMATION:
        return state.clone()
    if state.is_terminal():
        return state.clone()
    fn = _RESAMPLERS.get(gtype.short_name)
    if fn is not None:
        return fn(state, player, rng)
    try:
        return state.resample_from_infostate(player, rng.random)
    except pyspiel.SpielError as error:  # "not implemented"
        raise SeatViewUnsupported(f"{gtype.short_name}: {error}") from error


def seat_view_supported(game) -> bool:
    """True when `resample_seat_view` works for this game (checked on a few early states)."""
    gtype = game.get_type()
    if gtype.information == pyspiel.GameType.Information.PERFECT_INFORMATION:
        return True
    if gtype.short_name in _RESAMPLERS:
        return True
    rng = random.Random(0)
    state = game.new_initial_state()
    while state.is_chance_node():
        outcomes = [a for a, _ in state.chance_outcomes()]
        state.apply_action(rng.choice(outcomes))
    if state.is_terminal():
        return True
    try:
        state.resample_from_infostate(state.current_player(), rng.random)
        return True
    except Exception:
        return False


def uniform_chance_size(game) -> int:
    # This port numbers all equally likely ordered rolls consecutively at every chance node.
    return (
        game.max_chance_outcomes()
        if game.get_type().short_name == "tag_cant_stop"
        else 0
    )


def _resolve_chance(state, rng: random.Random, uniform_size: int = 0) -> None:
    while state.is_chance_node():
        if uniform_size:
            state.apply_action(rng.randrange(uniform_size))
        else:
            outcomes, probs = zip(*state.chance_outcomes())
            state.apply_action(rng.choices(outcomes, weights=probs)[0])


# ---------------------------------------------------------------------------------------------------------------
# The seat view handed to bots
# ---------------------------------------------------------------------------------------------------------------


class OSState:
    """A steppable OpenSpiel state seen from one seat. Same method names as tag_games.TAGState.

    `raw` is the underlying pyspiel.State (a clone or a resample: safe to inspect and mutate). Action ids are
    OpenSpiel's own action ids.
    """

    __slots__ = ("_state", "_rng", "_uniform_chance_size")

    def __init__(
        self,
        pyspiel_state,
        rng: random.Random | None = None,
        uniform_size: int | None = None,
    ):
        self._state = pyspiel_state
        self._rng = rng if rng is not None else random.Random()
        self._uniform_chance_size = (
            uniform_chance_size(pyspiel_state.get_game())
            if uniform_size is None
            else uniform_size
        )
        _resolve_chance(self._state, self._rng, self._uniform_chance_size)

    # engine-native access ----------------------------------------------------------------------------------
    @property
    def raw(self):
        """The pyspiel.State of this view."""
        return self._state

    @property
    def game(self):
        return self._state.get_game()

    def history(self) -> list[int]:
        return list(self._state.history())

    def information_state_string(self, player: int) -> str:
        return self._state.information_state_string(int(player))

    def observation_string(self, player: int) -> str:
        return self._state.observation_string(int(player))

    # engine-neutral API ------------------------------------------------------------------------------------
    def copy(self) -> OSState:
        return OSState(self._state.clone(), self._rng, self._uniform_chance_size)

    def redraw(self, player_id: int) -> OSState:
        """A fresh sample of everything `player_id` cannot see (a copy for perfect-information games)."""
        return OSState(
            resample_seat_view(self._state, int(player_id), self._rng),
            self._rng,
            self._uniform_chance_size,
        )

    def legal_actions(self) -> list[int]:
        if self._state.is_terminal():
            return []
        return list(self._state.legal_actions())

    def action_name(self, action: int) -> str:
        return self._state.action_to_string(self._state.current_player(), int(action))

    def action_names(self) -> dict[int, str]:
        return {a: self.action_name(a) for a in self.legal_actions()}

    def action_descriptions(self) -> list[str]:
        return [self.action_name(a) for a in self.legal_actions()]

    def step(self, action: int) -> None:
        """Apply `action` in place, then resolve any chance nodes that follow."""
        self._state.apply_action(int(action))
        _resolve_chance(self._state, self._rng, self._uniform_chance_size)

    def is_terminal(self) -> bool:
        return bool(self._state.is_terminal())

    def current_player(self) -> int:
        return int(self._state.current_player())

    def returns(self) -> list[float]:
        return [float(r) for r in self._state.returns()]

    def result(self, player_id: int) -> float:
        """+1 win, -1 loss, 0 draw or game still running."""
        if not self._state.is_terminal():
            return 0.0
        r = self._state.returns()
        p = int(player_id)
        mine, other = r[p], max(r[q] for q in range(len(r)) if q != p)
        return 1.0 if mine > other else (-1.0 if mine < other else 0.0)

    def score(self, player_id: int) -> float:
        """OpenSpiel's running return for `player_id` (most games: 0 until the end)."""
        return float(self._state.returns()[int(player_id)])

    def score_margin(self, player_id: int) -> float:
        r = self._state.returns()
        p = int(player_id)
        return float(r[p] - r[1 - p])

    def __repr__(self) -> str:
        return f"<OSState {self.game.get_type().short_name} p={self.current_player()} terminal={self.is_terminal()}>"
