"""Local checkpoints for completed, failure-free league matchups."""

import hashlib
import json
import os
import platform
import shutil
import sys
import tempfile
from dataclasses import asdict, fields
from importlib import metadata
from pathlib import Path

import pyspiel

from common import sandbox
from harness import isolation_record
from harness import CODE_ROOT, local_baseline_paths
from harness.engine import (
    LEGACY_SEED_KEY_FILE,
    REFEREE_BIN,
    SEED_KEY_ENV,
    MatchResult,
    seed_key_fingerprint,
    seed_key_path,
    uses_rust_referee,
)
from harness.games import get_adapter
from harness.games.tag_adapter import TAG_BOT_API_FILES


def _digest(data) -> str:
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()


def _file_hash(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def _runtime_key(game: str, limits: dict, workers: int, has_anchors: bool) -> str:
    harness = CODE_ROOT / "harness"
    adapter = get_adapter(game)
    paths = [
        Path(sys.executable),
        Path(pyspiel.__file__),
        Path(sandbox.__file__),
        *(
            harness / name
            for name in ("engine.py", "match_worker.py", "bot_host.py", "config.py")
        ),
        harness / "games",
        CODE_ROOT / "gameapi",
        *TAG_BOT_API_FILES,
        *adapter.worker_readable_paths(),
    ]
    if uses_rust_referee(game):
        paths.append(REFEREE_BIN)
    if adapter.engine == "rust":
        import benchpy

        paths.append(Path(benchpy.__file__).parent)
    if adapter.engine == "dune" and (node := shutil.which("node")):
        paths.append(Path(node))
    if adapter.engine == "tag":
        from tag_games.core import _get_java_home

        paths.append(Path(_get_java_home()) / "lib" / "server" / "libjvm.dylib")
    if has_anchors:
        paths.extend(
            (
                harness / "baselines",
                *local_baseline_paths()[0],
                CODE_ROOT / "tag_games" / "baselines.py",
            )
        )
    files = {}
    for path in paths:
        if path.is_file():
            files[str(path)] = _file_hash(path)
        elif path.is_dir():
            for source in path.rglob("*"):
                if source.is_file() and "__pycache__" not in source.parts:
                    files[str(source)] = _file_hash(source)

    runtime_vars = (
        "PATH",
        "JAVA_HOME",
        "PYTHONHASHSEED",
        "BENCH_RUST_REFEREE",
        "BENCH_OPENSPIEL_PORTS",
        "BENCH_BOT_NO_SANDBOX",
    )
    return _digest(
        {
            "version": 2,
            "game": game,
            "rules": adapter.info,
            "limits": limits,
            "workers": workers,
            "files": files,
            "host": platform.uname(),
            # "sandbox" kept for compatibility; "isolation" identifies the backend and
            # flags results produced without isolation (unsafe).
            "sandbox": sandbox.is_sandbox_available(),
            "isolation": isolation_record.current(),
            "environment": {name: os.environ.get(name) for name in runtime_vars},
            "packages": sorted(
                (dist.metadata["Name"] or "", dist.version)
                for dist in metadata.distributions()
            ),
        }
    )


class LeagueCheckpoints:
    def __init__(
        self, root: Path | str, game: str, limits: dict, workers: int, has_anchors: bool
    ):
        self.directory = Path(root).resolve() / game
        self.directory.mkdir(parents=True, exist_ok=True)
        self.runtime = _runtime_key(game, limits, workers, has_anchors)

    def path(self, a: dict, b: dict, games: int, seed: int, deal: str) -> Path:
        """One pairing's checkpoint. The deal id (not a pairing index) fixes its seeds, so adding an entrant leaves
        every existing path and seed unchanged; the key itself is not part of the path, so a checkpoint written under
        another key is found and rejected with a clear error instead of being silently replayed."""
        players = [(entry["path"], entry.get("files_sha256", {})) for entry in (a, b)]
        key = _digest([self.runtime, players, games, seed, deal])
        return self.directory / f"{key}.json"

    @staticmethod
    def load(
        path: Path, game: str, a: str, b: str, games: int, seed: int
    ) -> MatchResult | None:
        try:
            data = json.loads(path.read_text())
            current = seed_key_fingerprint()
            if data.get("seed_key_fingerprint") != current:
                raise RuntimeError(
                    f"checkpoint {path} was produced with seed key {data.get('seed_key_fingerprint') or LEGACY_SEED_KEY_FILE} "
                    f"(or an older harness); the current key {current} is {seed_key_path()}. Its results cannot be "
                    f"replayed without that key: point {SEED_KEY_ENV} at it, or drop --checkpoint-dir to replay."
                )
            # A checkpoint without "isolation" is a legacy sandboxed result.
            names = {field.name for field in fields(MatchResult)}
            if data.keys() | {"isolation"} != names:
                return None
            result = MatchResult(**data)
            if isolation_record.is_unsafe(
                result.isolation
            ) != isolation_record.is_unsafe(isolation_record.current()):
                return None
            if (
                result.game_name,
                result.spec_a,
                result.spec_b,
                result.games,
                result.seed,
            ) != (game, a, b, games, seed):
                return None
            if (
                len(result.scores_a) != games
                or len(result.returns_a) != games
                or len(result.returns_b) != games
            ):
                return None
            if result.failures_a or result.failures_b or result.worker_restarts:
                return None
            return result
        except (OSError, ValueError, TypeError, AttributeError):
            return None

    @staticmethod
    def save(path: Path, result: MatchResult) -> None:
        if result.failures_a or result.failures_b or result.worker_restarts:
            return
        with tempfile.NamedTemporaryFile(
            mode="w", dir=path.parent, delete=False
        ) as file:
            temp = Path(file.name)
            try:
                json.dump(asdict(result), file)
                file.close()
                temp.replace(path)
            finally:
                temp.unlink(missing_ok=True)
