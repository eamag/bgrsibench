"""TabletopGames (TAG, Java via JPype) adapter."""

from __future__ import annotations

import os
import random
from pathlib import Path
from typing import Any

from harness import CODE_ROOT, PROJECT_ROOT
from harness.games.base import GameAdapter, RefereeState

TAG_BOT_API_FILES = [
    CODE_ROOT / "tag_games" / name
    for name in (
        "__init__.py",
        "core.py",
        "kryo.py",
        "botapi.py",
        "fastops.py",
        "observations.py",
    )
]
TAG_BOT_API_FILES.append(
    PROJECT_ROOT / "tag_games" / "jars"
)  # the Kryo jars  sit inside the package

# the TAG games whose seat views round-trip across JVMs. The H7 spike
# (results/reports/h7_spike.md) serialized 24 random mid-game checkpoints
# per game, rebuilt each in a separate JVM and compared a hard fingerprint (current player, legal
# action strings, scores, phase, deck sizes) plus a seeded rollout to the end: these 18 games
# passed 24/24, so a bot process that rebuilds the referee's seat view sees an equivalent game and
# its forward model plays out identically. Games not listed stay on the in-process path
# (TAG_BOT_PROCESS_EXCLUDED below); the same frozenset gates the process path everywhere.
TAG_BOT_PROCESS_GAMES = frozenset(
    {
        "sushigo",
        "coltexpress",
        "virus",
        "diamant",
        "pentegrammai",
    }
)

# Why each game is excluded from the out-of-process path (cross-JVM fidelity). Root
# cause everywhere: the live TAG.jar iterates identity-hashed HashMap/Pair key sets unsorted, so
# two JVMs shuffle differently - an engine determinism bug (the fixes exist in TabletopGames
# source but the jar predates them), not a serialization one. These games are fully playable
# in-process and keep that path until TAG.jar is rebuilt with the upstream iteration-order fixes.
TAG_BOT_PROCESS_EXCLUDED = {
    "seasaltpaper": "SeaSaltPaperForwardModel.setupDrawPile iterates cardsInit.keySet() "
    "(plain HashMap, identity-hashed Pair keys) unsorted; the rebuilt view "
    "rollout diverges (0/24 checkpoints)",
    "dominion": "cardCounts.entrySet()/keySet() iteration order is JVM-identity order; "
    "rollout diverges (0/24)",
    "loveletter": "same unsorted-iteration class; rollout diverges (1/24)",
    "explodingkittens": "cardCounts.entrySet() iteration (1/24; the one failure shown is a "
    "false positive - NopeableAction's toString embeds identity hashCode)",
}

TAG_BOT_PROCESS_ENV = "BENCH_TAG_BOT_PROCESS"  # "1" turns the process path on (off until the pilot leagues end)


def use_tag_bot_process(game_id: str) -> bool:
    """True when this game's TAG bots run in their own sandboxed processes.

    Only games whose seat views round-trip across JVMs (TAG_BOT_PROCESS_GAMES), and only with
    BENCH_TAG_BOT_PROCESS=1: opt-in until the pilot leagues finish, whose builds were made and are
    scored in-process on the JVM. Everything else keeps the in-process referee."""
    return (
        game_id in TAG_BOT_PROCESS_GAMES
        and os.environ.get(TAG_BOT_PROCESS_ENV, "0") == "1"
    )


class TAGRefereeState(RefereeState):
    def __init__(self, adapter: TAGAdapter, seed: int):
        from tag_games import core, load_game

        core._HIDE_RNG.seed(seed)  # Love Letter removed-card fix: reproducible per game
        # A rule variant (harness/variants.toml) carries its base game plus `params`; the game is created
        # with those parameters, so every copy and seat view of it keeps the variant's rules. TAG's Java binding
        # takes a 32-bit game seed (the HMAC engine seed is 64 bits, like every other engine's).
        self.game = load_game(
            adapter.game_id,
            seed=int(seed) & 0x7FFF_FFFF,
            params=adapter.info.get("params"),
        )
        self._legal: list[tuple[int, str]] | None = None

    def _legal_tuples(self) -> list[tuple[int, str]]:
        if self._legal is None:
            self._legal = self.game.get_legal_actions()
        return self._legal

    def current_player(self) -> int:
        return self.game.current_player()

    def legal_actions(self) -> list[int]:
        return [i for i, _ in self._legal_tuples()]

    def action_names(self) -> dict[int, str]:
        return dict(self._legal_tuples())

    def apply_action(self, action: int) -> None:
        self.game.apply_action(int(action))
        self._legal = None

    def is_terminal(self) -> bool:
        return self.game.is_terminal()

    def returns(self) -> list[float]:
        return self.game.get_results()

    def margins(self) -> list[float]:
        return self.game.get_score_margins()

    def seat_view(self, seat: int, rng: random.Random) -> Any:
        # TAG's copy(playerId) redraws hidden components from the state's redeterminisationRnd, which the engine
        # creates unseeded (AbstractGameState.java:108) and which each copy re-creates unseeded. Left alone, the
        # same deal's seat view - and every determinisation a bot builds from it - differs on every replay. Seed
        # the live state's generator from the referee's seeded view RNG first; core._seat_copy then branches the
        # returned view's generator from it, so copies of the view replay too. The live state is otherwise
        # untouched: these generators are drawn from by copies only, never by the game's own chance events.
        from tag_games import core

        core.seed_redeterminisation(self.game.raw_state, rng.getrandbits(63))
        return self.game.get_player_view(seat)


class TAGAdapter(GameAdapter):
    engine = "tag"

    def new_game(self, seed: int) -> TAGRefereeState:
        return TAGRefereeState(self, seed)

    def forfeit(self, loser: int) -> tuple[list[float], list[float]]:
        r = [1.0, 1.0]
        r[loser] = -1.0
        m = [100.0, 100.0]
        m[loser] = -100.0
        return r, m

    def create_baseline(self, name: str, seat: int, seed: int) -> Any:
        # Through the harness registry: it delegates every existing TAG name (random, osla, mcts_low)
        # to tag_games.baselines.create_baseline unchanged, and adds mcts_high (BasicMCTS with a larger
        # budget, baselines/tag_mcts_high.py) for the stronger public rung.
        from harness.baselines import create_baseline_bot

        bot = create_baseline_bot(self.game_id, name, seat, seed, allow_heldout=True)
        # TAG's Java players build their generator with `new Random()` and ignore the seed they are handed, so a
        # seeded baseline still chose different moves in every replay. Seed it from the same HMAC bot seed.
        from tag_games import core

        core.seed_player_rng(getattr(bot, "java_player", None), seed)
        return bot

    def worker_readable_paths(self) -> list[Path]:
        return [
            PROJECT_ROOT / "PyTAG" / "pytag" / "jars" / "TAG.jar",
            PROJECT_ROOT / "TabletopGames" / "src" / "main" / "java" / "games",
        ]

    def rules_paths(self) -> list[Path]:
        pkg = self.info.get("java_pkg", self.info.get("family", ""))
        return [
            *TAG_BOT_API_FILES,
            PROJECT_ROOT / "PyTAG" / "pytag" / "jars" / "TAG.jar",
            PROJECT_ROOT / "TabletopGames" / "src" / "main" / "java" / "games" / pkg,
        ]
