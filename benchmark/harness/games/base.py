"""The game interface every engine adapter implements. See INTERFACE.md beside this file."""

from __future__ import annotations

import random
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any

from harness import PROJECT_ROOT

REPO_ROOT = PROJECT_ROOT  # where local data lives; code paths use CODE_ROOT


class RefereeState(ABC):
    """The real game, held only by the referee. Chance is resolved inside `apply_action` (and at creation), so
    the state is always at a decision node or terminal."""

    @abstractmethod
    def current_player(self) -> int: ...

    @abstractmethod
    def legal_actions(self) -> list[int]: ...

    @abstractmethod
    def action_names(self) -> dict[int, str]: ...

    @abstractmethod
    def apply_action(self, action: int) -> None: ...

    @abstractmethod
    def is_terminal(self) -> bool: ...

    @abstractmethod
    def returns(self) -> list[float]:
        """Engine-native per-seat returns (OpenSpiel returns(); TAG +1/-1/0)."""

    @abstractmethod
    def margins(self) -> list[float]:
        """Per-seat score margin (TAG: score difference; OpenSpiel: the seat's return)."""

    def outcome(self) -> list[float]:
        """Per-seat league score: win 1, draw 0.5, loss 0. Default: compare returns."""
        r = self.returns()
        if r[0] > r[1]:
            return [1.0, 0.0]
        if r[1] > r[0]:
            return [0.0, 1.0]
        return [0.5, 0.5]

    @abstractmethod
    def seat_view(self, seat: int, rng: random.Random) -> Any:
        """A steppable copy for `seat` with everything it cannot see resampled consistently with what it has
        seen; None when the adapter has no seat view for this game (`seat_view_supported` False)."""

    def native_obs(self, seat: int) -> dict[str, Any]:
        """Engine-specific extras for the observation (cheap, and never hidden information)."""
        return {}


class GameAdapter(ABC):
    """Factory for one benchmark game id on one engine."""

    engine: str = ""
    n_players: int = 2

    def __init__(self, game_id: str, info: dict[str, Any]):
        self.game_id = game_id
        self.info = info
        self.information = info.get("information", "perfect")

    # --- the game ---------------------------------------------------------------------------------------------
    @abstractmethod
    def new_game(self, seed: int) -> RefereeState: ...

    @property
    def seat_view_supported(self) -> bool:
        return True

    @property
    def legacy_action_probs(self) -> bool:
        """True when a legacy bot's `action_probs` must be sampled instead of calling `act` (OpenSpiel
        imperfect-information games, where the legacy contract never called `act`)."""
        return False

    @abstractmethod
    def forfeit(self, loser: int) -> tuple[list[float], list[float]]:
        """(returns, margins) recorded when seat `loser` forfeits a game."""

    # --- bots ---------------------------------------------------------------------------------------------------
    @abstractmethod
    def create_baseline(self, name: str, seat: int, seed: int) -> Any: ...

    # --- files ------------------------------------------------------------------------------------------------
    def worker_readable_paths(self) -> list[Path]:
        """Repo paths the sandboxed match worker needs besides the harness and the submissions."""
        return []

    def rules_paths(self) -> list[Path]:
        """Repo paths a developer agent may read for the rules (engine source for this game)."""
        return []
