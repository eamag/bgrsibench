"""TAG baselines: Random, OSLA (one-step lookahead), and BasicMCTS."""

from __future__ import annotations

import random
from typing import Any

import jpype

from tag_games.core import TAGState, ensure_jvm


class BaseTAGBaseline:
    """Base class for in-process TAG baselines conforming to the benchmark Bot interface."""

    def __init__(self, game_name: str, player_id: int, seed: int, data_dir: str = ""):
        self.game_name = game_name
        self.player_id = int(player_id)
        self.seed = int(seed)
        self.data_dir = data_dir
        self.java_player = None
        self._init_player()

    def _init_player(self):
        raise NotImplementedError

    def act(self, obs: dict[str, Any]) -> int:
        state = obs.get("state")
        if state is None:
            # Fallback to random if no state object
            legal = obs.get("legal_actions", [0])
            return random.choice(legal)

        ts = (
            state
            if isinstance(state, TAGState)
            else TAGState(
                state,
                state.getGameType().createForwardModel(state.getGameParameters(), 2),
            )
        )
        raw_state = ts.raw
        fm = ts.fm

        if self.java_player is not None:
            self.java_player.setForwardModel(fm)
            self.java_player.setPlayerID(self.player_id)
            self.java_player.initializePlayer(raw_state)

            acts = ts._get_actions()
            if acts.isEmpty():
                return 0
            act = self.java_player.getAction(raw_state, acts)
            idx = acts.indexOf(act)
            if idx >= 0:
                return int(idx)

        # Fallback
        legal = obs.get("legal_actions", list(range(ts.legal_actions())))
        return random.choice(legal)

    def action_probs(self, obs: dict[str, Any]) -> dict[int, float]:
        chosen = self.act(obs)
        legal = obs.get("legal_actions", [chosen])
        probs = {a: 0.0 for a in legal}
        probs[chosen] = 1.0
        return probs


class RandomBaseline(BaseTAGBaseline):
    """Uniform random baseline using TAG's RandomPlayer."""

    def _init_player(self):
        ensure_jvm()
        PlayerFactory = jpype.JClass("players.PlayerFactory")
        self.java_player = PlayerFactory.createPlayer("random")


class OSLABaseline(BaseTAGBaseline):
    """One-step look-ahead baseline using TAG's OSLAPlayer."""

    def _init_player(self):
        ensure_jvm()
        PlayerFactory = jpype.JClass("players.PlayerFactory")
        self.java_player = PlayerFactory.createPlayer("osla")


class BasicMCTSBaseline(BaseTAGBaseline):
    """TAG BasicMCTS baseline configured with a ~20 ms time budget per move."""

    def __init__(
        self,
        game_name: str,
        player_id: int,
        seed: int,
        data_dir: str = "",
        budget_ms: int = 20,
    ):
        self.budget_ms = budget_ms
        super().__init__(game_name, player_id, seed, data_dir)

    def _init_player(self):
        ensure_jvm()
        BasicMCTSParams = jpype.JClass("players.basicMCTS.BasicMCTSParams")
        BasicMCTSPlayer = jpype.JClass("players.basicMCTS.BasicMCTSPlayer")
        PlayerConstants = jpype.JClass("players.PlayerConstants")

        params = BasicMCTSParams()
        params.budgetType = PlayerConstants.BUDGET_TIME
        params.budget = self.budget_ms
        params.K = 1.414
        params.rolloutLength = 10
        self.java_player = BasicMCTSPlayer(params)


BASELINE_REGISTRY = {
    "random": RandomBaseline,
    "osla": OSLABaseline,
    "mcts": BasicMCTSBaseline,
    "basic_mcts": BasicMCTSBaseline,
    "mcts_low": BasicMCTSBaseline,
}


def is_tag_baseline(spec: str) -> bool:
    """Check if spec refers to a built-in TAG baseline (e.g. 'baseline:mcts')."""
    if spec.startswith("baseline:"):
        name = spec.split(":", 1)[1]
        return name in BASELINE_REGISTRY
    return False


def get_tag_baseline_name(spec: str) -> str:
    if spec.startswith("baseline:"):
        return spec.split(":", 1)[1]
    return spec


def create_baseline(
    game_name: str, baseline_name: str, player_id: int, seed: int, data_dir: str = ""
) -> BaseTAGBaseline:
    """Create a baseline bot by name."""
    bname = baseline_name.lower().removeprefix("baseline:")
    cls = BASELINE_REGISTRY.get(bname)
    if cls is None:
        raise ValueError(
            f"Unknown TAG baseline: {baseline_name}. Available: {list(BASELINE_REGISTRY.keys())}"
        )
    return cls(game_name, player_id, seed, data_dir)


__all__ = [
    "BaseTAGBaseline",
    "RandomBaseline",
    "OSLABaseline",
    "BasicMCTSBaseline",
    "BASELINE_REGISTRY",
    "is_tag_baseline",
    "get_tag_baseline_name",
    "create_baseline",
]
