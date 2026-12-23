"""Game adapters: one per engine, one interface. See INTERFACE.md."""

from __future__ import annotations

from functools import cache

from harness import add_local_modules
from harness.games.base import GameAdapter, RefereeState

# engine name -> "module:Class". A new engine (Ludii, a designer's executable, an original game) adds one line.
ENGINES: dict[str, str] = {
    "openspiel": "harness.games.openspiel_adapter:OpenSpielAdapter",
    "tag": "harness.games.tag_adapter:TAGAdapter",
    "rust": "harness.games.rust_adapter:RustAdapter",  # rust_games/ via benchpy
}


def engine_of(game_id: str) -> str:
    from harness.config import get_game_info

    info = get_game_info(game_id)
    return info.get("engine") or ("tag" if info.get("is_tag") else "openspiel")


@cache
def get_adapter(game_id: str) -> GameAdapter:
    import importlib

    from harness.config import get_game_info

    info = get_game_info(game_id)
    module_name, cls_name = ENGINES[engine_of(game_id)].split(":")
    cls = getattr(importlib.import_module(module_name), cls_name)
    return cls(game_id, dict(info))


add_local_modules(__name__, __path__)

__all__ = ["ENGINES", "GameAdapter", "RefereeState", "engine_of", "get_adapter"]
