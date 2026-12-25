"""Configuration loader for the benchmark harness."""

import os
import tomllib
from pathlib import Path
from typing import Any

from harness import CODE_ROOT, PROJECT_ROOT

# Default config path is config.toml at the repository root
CONFIG_PATH = CODE_ROOT / "config.toml"
REPO_ROOT = PROJECT_ROOT  # where runs/, results/ and games/ live
OPEN_METHOD_CONDITION = (
    "training"  # On-disk key used by the scorer and historical runs.
)

# Canonical fast, self-play-ready OpenSpiel C++ games (all seat-view supported).
GAME_INFO: dict[str, dict[str, Any]] = {
    "breakthrough": {
        "game_string": "breakthrough",
        "family": "breakthrough",
        "information": "perfect",
    },
    "pig": {
        "game_string": "pig",
        "family": "pig",
        "information": "perfect",
    },
    "havannah": {
        "game_string": "havannah(board_size=6)",
        "family": "havannah",
        "information": "perfect",
    },
    "amazons": {
        "game_string": "amazons(board_size=8)",
        "family": "amazons",
        "information": "perfect",
    },
    "clobber": {
        "game_string": "clobber(rows=8,columns=8)",
        "family": "clobber",
        "information": "perfect",
    },
    "pentago": {
        "game_string": "pentago",
        "family": "pentago",
        "information": "perfect",
    },
    "oware": {
        "game_string": "oware",
        "family": "oware",
        "information": "perfect",
    },
    "ewn": {
        "game_string": "einstein_wurfelt_nicht",
        "family": "einstein_wurfelt_nicht",
        "information": "perfect",
    },
    "backgammon": {
        "game_string": "backgammon",
        "family": "backgammon",
        "information": "perfect",
    },
    "gin_rummy": {
        "game_string": "gin_rummy",
        "family": "gin_rummy",
        "information": "imperfect",
    },
    "cantstop": {
        "game_string": "tag_cant_stop",
        "family": "cant_stop",
        "information": "perfect",
        "display_name": "Can't Stop",
    },
    "chess": {
        "game_string": "chess",
        "family": "chess",
        "information": "perfect",
        "display_name": "Chess",
    },
}

try:
    import tag_games

    for gid, ginfo in tag_games.GAMES.items():
        if gid not in GAME_INFO:
            GAME_INFO[gid] = {
                "game_string": ginfo["tag_name"],
                "family": ginfo["family"],
                "information": ginfo["information"],
                "tag_name": ginfo["tag_name"],
                "java_pkg": ginfo.get("java_pkg", ginfo["family"]),
                "is_tag": True,
                "has_scores": ginfo.get("has_scores", False),
                "description": ginfo.get("description", ""),
            }
except ImportError:
    pass

# Native Rust games (rust_games/, built into .venv as the benchpy extension).
RUST_GAMES: dict[str, dict[str, Any]] = {
    "harmonies": {
        "game_string": "harmonies(side=A)",
        "family": "harmonies",
        "information": "imperfect",
        "engine": "rust",
        "rust_name": "harmonies",
        "rust_config": "side=A",
        "crate": "harmonies",
        "display_name": "Harmonies",
        "native_code": True,
    },
    "dune": {
        "game_string": "dune_native()",
        "family": "dune_native",
        "information": "imperfect",
        "engine": "rust",
        "rust_name": "dune_native",
        "rust_config": "",
        "crate": "dune_native",
        "display_name": "Dune: Imperium",
    },
    "lotr_duel": {
        "game_string": "lotr_duel()",
        "family": "lotr_duel",
        "information": "imperfect",
        "engine": "rust",
        "rust_name": "lotr_duel",
        "rust_config": "",
        "crate": "lotr_duel",
        "display_name": "The Lord of the Rings: Duel for Middle-earth",
    },
    "poker": {
        "game_string": "poker()",
        "family": "poker",
        "information": "imperfect",
        "engine": "rust",
        "rust_name": "poker",
        "rust_config": "",
        "crate": "poker",
        "display_name": "Poker (No-Limit Hold'em)",
    },
}
for _gid, _ginfo in RUST_GAMES.items():
    if _gid not in GAME_INFO:
        GAME_INFO[_gid] = dict(_ginfo)

for _gid, _info in GAME_INFO.items():
    _info.setdefault("engine", "tag" if _info.get("is_tag") else "openspiel")

# Retained as empty dict for callers that still import VARIANTS.
VARIANTS: dict[str, dict[str, Any]] = {}


def native_code_allowed(game_id: str) -> bool:
    """True if bots for this game may load native code built from source in their workspace."""
    return bool(GAME_INFO.get(game_id, {}).get("native_code"))


def private_seeds_required(game_id: str) -> bool:
    return native_code_allowed(game_id) or bool(
        GAME_INFO.get(game_id, {}).get("private_seeds")
    )


DEVELOPMENT_GAMES = tuple(GAME_INFO.keys())


def is_tag_game(game_id: str) -> bool:
    """Deprecated: use harness.games.engine_of(game_id). Kept for old scripts."""
    info = GAME_INFO.get(game_id, {})
    return bool(info.get("engine") == "tag" or info.get("is_tag", False))


def load_config(path: Path | str | None = None) -> dict[str, Any]:
    if path is None:
        path = CONFIG_PATH
    p = Path(path)
    if not p.is_file():
        raise FileNotFoundError(f"Configuration file not found: {p}")
    with open(p, "rb") as f:
        return tomllib.load(f)


def get_game_info(game_id: str) -> dict[str, Any]:
    info = GAME_INFO.get(game_id)
    if info is None:
        raise ValueError(f"Unknown game id: {game_id}")
    return info


def get_game_string(game_id: str) -> str:
    return get_game_info(game_id)["game_string"]


def get_game_limits(
    game_name: str, config: dict[str, Any] | None = None
) -> dict[str, Any]:
    cfg = config or load_config()
    limits = cfg.get("limits", {}).get(game_name)
    if limits is None:
        raise ValueError(f"Unknown game name in config: {game_name}")
    out = dict(limits)
    env_key = f"BENCH_{game_name.upper()}_MOVE_TIME_S"
    raw_override = os.environ.get(env_key) or os.environ.get("BENCH_MOVE_TIME_S")
    if raw_override:
        try:
            val = float(raw_override)
            if val > 0:
                out["move_time_s"] = val
        except ValueError:
            pass
    return out


def get_harness_config(config: dict[str, Any] | None = None) -> dict[str, Any]:
    cfg = config or load_config()
    return cfg.get("harness", {})


def get_condition_config(
    condition: str, config: dict[str, Any] | None = None
) -> dict[str, Any]:
    cfg = config or load_config()
    cond = cfg.get("conditions", {}).get(condition)
    if cond is None:
        raise ValueError(f"Unknown condition in config: {condition}")
    return cond
