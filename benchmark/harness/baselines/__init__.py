"""Baseline bot registry for the canonical 23-game benchmark catalog."""

from typing import Any

from harness import add_local_modules
from harness.baselines.breakthrough_ab import BreakthroughABLowBot
from harness.baselines.mcts_high import MCTSHighBot
from harness.baselines.mcts_low import MCTSLowBot
from harness.baselines.openspiel_greedy import OpenSpielGreedyBot
from harness.baselines.pig_hold20 import PigHold20Bot
from harness.baselines.random_bot import RandomBot

OPEN_SPIEL_PERFECT = [
    "havannah",
    "amazons",
    "clobber",
    "pentago",
    "oware",
    "ewn",
    "backgammon",
    "chess",
]

OPEN_SPIEL_IMPERFECT = ["gin_rummy"]

PUBLIC_BASELINES: dict[str, list[str]] = {
    "breakthrough": ["random", "ab_low"],
    "pig": ["random", "hold20"],
    "cantstop": ["random", "cs_policy"],
}

for _gid in OPEN_SPIEL_PERFECT:
    PUBLIC_BASELINES[_gid] = ["random", "mcts_low"]
for _gid in OPEN_SPIEL_IMPERFECT:
    PUBLIC_BASELINES[_gid] = ["random"]

# Private reference opponents are never part of a public baseline score.
HELDOUT_BASELINES: dict[str, list[str]] = {g: [] for g in PUBLIC_BASELINES}

TAG_GAME_IDS: set[str] = set()
try:
    import tag_games

    TAG_GAME_IDS = set(tag_games.GAMES.keys())
    for _gid in tag_games.GAMES:
        PUBLIC_BASELINES[_gid] = ["random", "osla", "mcts_low"]
        HELDOUT_BASELINES[_gid] = []
except ImportError:
    pass


try:
    from harness.config import GAME_INFO as _GAME_INFO

    RUST_GAME_IDS = {g for g, i in _GAME_INFO.items() if i.get("engine") == "rust"}
    TAG_GAME_IDS |= {g for g, i in _GAME_INFO.items() if i.get("engine") == "tag"}
except ImportError:
    RUST_GAME_IDS = {"harmonies", "dune", "lotr_duel"}

for _gid in RUST_GAME_IDS:
    if _gid == "poker":
        PUBLIC_BASELINES[_gid] = ["random", "call_station", "tight_aggressive"]
    else:
        PUBLIC_BASELINES[_gid] = ["random", "greedy", "mcts_low"]
    HELDOUT_BASELINES[_gid] = []


def stronger_public_baselines_enabled(config: dict | None = None) -> bool:
    """[harness] stronger_public_baselines; missing key = enabled."""
    from harness.config import get_harness_config, load_config

    try:
        cfg = config if config is not None else load_config()
        return bool(get_harness_config(cfg).get("stronger_public_baselines", True))
    except Exception:
        return True


if stronger_public_baselines_enabled():
    for _gid in OPEN_SPIEL_PERFECT:
        PUBLIC_BASELINES[_gid] += ["greedy", "mcts_high"]
    for _gid in TAG_GAME_IDS:
        if _gid in PUBLIC_BASELINES:
            PUBLIC_BASELINES[_gid].append("mcts_high")
    for _gid in RUST_GAME_IDS:
        if _gid != "poker":
            PUBLIC_BASELINES[_gid].append("mcts_high")

add_local_modules(__name__, __path__)
# Held-out opponents: a private checkout that includes this repository may supply them as harness/local_baselines.py
# (HELDOUT, {game: [names]}, and create(game, name, player_id, seed)). None ship here.
try:
    import harness.local_baselines as local_baselines
except ModuleNotFoundError as error:
    if error.name != "harness.local_baselines":
        raise
    local_baselines = None
else:
    HELDOUT_BASELINES.update(local_baselines.HELDOUT)


def _create_rust_baseline(
    game_name: str, bname: str, player_id: int, seed: int, allow_heldout: bool
) -> Any:
    if game_name == "poker":
        from harness.baselines.poker import POKER_BASELINES

        if bname in POKER_BASELINES:
            return POKER_BASELINES[bname](game_name, player_id, seed)
    from harness.baselines.generic import GENERIC_BASELINES

    if bname in GENERIC_BASELINES:
        return GENERIC_BASELINES[bname](game_name, player_id, seed)
    raise ValueError(f"Unknown baseline '{bname}' for game '{game_name}'")


def is_baseline(spec: str) -> bool:
    return spec.startswith("baseline:")


def get_baseline_name(spec: str) -> str:
    if spec.startswith("baseline:"):
        return spec[len("baseline:") :]
    return spec


def create_baseline_bot(
    game_name: str,
    baseline_name: str,
    player_id: int,
    seed: int,
    allow_heldout: bool = True,
) -> Any:
    """Instantiate a baseline bot by canonical game id and baseline name."""
    bname = baseline_name.lower()

    if local_baselines and bname in local_baselines.HELDOUT.get(game_name, []):
        if not allow_heldout:
            raise PermissionError(f"{bname} is a held-out baseline")
        return local_baselines.create(game_name, bname, player_id, seed)

    if game_name == "cantstop" and bname == "cs_policy":
        from harness.baselines.cantstop import CantStopPolicy

        return CantStopPolicy(game_name, player_id, seed)

    if game_name in RUST_GAME_IDS:
        return _create_rust_baseline(game_name, bname, player_id, seed, allow_heldout)

    if game_name in TAG_GAME_IDS:
        if bname == "mcts_high":
            from harness.baselines.tag_mcts_high import create_tag_mcts_high

            return create_tag_mcts_high(game_name, player_id, seed)
        import tag_games.baselines as tag_base

        return tag_base.create_baseline(game_name, bname, player_id, seed)

    if bname == "random":
        return RandomBot(game_name, player_id, seed)

    if bname == "mcts_low":
        if game_name not in OPEN_SPIEL_PERFECT:
            raise ValueError(f"mcts_low is not a baseline for '{game_name}'")
        return MCTSLowBot(game_name, player_id, seed)

    if bname in ("greedy", "mcts_high") and game_name in OPEN_SPIEL_PERFECT:
        if bname == "greedy":
            return OpenSpielGreedyBot(game_name, player_id, seed)
        return MCTSHighBot(game_name, player_id, seed)

    if game_name == "breakthrough":
        if bname == "ab_low":
            return BreakthroughABLowBot(game_name, player_id, seed)
    elif game_name == "pig":
        if bname == "hold20":
            return PigHold20Bot(game_name, player_id, seed)

    raise ValueError(f"Unknown baseline '{baseline_name}' for game '{game_name}'")
