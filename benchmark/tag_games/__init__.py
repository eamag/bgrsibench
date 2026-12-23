"""tag_games: Tabletop Games (TAG) adapter for benchmark game-playing bots."""

import os
from typing import Any

from tag_games.core import CODE_ROOT, PROJECT_ROOT, TAGGame, TAGState, ensure_jvm
from tag_games.observations import (  # noqa: F401 (registry for bots/tests)
    action_key,
    extract,
)

# A private checkout may add modules in PROJECT_ROOT/tag_games/ (see harness.add_local_modules).
if PROJECT_ROOT != CODE_ROOT and os.path.isdir(PROJECT_ROOT / "tag_games"):
    __path__.append(str(PROJECT_ROOT / "tag_games"))

# Fast 2-player TAG games retained in the canonical benchmark catalog.
GAMES: dict[str, dict[str, Any]] = {
    "sushigo": {
        "tag_name": "SushiGo",
        "family": "sushigo",
        "java_pkg": "sushigo",
        "players": 2,
        "information": "imperfect",
        "has_scores": True,
        "description": "Sushi Go! card drafting and set collection game.",
    },
    "dominion": {
        "tag_name": "Dominion",
        "family": "dominion",
        "java_pkg": "dominion",
        "players": 2,
        "information": "imperfect",
        "has_scores": True,
        "description": "Dominion deck-building tabletop game.",
    },
    "loveletter": {
        "tag_name": "LoveLetter",
        "family": "loveletter",
        "java_pkg": "loveletter",
        "players": 2,
        "information": "imperfect",
        "has_scores": True,
        "description": "Love Letter deduction and risk-taking card game.",
    },
    "seasaltpaper": {
        "tag_name": "SeaSaltPaper",
        "family": "seasaltpaper",
        "java_pkg": "seasaltpaper",
        "players": 2,
        "information": "imperfect",
        "has_scores": True,
        "description": "Sea Salt & Paper origami card combination game.",
    },
    "explodingkittens": {
        "tag_name": "ExplodingKittens",
        "family": "explodingkittens",
        "java_pkg": "explodingkittens",
        "players": 2,
        "information": "imperfect",
        "has_scores": False,
        "description": "Exploding Kittens Russian-roulette card game.",
    },
    "coltexpress": {
        "tag_name": "ColtExpress",
        "family": "coltexpress",
        "java_pkg": "coltexpress",
        "players": 2,
        "information": "imperfect",
        "has_scores": True,
        "description": "Colt Express train robbery action-programming game.",
    },
    "virus": {
        "tag_name": "Virus",
        "family": "virus",
        "java_pkg": "virus",
        "players": 2,
        "information": "imperfect",
        "has_scores": True,
        "description": "Virus! tactical card game of organ collection and infection.",
    },
    "diamant": {
        "tag_name": "Diamant",
        "family": "diamant",
        "java_pkg": "diamant",
        "players": 2,
        "information": "imperfect",
        "has_scores": True,
        "description": "Diamant (Incan Gold) push-your-luck cavern exploration game.",
    },
    "pentegrammai": {
        "tag_name": "PenteGrammai",
        "family": "pentegrammai",
        "java_pkg": "pentegrammai",
        "players": 2,
        "information": "perfect",
        "has_scores": True,
        "description": "Pente Grammai ancient Greek strategy board game.",
    },
}


def load_game(
    game_id: str, seed: int = 42, params: list[dict[str, Any]] | None = None
) -> TAGGame:
    """Load and initialize a TAG game by canonical id."""
    if game_id not in GAMES:
        raise ValueError(
            f"Unknown TAG game id: {game_id}. Available: {list(GAMES.keys())}"
        )
    info = GAMES[game_id]
    game = TAGGame(
        info["tag_name"],
        seed=seed,
        n_players=2,
        params=params if params is not None else info.get("params"),
    )
    # TAG histories can contain private action parameters and pre-reveal card names.
    if info["information"] == "imperfect":
        game.raw_state.getCoreGameParameters().competitionMode = True
    return game


__all__ = ["GAMES", "load_game", "TAGGame", "TAGState", "ensure_jvm"]
