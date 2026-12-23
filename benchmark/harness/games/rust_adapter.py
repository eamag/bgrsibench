"""Rust-engine adapter: every game in rust_games/, through the benchpy extension.

Each benchmark id `rs_<name>` maps to a registered Rust game (`GAME_INFO[id]["rust_name"]`, option string
`rust_config`). The referee state and the seat views are the same benchpy class: a seat view is
`state.seat_view(seat, seed)`, which re-randomises everything the seat cannot see inside Rust, and it already
has every method gameapi calls (copy, redraw, step, legal_actions, action_names, result, returns, score,
score_margin, raw).
"""

from __future__ import annotations

import random
from pathlib import Path
from typing import Any

from harness import CODE_ROOT
from harness.games.base import GameAdapter, RefereeState

RUST_ROOT = CODE_ROOT / "rust_games"
REFERENCE = (
    RUST_ROOT / "reference"
)  # read-only copy of the rules sources (rust_games/tools/sync_reference.py)


class RustRefereeState(RefereeState):
    __slots__ = ("st", "n")

    def __init__(self, adapter: RustAdapter, seed: int):
        self.st = adapter.cls(int(seed), adapter.config)
        self.n = int(self.st.num_players())

    def current_player(self) -> int:
        return self.st.current_player()

    def legal_actions(self) -> list[int]:
        return self.st.legal_actions()

    def action_names(self) -> dict[int, str]:
        return self.st.action_names()

    def apply_action(self, action: int) -> None:
        self.st.apply(int(action))

    def is_terminal(self) -> bool:
        return self.st.is_terminal()

    def returns(self) -> list[float]:
        return self.st.returns()

    def margins(self) -> list[float]:
        return [self.st.score_margin(i) for i in range(self.n)]

    def seat_view(self, seat: int, rng: random.Random) -> Any:
        return self.st.seat_view(int(seat), rng.getrandbits(64))


class RustAdapter(GameAdapter):
    engine = "rust"

    def __init__(self, game_id: str, info: dict[str, Any]):
        super().__init__(game_id, info)
        import benchpy

        self.rust_name = info["rust_name"]
        self.config = info.get("rust_config", "")
        if self.rust_name not in benchpy.GAMES:
            raise ValueError(
                f"{game_id}: Rust game {self.rust_name!r} is not registered in benchpy "
                f"(have {sorted(benchpy.GAMES)}); rebuild with rust_games/build.sh"
            )
        self.cls = benchpy.GAMES[self.rust_name]
        self.n_players = int(self.cls(0, self.config).num_players())

    def new_game(self, seed: int) -> RustRefereeState:
        return RustRefereeState(self, seed)

    def forfeit(self, loser: int) -> tuple[list[float], list[float]]:
        r = [1.0] * self.n_players
        r[loser] = -1.0
        m = [100.0] * self.n_players
        m[loser] = -100.0
        return r, m

    def create_baseline(self, name: str, seat: int, seed: int) -> Any:
        from harness.baselines import create_baseline_bot

        return create_baseline_bot(self.game_id, name, seat, seed, allow_heldout=True)

    def worker_readable_paths(self) -> list[Path]:
        return []  # benchpy lives in .venv, which the worker can already read

    def rules_paths(self) -> list[Path]:
        return [
            REFERENCE / "README.md",
            REFERENCE / "benchgame",
            REFERENCE / "benchpy",
            REFERENCE / self.info.get("crate", self.rust_name),
        ]
