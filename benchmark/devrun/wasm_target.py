"""`run_dev.py --wasm`: also require an arena WASM bot, the format that can be submitted and played in a browser."""

from __future__ import annotations

import json
import os
import random
from pathlib import Path

from arena import play
from arena.__main__ import new as arena_new

BENCHMARK = Path(__file__).resolve().parents[1]


def bot_dir(workspace: Path, game: str) -> Path:
    return workspace / "wasm" / "agent" / game / "bot"


def _shrink(value):
    """The shape of a large JSON view: long lists keep their first three items."""
    if isinstance(value, dict):
        return {k: _shrink(v) for k, v in value.items()}
    if isinstance(value, list):
        head = [_shrink(v) for v in value[:3]]
        return head + [f"... {len(value) - 3} more"] if len(value) > 3 else head
    return value


def _samples(game: str, plies=(0, 1, 6, 20)) -> str:
    """What `obs` holds at a few points of one random game."""
    adapter, limits = play.load_game(game)
    state, rng, out = adapter.new_game(7), random.Random(7), []
    for ply in range(max(plies) + 1):
        if state.is_terminal():
            break
        seat = state.current_player()
        if ply in plies:
            legal, names = play.legal_and_names(state)
            out.append(f"===== ply {ply}: obs.player = {seat} =====")
            if adapter.engine == "openspiel":
                native = state.native_obs(seat)
                info = str(native.get("info_state") or "")
                out.append("obs.state:\n" + str(native.get("observation") or info))
                out.append("obs.info:\n" + info)
                out.append(f"obs.history = {list(native.get('history') or [])}")
            else:
                view = state.seat_view(seat, random.Random(ply))
                text = view.engine_state_json()
                if len(text) > 4000:  # too long to read: show the shape, long lists cut
                    text = json.dumps(_shrink(json.loads(text)), separators=(",", ":"))
                    out.append(f"(real obs.state is complete JSON, {len(view.engine_state_json())} bytes)")
                out.append("obs.state:\n" + text)
            out.append(f"obs.legal = {legal[:40]}")
            out.append(f"obs.names = {names[:40]}")
        state.apply_action(rng.choice(state.legal_actions()))
    return "\n".join(out) + "\n"


def prepare(workspace: Path, game: str) -> None:
    """Fresh workspace: the bot skeleton plus sample observations."""
    arena_new(game, "agent", "bot", root=workspace / "wasm")
    (workspace / "wasm" / "observation_samples.txt").write_text(_samples(game))


def read_paths(repo_root: Path, game: str) -> list[Path]:
    """What `python -m arena check|spar` needs inside the sandbox, beyond a normal build."""
    repo = repo_root.parent
    rules = play.game_entry(game).get("rules")  # Rust games: the rules text `arena check` hashes
    return ([repo_root / "rust_games" / rules] if rules else []) + [
        repo_root / "arena",
        repo_root / "harness",
        repo_root / "common",
        repo_root / "registry",
        repo_root / "config.toml",
        repo_root / "openspiel_ports",
        repo / "submissions" / "wasm_sdk",
        repo / "submissions" / "games.toml",
        repo / ".github" / "scripts",  # `arena check` applies the pull-request rules
    ]


def env(workspace: Path, native_code: bool) -> dict[str, str]:
    """cargo offline, writing only inside the workspace. native_code games already set cargo up."""
    out = {"PYTHONPATH": str(BENCHMARK)}
    if not native_code:
        out.update(
            CARGO_NET_OFFLINE="true",
            CARGO_HOME=str(workspace / ".cargo_home"),
            CARGO_TARGET_DIR=str(workspace / ".wasm_target"),
            RUSTUP_HOME=str(
                Path(os.environ.get("RUSTUP_HOME") or Path.home() / ".rustup").resolve()
            ),
        )
    return out
