"""Match orchestrator: one path for every engine.

A match is split into shards; each shard runs in its own sandboxed worker subprocess (match_worker.py) that
holds the referee and both bots. The orchestrator watches every worker, kills one whose bot call runs past its
hard limit or that goes silent, charges the game to the bot that was running, and restarts a worker for the rest
of the shard. A worker that fails outside a bot call is a referee failure and raises (the run is invalid).

Rust-engine games (engine "rust") run each shard in the Rust referee instead (rust_games/referee, binary
rust_games/referee/bin/referee). It holds the true game and runs every bot in its own process (harness/bot_host.py,
started by the referee, so the bots inherit the referee's sandbox): bots may ship native code, which must never
share an address space with the true state. The referee speaks match_worker's line protocol and writes the same
per-game records, enforces the limits itself (kills a hung bot process, forfeits that game to it and starts a new
process), and is started in its own process group, which is killed as a whole.
BENCH_RUST_REFEREE=0 selects match_worker for Rust games that support the in-process comparison path.
TAG games always use match_worker. OpenSpiel games also use match_worker as referee, but every bot runs in its own
sandboxed bot_host.py child, started fresh per game (or behind a per-pairing fork server); BENCH_BOT_PROCESS=0
restores the legacy in-process bot path. Games with private seeds always use the Rust referee. Eligible TAG games
(tag_adapter.TAG_BOT_PROCESS_GAMES) run each bot in its own sandboxed bot_host.py child too - one per bot per
pairing, persistent with its own JVM, an init frame per game - and the referee (unsandboxed like the OpenSpiel
one, since it runs no bot code) ships seat views as Kryo blobs. Opt-in with BENCH_TAG_BOT_PROCESS=1; without it
every TAG game keeps the in-process path.
Games allowing native bot modules also get a new bot process for each submission and game: a compiled
module's statics survive re-import. Games with private seeds also get one bot host command per side, each
under its own sandbox profile (common/sandbox.py build_bot_profile: only its own submission and the engine are
readable; no signals to, or inspection of, other processes; no network); the referee, which runs no bot code, is not
sandboxed for these games (sandboxes do not nest under the match profile). It enforces their move and init limits on
its own clock.

Every Rust-referee shard gets a temp root (engine._new_shard_tmp_root, under /var/tmp/bench-rust) with one
subdirectory per side; the referee creates one directory per host and game inside it, passes it as the host's
TMPDIR in the init frame, and deletes it after the game (the whole root at shard end, so no state carries across
games). Every bot host's profile denies all file writes except that root (plus /dev/null and the entropy devices,
and Metal shader caches when BENCH_BOT_GPU != "0"): private-seed hosts get it from common/sandbox.py
build_bot_profile (their own half of the root is the only writable path and the opponent's half is unreadable);
the other Rust games' hosts cannot carry their own profile (macOS refuses a sandbox inside the referee's sandbox),
so the referee's own profile carries the write deny and they inherit it - both halves stay writable to both hosts
there. The referee also measures each host's CPU time (user+system) around every act call and prints mean and max
CPU seconds per move in its per-shard diagnostics block (--stats, on stderr).

Every referee seed comes from a key file outside the repository ($BENCH_SEED_KEY_FILE, default
~/.config/boardgamersibench/seed.key; mode
0600, created on first use). For each game `deal_seeds` derives five seeds from HMAC-SHA256 under two subkeys: the
true game's seed and the seat-view RNG under one, each bot's constructor seed and the action_probs sampler under
the other. No referee seed can be recomputed from a bot's seed, and none of them is passed on argv (a bot shares
the in-process referee's argv). The seeds travel to the referee on stdin and the pipe is closed before any bot
code runs.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import select
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from arena import wasm_path
from common import isolation
from common.sandbox import (
    build_sandbox_profile,
    metal_cache_dirs,
)
from harness import CODE_ROOT, PROJECT_ROOT, local_baseline_paths
from harness.config import (
    GAME_INFO,
    get_game_info,
    get_game_limits,
    native_code_allowed,
    private_seeds_required,
)
from harness.games import get_adapter
from harness.games.tag_adapter import TAG_BOT_API_FILES, use_tag_bot_process
from harness.isolation_record import without_operator_vars
from harness.stats import mean_confidence_interval, wilson_score_interval

WORKER_SCRIPT = Path(__file__).resolve().parent / "match_worker.py"
BOT_HOST_SCRIPT = Path(__file__).resolve().parent / "bot_host.py"
REFEREE_BIN = (
    CODE_ROOT / "rust_games" / "referee" / "bin" / "referee"
)  # built by rust_games/referee/build.sh
RUST_REFEREE_ENV = "BENCH_RUST_REFEREE"  # "0": Rust games use match_worker (the in-process Python referee)
BOT_GPU_ENV = "BENCH_BOT_GPU"  # "0": deny Metal/IOKit GPU access in bot sandboxes
SEED_KEY_ENV = "BENCH_SEED_KEY_FILE"  # overrides where the seed key lives
DEFAULT_SEED_KEY_FILE = (
    Path.home() / ".config" / "boardgamersibench" / "seed.key"
)  # outside the repository, mode 0600
LEGACY_HOME_SEED_KEY_FILE = (
    Path.home() / ".config" / "tracka" / "seed.key"
)  # deny reads of keys from older installations
LEGACY_SEED_KEY_FILE = (
    PROJECT_ROOT / "secrets" / "native_seed.key"
)  # deny reads of earlier checkout-local keys
# Native-code games: the referee's clock may exceed the move limit by this much (the pipe and obs rebuild). Measured
# 23 Nov 2026, 14k decisions, 4 shards, load ~9 on 15 cores: <= 0.25 ms for 98.7%, <= 5 ms for 99.88%, max 17 ms
# (scratch/native/s3/RESULTS.md).
NATIVE_PIPE_ALLOWANCE_MS = 20
FAILURE_TYPES = ("timeout", "crash", "illegal_action", "malformed_action_probs")
STALL_S = 180.0  # silence outside a bot call before the worker counts as hung
KILL_GRACE_S = 5.0  # extra time past a call's hard limit before the orchestrator kills
MAX_RESTARTS = 25  # per shard
# One temp root per Rust-referee shard attempt, under this base. The referee creates
# one directory per bot host and game inside it (the host's TMPDIR), deletes the per-game directories after every
# game and the whole root when the shard ends. A referee killed by the watchdog leaves its root behind; the next
# attempt sweeps roots that have not been touched for this long (age, not identity: a live shard keeps creating
# and deleting per-game directories, which refreshes the mtimes).
RUST_TMP_BASE = Path("/var/tmp/bench-rust")
RUST_TMP_STALE_S = 6 * 3600
# Devices a bot host (or the sandboxed referee that hosts inherit) still needs to write when every other file
# write is denied: /dev/null is opened O_RDWR by Python's subprocess DEVNULL; the entropy devices accept writes.
WRITE_DEVICE_RULES = (
    '(allow file-write* (literal "/dev/null"))',
    '(allow file-write* (literal "/dev/zero"))',
    '(allow file-write* (literal "/dev/random"))',
    '(allow file-write* (literal "/dev/urandom"))',
)


def _new_shard_tmp_root() -> Path:
    """A fresh temp root for one Rust-referee shard attempt, with one subdirectory per side (`a`, `b`), which the
    referee subdivides per game. Sandbox rules name the resolved path, and /var/tmp is resolved by macOS to
    /private/var/tmp, so the root must live under the resolved base the profiles allow."""
    base = RUST_TMP_BASE.resolve()
    base.mkdir(mode=0o700, parents=True, exist_ok=True)
    now = time.time()
    for entry in base.iterdir():
        try:
            mtimes = [entry.stat().st_mtime] + [
                c.stat().st_mtime for c in entry.iterdir()
            ]
        except OSError:
            continue  # unreadable or gone; rmtree handles the rest
        if max(mtimes) < now - RUST_TMP_STALE_S:
            shutil.rmtree(entry, ignore_errors=True)
    root = Path(tempfile.mkdtemp(prefix="s", dir=str(base)))
    for side in ("a", "b"):
        (root / side).mkdir()
    return root


@dataclass
class MatchResult:
    game_name: str
    spec_a: str
    spec_b: str
    games: int
    seed: int
    wins_a: float = 0.0  # points: win 1, draw 0.5
    wins_b: float = 0.0
    draws: float = 0.0
    scores_a: list[float] = field(default_factory=list)  # per game: 1 / 0.5 / 0
    returns_a: list[float] = field(default_factory=list)
    returns_b: list[float] = field(default_factory=list)
    margins_a: list[float] = field(default_factory=list)
    decisions: list[int] = field(default_factory=list)
    init_s: list[list[float]] = field(default_factory=list)
    # Per game, the referee-measured CPU seconds per move as [[mean, max] for a, [mean, max] for b] (1 Dec 2026);
    # games from a path that does not measure it are simply absent.
    cpu_s: list[list[list[float]]] = field(default_factory=list)
    failures_a: list[dict[str, Any]] = field(default_factory=list)
    failures_b: list[dict[str, Any]] = field(default_factory=list)
    worker_restarts: int = 0
    lifecycle: str = "fresh_per_game"
    table_games: int = 0
    table_wins_a: int = 0
    table_wins_b: int = 0
    table_wins_built_in: int = 0
    table_shared_winner_games: int = 0
    seed_key_fingerprint: str = (
        ""  # first 12 hex of the seed key's sha256: the key itself is never recorded
    )
    # Isolation of the referee and bot processes (harness/isolation_record.py); empty: a sandboxed legacy result.
    isolation: dict[str, Any] = field(default_factory=dict)

    def add(self, rec: dict[str, Any]) -> None:
        s = float(rec["sa"])
        self.scores_a.append(s)
        self.returns_a.append(float(rec["ra"]))
        self.returns_b.append(float(rec["rb"]))
        self.margins_a.append(float(rec["ma"]))
        self.decisions.append(int(rec.get("n", 0)))
        self.init_s.append(rec.get("init_s", [0.0, 0.0]))
        if rec.get("cpu_s"):
            self.cpu_s.append(rec["cpu_s"])
        self.failures_a.extend(rec.get("fa", []))
        self.failures_b.extend(rec.get("fb", []))
        self.wins_a += s
        self.wins_b += 1.0 - s
        if s == 0.5:
            self.draws += 1.0
        table = rec.get("table_result")
        if table is not None and not (rec.get("fa") or rec.get("fb")):
            winners = table["winners"]
            seat_a = rec["g"] % 2
            self.table_games += 1
            self.table_wins_a += seat_a in winners
            self.table_wins_b += (1 - seat_a) in winners
            self.table_wins_built_in += any(seat >= 2 for seat in winners)
            self.table_shared_winner_games += len(winners) > 1

    def table_summary(self, *, reverse: bool = False) -> dict[str, int] | None:
        """Official winner counts per game with a terminal result. Shared winners each count once."""
        if not self.table_games and not GAME_INFO.get(self.game_name, {}).get(
            "table_result"
        ):
            return None
        return {
            "games_with_result": self.table_games,
            "games_without_result": self.games - self.table_games,
            "wins_a": self.table_wins_b if reverse else self.table_wins_a,
            "wins_b": self.table_wins_a if reverse else self.table_wins_b,
            "built_in_winner_games": self.table_wins_built_in,
            "shared_winner_games": self.table_shared_winner_games,
        }

    def summary(self) -> dict[str, Any]:
        def counts(fails):
            c = {k: 0 for k in FAILURE_TYPES}
            for f in fails:
                c[f.get("failure_type", "other")] = (
                    c.get(f.get("failure_type", "other"), 0) + 1
                )
            return c

        mean_ret_a, lo, hi = mean_confidence_interval(self.returns_a)
        lo_w, hi_w = wilson_score_interval(self.wins_a, self.games)
        summary = {
            "game": self.game_name,
            "spec_a": self.spec_a,
            "spec_b": self.spec_b,
            "games": self.games,
            "wins_a": self.wins_a,
            "wins_b": self.wins_b,
            "draws": self.draws,
            "win_rate_a": self.wins_a / self.games if self.games else 0.0,
            "win_rate_a_wilson_95": [lo_w, hi_w],
            "mean_return_a": mean_ret_a,
            "mean_return_a_95": [lo, hi],
            "mean_score_margin_a": float(np.mean(self.margins_a))
            if self.margins_a
            else 0.0,
            "mean_decisions": float(np.mean(self.decisions)) if self.decisions else 0.0,
            "failures_a": counts(self.failures_a),
            "failures_b": counts(self.failures_b),
            "worker_restarts": self.worker_restarts,
            "bot_lifecycle": self.lifecycle,
            "isolation": self.isolation,
        }
        from harness.config import is_tag_game

        if is_tag_game(self.game_name):
            # Which path the games ran on - bots in their own sandboxed processes (True)
            # or the in-process referee (the excluded games, or the switch off).
            summary["tag_bot_process"] = use_tag_bot_process(self.game_name)
        table = self.table_summary()
        if table is not None:
            summary["table_result"] = table
        return summary


def _is_baseline(spec: str) -> bool:
    return spec.startswith("baseline:")


def uses_rust_referee(game_name: str) -> bool:
    """True when `game_name` runs in the Rust referee: every private-seed game; other Rust games unless
    BENCH_RUST_REFEREE=0. The Node-bridge Dune engine always uses the Rust referee: match_worker cannot
    drive the bridge, so BENCH_RUST_REFEREE=0 fails loudly rather than silently mis-scoring."""
    from harness.games import engine_of

    engine = engine_of(game_name)
    if engine == "dune":
        if os.environ.get(RUST_REFEREE_ENV, "1") == "0":
            raise RuntimeError(
                f"{game_name}: BENCH_RUST_REFEREE=0 is not supported. This game is driven by the Node "
                "bridge through the Rust referee; the in-process match_worker cannot play it."
            )
        return True
    if private_seeds_required(game_name):
        return True
    return engine == "rust" and os.environ.get(RUST_REFEREE_ENV, "1") != "0"


def referee_for(game_name: str) -> str:
    """Which referee plays `game_name`: "rust" (bots in their own processes) or "python" (match_worker)."""
    return "rust" if uses_rust_referee(game_name) else "python"


def _worker_env() -> dict[str, str]:
    env = os.environ.copy()
    for var in (
        "OMP_NUM_THREADS",
        "MKL_NUM_THREADS",
        "VECLIB_MAXIMUM_THREADS",
        "OPENBLAS_NUM_THREADS",
        "NUMEXPR_NUM_THREADS",
    ):
        env[var] = "1"
    env["PYTHONPATH"] = str(CODE_ROOT)
    env["PYTHONUNBUFFERED"] = "1"
    return env


def _worker_command(
    game_name: str,
    spec_a: str,
    spec_b: str,
    indices: list[int],
    seed: int,
    limits: dict[str, Any],
) -> tuple[list[str], dict[str, str]]:
    """match_worker for one shard. Its per-game seeds follow on stdin, never on argv."""
    cmd = [
        sys.executable,
        "-B",
        str(WORKER_SCRIPT),
        "--game",
        game_name,
        "--a",
        spec_a,
        "--b",
        spec_b,
        "--indices",
        json.dumps(indices),
        "--limits",
        json.dumps(limits),
        "--seeds-stdin",
    ]

    env = _worker_env()
    adapter_engine = get_adapter(game_name).engine
    if (
        adapter_engine == "openspiel"
        and os.environ.get("BENCH_BOT_PROCESS", "1") != "0"
    ) or (adapter_engine == "tag" and use_tag_bot_process(game_name)):
        # The OpenSpiel and process-path TAG referees run no bot code; each bot gets its own sandboxed
        # child process. macOS cannot apply sandbox-exec inside an already sandboxed process
        # (sandbox_apply: denied), so the referee itself is unsandboxed. In-process TAG games
        # (the excluded ones, or the switch off) keep the sandboxed worker.
        return cmd, env
    # This worker runs the bots itself. It only loads bot.py, so a WASM submission here is the operator's
    # error (BENCH_BOT_PROCESS=0, BENCH_RUST_REFEREE=0), never the bot's forfeit.
    if wasm_path(spec_a) is not None or wasm_path(spec_b) is not None:
        raise RuntimeError(
            f"{game_name}: WASM submissions need bot host processes, not the in-process worker"
        )
    env = without_operator_vars(env)
    backend = isolation.select_bot_backend()
    if backend.name == "none":
        # BENCH_BOT_NO_SANDBOX=1: unsafe passthrough, recorded as "isolation" in the results.
        return cmd, env
    harness = CODE_ROOT / "harness"
    readable = _readable_paths(
        game_name, spec_a, spec_b, practice_workspace=limits.get("practice_workspace")
    )
    # PROJECT_ROOT is listable (names only): runs start there, and Java cannot start in an unlistable directory.
    listable = [PROJECT_ROOT, CODE_ROOT, harness, CODE_ROOT / "tag_games"]
    listable += _heldout_access(game_name, spec_a, spec_b)[1]
    allow_gpu = os.environ.get(BOT_GPU_ENV, "1") != "0"
    return backend.wrap_agent_command(
        cmd,
        workspace=None,
        readable_paths=readable,
        writable_paths=[],
        listable_dirs=listable,
        deny_read_paths=_denied_reads(),
        repo_root=PROJECT_ROOT,
        gpu=allow_gpu,
    ), env


def _referee_command(
    game_name: str,
    spec_a: str,
    spec_b: str,
    indices: list[int],
    seed: int,
    limits: dict[str, Any],
    tmp_root: Path | None = None,
) -> tuple[list[str], dict[str, str]]:
    """The Rust referee for one shard: match_worker's sandbox and readable paths, plus the referee
    binary and bot_host.py. The bot hosts are the referee's children and inherit its sandbox. Per-game seeds always
    follow on stdin: the referee has no seed derivation of its own.

    `tmp_root` is this shard's temp root (engine._new_shard_tmp_root); the referee creates one directory per host
    and game under it (the host's TMPDIR, passed in the init frame) and deletes them after each game, the whole
    root when the shard ends. `--stats` makes it print the per-shard diagnostics block (wall and CPU timings per
    side) on stderr."""
    info = get_game_info(game_name)
    if not REFEREE_BIN.is_file():
        raise RuntimeError(
            f"Rust referee not built: {REFEREE_BIN} is missing (run rust_games/referee/build.sh), "
            f"or set {RUST_REFEREE_ENV}=0 to use the Python referee"
        )
    wasm = wasm_path(spec_a) is not None or wasm_path(spec_b) is not None
    host = [
        sys.executable,
        "-B",
        str(CODE_ROOT / "arena" / "bot_host.py" if wasm else BOT_HOST_SCRIPT),
    ]
    cmd = [
        str(REFEREE_BIN),
        "--game",
        game_name,
        "--rust-name",
        str(info["rust_name"]),
        "--config",
        str(info.get("rust_config", "")),
        "--a",
        spec_a,
        "--b",
        spec_b,
        "--indices",
        json.dumps(indices),
        "--limits",
        json.dumps(limits),
        "--host",
        json.dumps(host),
        "--seeds-stdin",
        "--stats",
    ]
    if tmp_root is not None:
        cmd += ["--tmp-root", str(tmp_root)]
    env = without_operator_vars(_worker_env())
    if private_seeds_required(game_name):
        # Host commands follow on stdin. Each bot host has its own sandbox profile.
        # --native also requests fresh host processes to clear compiled code's static state.
        mode = "--native" if native_code_allowed(game_name) else "--private-seeds"
        cmd += [mode, "--pipe-allowance-ms", str(NATIVE_PIPE_ALLOWANCE_MS)]
        return cmd, env
    backend = isolation.select_bot_backend()
    if backend.name == "none":
        return cmd, env
    harness = CODE_ROOT / "harness"
    readable = _readable_paths(
        game_name, spec_a, spec_b, practice_workspace=limits.get("practice_workspace")
    )
    readable += [BOT_HOST_SCRIPT, REFEREE_BIN]
    if wasm:
        readable.append(CODE_ROOT / "arena")
    listable = [PROJECT_ROOT, CODE_ROOT, harness, CODE_ROOT / "tag_games"]
    listable += _heldout_access(game_name, spec_a, spec_b)[1]
    from harness.games import engine_of

    if engine_of(game_name) == "dune":
        # Node require()-s the pinned engine files from ashen-concord-play/.
        listable += get_adapter(game_name).worker_listable_dirs()
    allow_gpu = os.environ.get(BOT_GPU_ENV, "1") != "0"
    profile = build_sandbox_profile(
        repo_root=PROJECT_ROOT,
        readable_paths=readable,
        writable_paths=[],
        listable_dirs=listable,
        deny_read_paths=_denied_reads(),
        allow_gpu=allow_gpu,
    )
    if tmp_root is not None:
        # The hosts inherit this profile (macOS refuses a sandbox inside a sandbox), so their write confinement
        # is the referee's: every file write is denied except the shard temp root (each host's TMPDIR sits under
        # it), the devices, and Metal shader caches when GPU access is enabled. Side A's host can still write
        # side B's half of the root: one inherited profile cannot carry per-side rules.
        profile += (
            "(deny file-write*)\n"
            f'(allow file-write* (subpath "{tmp_root.resolve()}"))\n'
            + "".join(f"{rule}\n" for rule in WRITE_DEVICE_RULES)
        )
        if allow_gpu:
            profile += "".join(
                f'(allow file-read* file-write* (subpath "{p}"))\n'
                for p in metal_cache_dirs()
            )
    return backend.wrap_raw_profile_command(cmd, profile), env


def _denied_reads() -> list[Path]:
    """Secrets no sandboxed referee or bot may read (they run under (allow default), so the key needs its own rule)."""
    return list(
        dict.fromkeys(
            [
                seed_key_path(),
                DEFAULT_SEED_KEY_FILE,
                LEGACY_HOME_SEED_KEY_FILE,
                LEGACY_SEED_KEY_FILE,
            ]
        )
    )


def seed_key_path() -> Path:
    """Use a local key independent of other benchmark installations."""
    override = os.environ.get(SEED_KEY_ENV)
    return Path(override).expanduser().resolve() if override else DEFAULT_SEED_KEY_FILE


def _seed_key() -> bytes:
    """32 secret bytes behind every game seed: created once (mode 0600, in a 0700 directory), then reused, so a
    schedule is reproducible given the key and unguessable without it. No sandbox profile reads it."""
    path = seed_key_path()
    try:
        key = path.read_bytes()
    except FileNotFoundError:
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        tmp = path.with_name(f".{path.name}.{os.getpid()}")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(secrets.token_bytes(32))
        try:
            os.link(tmp, path)  # atomic: a concurrent creator's complete key wins
        except FileExistsError:
            pass
        finally:
            os.unlink(tmp)
        key = path.read_bytes()
    if len(key) != 32:
        raise RuntimeError(f"{path} is not a 32-byte key")
    mode = stat.S_IMODE(path.stat().st_mode)
    if mode & 0o077:
        raise RuntimeError(
            f"{path} is readable or writable by others (mode {mode:o}); chmod 600 it"
        )
    return key


def seed_key_fingerprint() -> str:
    """First 12 hex of sha256(key): the only thing league and score outputs record about the key."""
    return hashlib.sha256(_seed_key()).hexdigest()[:12]


def deal_seeds(
    game_name: str, deal: str, indices: list[int] | range
) -> dict[str, list[int]]:
    """Per game: [engine seed, view seed, bot seed seat 0, bot seed seat 1, action_probs sampler seed].

    Five HMAC-SHA256 subkeys of the secret key over (game, deal, game index, purpose). The referee's own seeds (the
    true game and its seat-view generator) come from one subkey and everything a bot is handed (its constructor seed,
    the sampler) from another, so a bot's seed reveals nothing about the referee's chance stream and neither can be
    recomputed without the key. `deal` names the deals of a schedule: a league pairing id or a shared deal id.
    """
    key = _seed_key()
    k_game = hmac.new(key, b"bench game seeds", hashlib.sha256).digest()
    k_bot = hmac.new(key, b"bench bot seeds", hashlib.sha256).digest()

    def h(k: bytes, bits: int, *parts) -> int:
        d = hmac.new(
            k, json.dumps([game_name, deal, *parts]).encode(), hashlib.sha256
        ).digest()
        return int.from_bytes(d[:8], "big") >> (64 - bits)

    return {
        str(g): [
            h(k_game, 64, g, "engine"),
            h(k_game, 64, g, "view"),
            h(k_bot, 31, g, "bot", 0),
            h(k_bot, 31, g, "bot", 1),
            h(k_bot, 31, g, "sample"),
        ]
        for g in indices
    }


def deal_of(seed: int, deal: str | None) -> str:
    """The deal id of a schedule: an explicit one (league pairing / shared deal), else the match seed."""
    return deal if deal is not None else f"seed:{int(seed)}"


def _bot_host_command(
    game_name: str,
    spec: str,
    practice_workspace: str | None = None,
    tmp_dir: Path | None = None,
    opp_tmp_dir: Path | None = None,
) -> list[str]:
    """Sandbox one native bot host. League hosts get their own bot's files and practice hosts get the workspace.

    `tmp_dir` (this side's half of the shard temp root) is the only writable location in the host's profile
    (plus devices and Metal shader caches when GPU access is enabled) - every other file write is denied - and
    `opp_tmp_dir` (the opponent's half) is unreadable, so one side can neither write nor read the other's temp
    files."""
    cmd = [sys.executable, "-B", str(BOT_HOST_SCRIPT)]
    if wasm_path(spec) is not None:
        cmd[2] = str(CODE_ROOT / "arena" / "bot_host.py")
    backend = isolation.select_bot_backend()
    if backend.name == "none":
        return cmd
    harness = CODE_ROOT / "harness"
    readable = [
        PROJECT_ROOT / ".venv",
        CODE_ROOT / "gameapi",
        PROJECT_ROOT / "novel_games",
        *TAG_BOT_API_FILES,
        CODE_ROOT / "config.toml",
        harness / "__init__.py",
        harness / "match_worker.py",
        harness / "config.py",
        harness / "games",
        BOT_HOST_SCRIPT,
    ]
    readable += get_adapter(game_name).worker_readable_paths()
    local_read, local_list = _heldout_access(game_name, spec)
    if _is_baseline(spec):
        readable += [harness / "baselines", *local_read]
    elif practice_workspace:
        readable.append(Path(practice_workspace))
    else:
        p = Path(spec).resolve()
        readable.append(p if p.is_dir() else p.parent)
    if wasm_path(spec) is not None:
        readable.append(CODE_ROOT / "arena")
    denied = _denied_reads() + ([opp_tmp_dir] if opp_tmp_dir is not None else [])
    allow_gpu = os.environ.get(BOT_GPU_ENV, "1") != "0"
    return backend.wrap_bot_command(
        cmd,
        submission_dir=None,
        tmp_dir=tmp_dir,
        readable_paths=readable,
        repo_root=PROJECT_ROOT,
        listable_dirs=[
            PROJECT_ROOT,
            CODE_ROOT,
            harness,
            CODE_ROOT / "tag_games",
            *local_list,
        ],
        deny_read_paths=denied,
        gpu=allow_gpu,
    )


def _seed_stdin(
    game_name: str,
    spec_a: str,
    spec_b: str,
    indices: list[int],
    deal: str,
    limits: dict[str, Any],
    tmp_root: Path | None = None,
) -> bytes:
    """The referee's per-game seeds on stdin (never argv: a bot shares the in-process referee's argv), plus one
    sandboxed bot host command per side for private-seed games (each confined to its half of `tmp_root`)."""
    payload: dict[str, Any] = {"seeds": deal_seeds(game_name, deal, indices)}
    if private_seeds_required(game_name):
        workspace = limits.get("practice_workspace")
        dirs = (
            (tmp_root / "a", tmp_root / "b") if tmp_root is not None else (None, None)
        )
        payload["hosts"] = {
            "a": _bot_host_command(game_name, spec_a, workspace, dirs[0], dirs[1]),
            "b": _bot_host_command(game_name, spec_b, workspace, dirs[1], dirs[0]),
        }
    return json.dumps(payload).encode()


def _readable_paths(
    game_name: str, spec_a: str, spec_b: str, *, practice_workspace: str | None = None
) -> list[Path]:
    """What a sandboxed match worker (or the Rust referee and its bot hosts) may read."""
    harness = CODE_ROOT / "harness"
    readable = [
        PROJECT_ROOT / ".venv",
        CODE_ROOT / "gameapi",
        *TAG_BOT_API_FILES,
        PROJECT_ROOT / "novel_games",
        CODE_ROOT / "common",
        CODE_ROOT / "config.toml",
        harness / "__init__.py",
        harness / "match_worker.py",
        harness / "config.py",
        harness / "games",
    ]
    if get_adapter(game_name).engine == "openspiel":
        # The worker starts one bot_host.py child per bot per game (with its own stricter sandbox).
        readable.append(BOT_HOST_SCRIPT)
    readable += get_adapter(game_name).worker_readable_paths()
    if practice_workspace:
        # Bot directories can change during a run. Bind permissions to the runner's workspace root.
        return [*readable, Path(practice_workspace)]
    readable += _heldout_access(game_name, spec_a, spec_b)[0]
    for spec in (spec_a, spec_b):
        if _is_baseline(spec):
            readable += [
                harness / "baselines",
                CODE_ROOT / "tag_games" / "baselines.py",
            ]
        else:
            p = Path(spec).resolve()
            readable.append(p if p.is_dir() else p.parent)
    return readable


def _heldout_access(game_name: str, *specs: str) -> tuple[list[Path], list[Path]]:
    """(readable, listable) extras for a process that plays a held-out baseline."""
    public = _public_baselines(game_name)
    if any(_is_baseline(s) and s.split(":", 1)[1] not in public for s in specs):
        return local_baseline_paths()
    return [], []


def _public_baselines(game_name: str) -> list[str]:
    from harness.baselines import PUBLIC_BASELINES

    return PUBLIC_BASELINES.get(game_name, [])


class _Worker:
    """One worker subprocess and its protocol state."""

    def __init__(
        self,
        cmd: list[str],
        env: dict[str, str],
        new_session: bool = False,
        stdin_data: bytes | None = None,
    ):
        # new_session (the Rust referee): its own process group, so a kill also takes its bot processes.
        # stdin_data (every referee): its per-game seeds, written to its stdin and closed.
        self.new_session = new_session
        self.proc = subprocess.Popen(
            cmd,
            stdin=subprocess.DEVNULL if stdin_data is None else subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=env,
            bufsize=0,
            start_new_session=new_session,
        )
        if stdin_data is not None:
            try:
                view = memoryview(stdin_data)
                while view:
                    view = view[self.proc.stdin.write(view) :]
                self.proc.stdin.close()
            except BrokenPipeError:
                pass  # the referee exited early; drive() reports it

        self.host_restarts = (
            0  # bot processes the Rust referee restarted (from its done message)
        )
        self.out = b""
        self.err = bytearray()
        self.in_call: tuple[int, str, float, float] | None = (
            None  # (game_idx, role, started, hard_s)
        )
        self.last = time.monotonic()
        self.records: list[dict[str, Any]] = []
        self.done = False

    def _line(self, line: bytes) -> None:
        now = time.monotonic()
        self.last = now
        if line.startswith(b"c "):
            _, g, role, hard = line.split()
            self.in_call = (int(g), role.decode(), now, float(hard))
        elif line == b"e":
            self.in_call = None
        elif line.startswith(b"{"):
            msg = json.loads(line)
            if msg.get("done"):
                self.done = True
                self.host_restarts = int(msg.get("restarts", 0))
            else:
                self.records.append(msg)

    def drive(self) -> tuple[str, tuple[int, str] | None, str]:
        """Run until the worker finishes, dies or hangs. Returns (status, culprit, detail)."""
        fds = {self.proc.stdout.fileno(): "out", self.proc.stderr.fileno(): "err"}
        open_fds = set(fds)
        while open_fds:
            ready, _, _ = select.select(list(open_fds), [], [], 0.5)
            for fd in ready:
                chunk = os.read(fd, 1 << 16)
                if not chunk:
                    open_fds.discard(fd)
                    continue
                if fds[fd] == "err":
                    self.err += chunk
                    del self.err[:-8192]
                    continue
                self.out += chunk
                while b"\n" in self.out:
                    line, _, self.out = self.out.partition(b"\n")
                    self._line(line.strip())
            now = time.monotonic()
            if self.in_call is not None:
                g, role, started, hard = self.in_call
                if now - started > hard + KILL_GRACE_S:
                    self.kill()
                    return (
                        "killed",
                        (g, role),
                        f"bot call ran {now - started:.1f}s (hard limit {hard:.1f}s); worker killed",
                    )
            elif fds and now - self.last > STALL_S and not self.done:
                self.kill()
                return (
                    "stalled",
                    None,
                    f"worker silent for {STALL_S:.0f}s outside a bot call",
                )
        if self.new_session:
            self._kill_group()  # leftovers (a bot's stray child); the unreaped leader keeps the group id ours
        code = self.proc.wait()
        if self.done:
            return "done", None, ""
        tail = self.err.decode(errors="replace")[-1500:]
        if self.in_call is not None:
            g, role, _, _ = self.in_call
            return (
                "died",
                (g, role),
                f"worker died during a bot call (exit code {code}). Stderr tail: {tail}",
            )
        return (
            "died",
            None,
            f"worker exited with code {code} outside a bot call. Stderr tail: {tail}",
        )

    def _kill_group(self) -> None:
        try:
            os.killpg(self.proc.pid, signal.SIGKILL)
        except Exception:
            pass

    def kill(self) -> None:
        if self.new_session:
            self._kill_group()
        try:
            self.proc.kill()
        except Exception:
            pass
        try:
            self.proc.wait(timeout=5)
        except Exception:
            pass


def run_shard(
    game_name: str,
    spec_a: str,
    spec_b: str,
    indices: list[int],
    seed: int,
    limits: dict[str, Any],
    *,
    python_worker_command: Callable | None = None,
    deal: str | None = None,
) -> tuple[list[dict[str, Any]], int]:
    """Play `indices` in worker subprocesses, restarting after a bot kills or hangs one. Returns (records,
    restarts). `deal` names the schedule's deals (a league pairing id, or a shared deal id); without it the deal is
    the match seed. Every seed of the shard is derived from the seed key and that deal (engine.deal_seeds)."""
    adapter = get_adapter(game_name)
    done: dict[int, dict[str, Any]] = {}
    remaining = list(indices)
    restarts = 0
    rust = uses_rust_referee(game_name)
    deal = deal_of(seed, deal)
    command = _referee_command if rust else (python_worker_command or _worker_command)
    while remaining:
        tmp_root = (
            _new_shard_tmp_root() if rust else None
        )  # the referee deletes it when the shard ends
        cmd, env = (
            command(
                game_name, spec_a, spec_b, remaining, seed, limits, tmp_root=tmp_root
            )
            if rust
            else command(game_name, spec_a, spec_b, remaining, seed, limits)
        )
        stdin_data = _seed_stdin(
            game_name, spec_a, spec_b, remaining, deal, limits, tmp_root=tmp_root
        )
        w = _Worker(cmd, env, new_session=rust, stdin_data=stdin_data)
        # Close all pipes before creating the next worker, including on forfeits.
        with w.proc:
            status, culprit, detail = w.drive()
        restarts += w.host_restarts
        shard_cpu = _referee_cpu(w.err) if rust else None
        for rec in w.records:
            if shard_cpu is not None and "cpu_s" not in rec:
                rec["cpu_s"] = (
                    shard_cpu  # the shard's per-side [mean, max]; the referee reports no per-game split
                )
            done[int(rec["g"])] = rec
        if status == "done":
            missing = [i for i in remaining if i not in done]
            if missing:
                raise RuntimeError(
                    f"match worker finished without games {missing[:10]}"
                )
            break
        if culprit is None:
            raise RuntimeError(
                f"Referee worker failed ({game_name}, {spec_a} vs {spec_b}): {detail}"
            )
        g, role = culprit
        seat_a = 0 if g % 2 == 0 else 1
        loser = seat_a if role == "a" else 1 - seat_a
        rets, margins = adapter.forfeit(loser)
        fail = {
            "game_idx": g,
            "player": loser,
            "spec": spec_a if role == "a" else spec_b,
            "failure_type": "timeout" if status == "killed" else "crash",
            "details": detail,
            "traceback": "",
        }
        done[g] = {
            "g": g,
            "ra": rets[seat_a],
            "rb": rets[1 - seat_a],
            "ma": margins[seat_a],
            "sa": 0.0 if role == "a" else 1.0,
            "n": 0,
            "fa": [fail] if role == "a" else [],
            "fb": [fail] if role == "b" else [],
            "init_s": [0.0, 0.0],
        }
        restarts += 1
        if restarts > MAX_RESTARTS:
            raise RuntimeError(
                f"match worker restarted {restarts} times ({game_name}); last: {detail}"
            )
        remaining = [i for i in remaining if i not in done]
    return [done[i] for i in indices], restarts


def _referee_cpu(err: bytes) -> list[list[float]] | None:
    """The Rust referee's `--stats` line (stderr) as [[mean, max] for a, [mean, max] for b] CPU seconds per move, or
    None when absent. 1 Dec 2026: the referee measured CPU per move but the harness dropped its stderr."""
    for line in reversed(bytes(err).decode(errors="replace").splitlines()):
        if line.startswith("referee_stats "):
            try:
                st = json.loads(line[len("referee_stats ") :])
                return [
                    [
                        round(float(st["cpu_mean_s"][k]), 6),
                        round(float(st["cpu_max_s"][k]), 6),
                    ]
                    for k in (0, 1)
                ]
            except (ValueError, KeyError, IndexError, TypeError):
                return None
    return None


def _split(indices: list[int], workers: int) -> list[list[int]]:
    n = max(1, min(workers, len(indices)))
    shards: list[list[int]] = [[] for _ in range(n)]
    for k, g in enumerate(indices):
        shards[k % n].append(g)
    return [s for s in shards if s]


def _run_indices(
    game_name, spec_a, spec_b, indices, seed, workers, limits, deal=None
) -> tuple[list[dict], int]:
    shards = _split(indices, workers)
    if len(shards) == 1:
        return run_shard(game_name, spec_a, spec_b, shards[0], seed, limits, deal=deal)
    records, restarts = [], 0
    with ThreadPoolExecutor(max_workers=len(shards)) as pool:
        futures = [
            pool.submit(
                run_shard, game_name, spec_a, spec_b, s, seed, limits, deal=deal
            )
            for s in shards
        ]
        for f in futures:
            recs, r = f.result()
            records.extend(recs)
            restarts += r
    return records, restarts


def run_match(
    game_name: str,
    spec_a: str,
    spec_b: str,
    games: int,
    seed: int = 42,
    workers: int = 1,
    limits: dict[str, Any] | None = None,
    early_stop: bool = True,
    deal: str | None = None,
) -> MatchResult:
    """Balanced match (A takes seat 0 on even game indices). With early_stop, a submission A that fails all of
    its first 20 games loses the rest without playing them. `limits['reuse_bots']` keeps one Bot per seat per
    worker (legacy reuse mode); the default builds a fresh Bot for every game. Every seed of the match is derived from the
    seed key and `deal` (a league pairing id or shared deal id; default: the match seed)."""
    # Fail before any game: an isolation refusal raised while starting a bot would be scored as its crash.
    backend = isolation.select_bot_backend()
    if limits is None:
        limits = get_game_limits(game_name)
    limits = dict(limits)
    match = MatchResult(
        game_name=game_name,
        spec_a=spec_a,
        spec_b=spec_b,
        games=games,
        seed=seed,
        lifecycle="reused_per_worker" if limits.get("reuse_bots") else "fresh_per_game",
        seed_key_fingerprint=seed_key_fingerprint(),
        isolation=backend.describe(),
    )
    adapter = get_adapter(game_name)
    cutoff = 20
    records: list[dict[str, Any]] = []
    if early_stop and games > cutoff and not _is_baseline(spec_a):
        first, r = _run_indices(
            game_name, spec_a, spec_b, list(range(cutoff)), seed, 1, limits, deal
        )
        records += first
        match.worker_restarts += r
        failed = {f["game_idx"] for rec in first for f in rec.get("fa", [])}
        if len(failed) >= cutoff:
            for g in range(cutoff, games):
                seat_a = 0 if g % 2 == 0 else 1
                rets, margins = adapter.forfeit(seat_a)
                records.append(
                    {
                        "g": g,
                        "ra": rets[seat_a],
                        "rb": rets[1 - seat_a],
                        "ma": margins[seat_a],
                        "sa": 0.0,
                        "n": 0,
                        "fa": [],
                        "fb": [],
                    }
                )
        else:
            rest, r = _run_indices(
                game_name,
                spec_a,
                spec_b,
                list(range(cutoff, games)),
                seed,
                workers,
                limits,
                deal,
            )
            records += rest
            match.worker_restarts += r
    else:
        recs, r = _run_indices(
            game_name, spec_a, spec_b, list(range(games)), seed, workers, limits, deal
        )
        records += recs
        match.worker_restarts += r
    for rec in sorted(records, key=lambda x: x["g"]):
        match.add(rec)
    return match
