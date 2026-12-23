"""OpenSpiel adapter."""

from __future__ import annotations

import random
from pathlib import Path
from typing import Any

import numpy as np
import pyspiel

try:
    import novel_games  # noqa: F401  (registers the nv_* games with pyspiel)
except ImportError:
    pass

from gameapi.openspiel import OSState, resample_seat_view, uniform_chance_size
from harness import CODE_ROOT, PROJECT_ROOT
from harness.games.base import GameAdapter, RefereeState


class OpenSpielState(RefereeState):
    def __init__(self, adapter: OpenSpielAdapter, seed: int):
        self.adapter = adapter
        self.state = adapter.game.new_initial_state()
        self.rng = np.random.RandomState(seed % (2**32))
        self.history: list[int] = []
        self._resolve_chance()

    def _resolve_chance(self) -> None:
        st = self.state
        while st.is_chance_node():
            if self.adapter.uniform_chance_size:
                action = int(self.rng.randint(self.adapter.uniform_chance_size))
            else:
                outcomes, probs = zip(*st.chance_outcomes())
                total = sum(probs)
                action = int(self.rng.choice(outcomes, p=[p / total for p in probs]))
            st.apply_action(action)
            self.history.append(action)

    def current_player(self) -> int:
        return int(self.state.current_player())

    def legal_actions(self) -> list[int]:
        return list(self.state.legal_actions())

    def action_names(self) -> dict[int, str]:
        st, p = self.state, self.state.current_player()
        return {a: st.action_to_string(p, a) for a in st.legal_actions()}

    def apply_action(self, action: int) -> None:
        self.state.apply_action(int(action))
        self.history.append(int(action))
        self._resolve_chance()

    def is_terminal(self) -> bool:
        return bool(self.state.is_terminal())

    def returns(self) -> list[float]:
        return [float(r) for r in self.state.returns()]

    def margins(self) -> list[float]:
        return self.returns()

    def seat_view(self, seat: int, rng: random.Random) -> Any:
        if not self.adapter.seat_view_supported:
            return None
        view_rng = random.Random(rng.getrandbits(64))
        return OSState(
            resample_seat_view(self.state, seat, view_rng),
            view_rng,
            self.adapter.uniform_chance_size,
        )

    def native_obs(self, seat: int) -> dict[str, Any]:
        st = self.state
        obs: dict[str, Any] = {"game_string": self.adapter.game_string}
        if self.adapter.information == "imperfect":
            obs["info_state"] = st.information_state_string(seat)
        else:
            obs["info_state"] = st.observation_string(seat)
            obs["history"] = list(self.history)
        if self.adapter.has_observation_string:
            obs["observation"] = st.observation_string(seat)
        return obs


class OpenSpielAdapter(GameAdapter):
    engine = "openspiel"

    def __init__(self, game_id: str, info: dict[str, Any]):
        super().__init__(game_id, info)
        self.game_string = info["game_string"]
        if game_id == "cantstop" and self.game_string not in pyspiel.registered_names():
            raise RuntimeError(
                "Can't Stop OpenSpiel port not installed; run openspiel_ports/build.sh"
            )
        self.game = pyspiel.load_game(self.game_string)
        self.uniform_chance_size = uniform_chance_size(self.game)
        self.min_utility = float(self.game.min_utility())
        self.max_utility = float(self.game.max_utility())
        gtype = self.game.get_type()
        self.has_observation_string = bool(gtype.provides_observation_string)
        if "seat_view" in info:
            self._seat_view = bool(info["seat_view"])
        else:
            from gameapi.openspiel import seat_view_supported

            self._seat_view = seat_view_supported(self.game)

    def new_game(self, seed: int) -> OpenSpielState:
        return OpenSpielState(self, seed)

    @property
    def seat_view_supported(self) -> bool:
        return self._seat_view

    @property
    def legacy_action_probs(self) -> bool:
        return self.information == "imperfect"

    def forfeit(self, loser: int) -> tuple[list[float], list[float]]:
        r = [self.max_utility, self.max_utility]
        r[loser] = self.min_utility
        return r, list(r)

    def create_baseline(self, name: str, seat: int, seed: int) -> Any:
        from harness.baselines import create_baseline_bot

        return create_baseline_bot(self.game_id, name, seat, seed, allow_heldout=True)

    def worker_readable_paths(self) -> list[Path]:
        return [PROJECT_ROOT / "novel_games"]

    def rules_paths(self) -> list[Path]:
        family = self.info.get("family", "")
        if self.game_id == "cantstop":
            return [CODE_ROOT / "openspiel_ports" / family]
        return [
            PROJECT_ROOT / "open_spiel" / "open_spiel" / "games" / family,
            PROJECT_ROOT / "novel_games",
        ]
