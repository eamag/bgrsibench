"""Engine-neutral baselines that play only through gameapi on the seat view (Rust games).

- random: uniform legal action.
- greedy: one-step lookahead on the running score margin (ties broken at random).
- mcts_low: UCT with a fixed number of iterations (config `mcts_simulations`, so it does not depend on machine
  load); each iteration draws a fresh sample of the hidden information (gameapi.redraw), descends the tree,
  plays a random rollout to the end and backs up the result (+1/0/-1) for the seat that chose each move.
- mcts_high: the same UCT with mcts_high_multiplier x the mcts_low iterations (config [harness]
  `mcts_high_multiplier`, default 5), the stronger public rung .
"""

from __future__ import annotations

import math
import random
from typing import Any

import gameapi


class GenericRandomBot:
    def __init__(self, game_name: str, player_id: int, seed: int, data_dir: str = ""):
        self.rng = random.Random(seed)

    def act(self, obs: dict[str, Any]) -> int:
        return self.rng.choice(obs["legal_actions"])


class GenericGreedyBot:
    def __init__(self, game_name: str, player_id: int, seed: int, data_dir: str = ""):
        self.me = int(player_id)
        self.rng = random.Random(seed)

    def act(self, obs: dict[str, Any]) -> int:
        state = obs["state"]
        best, best_v = [], -math.inf
        for a in obs["legal_actions"]:
            sim = gameapi.copy(state)
            gameapi.step(sim, a)
            v = gameapi.score_margin(sim, self.me)
            if gameapi.is_terminal(sim):
                v += 1000.0 * gameapi.result(sim, self.me)
            if v > best_v + 1e-9:
                best, best_v = [a], v
            elif abs(v - best_v) <= 1e-9:
                best.append(a)
        return self.rng.choice(best)


class _Node:
    __slots__ = ("player", "children", "untried", "n", "w")

    def __init__(self, player: int, legal: list[int]):
        self.player = player
        self.children: dict[int, _Node] = {}
        self.untried = list(legal)
        self.n = 0
        self.w = 0.0


class GenericMCTSBot:
    C = 1.4

    def __init__(
        self,
        game_name: str,
        player_id: int,
        seed: int,
        data_dir: str = "",
        iterations: int | None = None,
    ):
        self.me = int(player_id)
        self.rng = random.Random(seed)
        if iterations is None:
            from harness.config import get_game_limits, load_config

            iterations = int(
                get_game_limits(game_name, load_config()).get("mcts_simulations", 100)
            )
        self.iterations = int(iterations)

    def act(self, obs: dict[str, Any]) -> int:
        legal = obs["legal_actions"]
        if len(legal) == 1:
            return legal[0]
        root_state = obs["state"]
        root = _Node(self.me, legal)
        rng = self.rng
        for _ in range(self.iterations):
            sim = gameapi.redraw(root_state, self.me)
            node, path = root, []
            # Selection / expansion. Children are keyed by action; in a resampled world an action of the tree
            # may be illegal, in which case the iteration stops there and rolls out from the current state.
            while True:
                if gameapi.is_terminal(sim):
                    break
                cur_legal = gameapi.legal_actions(sim)
                untried = (
                    [a for a in node.untried if a in cur_legal] if node.untried else []
                )
                if untried:
                    a = rng.choice(untried)
                    node.untried.remove(a)
                    player = gameapi.current_player(sim)
                    gameapi.step(sim, a)
                    nxt = [] if gameapi.is_terminal(sim) else gameapi.legal_actions(sim)
                    child = _Node(player, nxt)
                    node.children[a] = child
                    path.append(child)
                    node = child
                    break
                options = [(a, c) for a, c in node.children.items() if a in cur_legal]
                if not options:
                    break
                log_n = math.log(node.n + 1)
                a, child = max(
                    options,
                    key=lambda ac: (
                        (ac[1].w / ac[1].n if ac[1].n else 0.0)
                        + self.C * math.sqrt(log_n / (ac[1].n + 1e-9))
                    ),
                )
                gameapi.step(sim, a)
                path.append(child)
                node = child
            # Rollout.
            while not gameapi.is_terminal(sim):
                gameapi.step(sim, rng.choice(gameapi.legal_actions(sim)))
            rets = gameapi.returns(sim)
            root.n += 1
            for nd in path:
                nd.n += 1
                nd.w += rets[nd.player]
        best = max(root.children.items(), key=lambda ac: ac[1].n, default=(None, None))[
            0
        ]
        return best if best is not None else rng.choice(legal)


class GenericMCTSHighBot(GenericMCTSBot):
    """mcts_high for Rust games: the generic UCT with mcts_high_multiplier x the mcts_low iterations
    (config [harness] mcts_high_multiplier, default 5)."""

    def __init__(
        self,
        game_name: str,
        player_id: int,
        seed: int,
        data_dir: str = "",
        iterations: int | None = None,
    ):
        if iterations is None:
            from harness.baselines._strength import mcts_high_multiplier
            from harness.config import get_game_limits, load_config

            base = int(
                get_game_limits(game_name, load_config()).get("mcts_simulations", 100)
            )
            iterations = base * mcts_high_multiplier()
        super().__init__(game_name, player_id, seed, data_dir, iterations=iterations)


GENERIC_BASELINES = {
    "random": GenericRandomBot,
    "greedy": GenericGreedyBot,
    "mcts_low": GenericMCTSBot,
    "mcts_high": GenericMCTSHighBot,
}
