"""match_worker.py: the match referee.

Runs one shard of a match in its own (sandboxed) subprocess: the referee holds the real game through the engine
adapter, and both bots run in this process, each seeing only `obs['state']`, a seat view. A fresh Bot is
constructed for every game unless the limits say `reuse_bots`.

Protocol (on a private copy of the original stdout; the bots' own prints go to stderr):
    c <game_idx> <role> <hard_limit_s>   a bot call starts (role a|b)
    e                                    the call returned
    {"g": ...}                           one finished game
    {"done": true}                       the shard is finished
The orchestrator (engine.py) kills the worker when a call runs past its hard limit or the worker stops talking,
charges the game to the bot that was running, and restarts a worker for the rest of the shard.

Rust-engine games normally run in the Rust referee (rust_games/referee), which puts each bot in its
own process; this in-process referee is their fallback (BENCH_RUST_REFEREE=0) and refuses a Rust-engine
submission that contains compiled code (native code could read the true game from this process's memory). Games
where native code is allowed (config.native_code_allowed, e.g. rs_harmonies2) are refused outright: a bot can load
a library from anywhere (e.g. its .native_target/), so no file scan can clear it.

This process derives no seed of its own. engine.py sends the shard's five per-game seeds on stdin
(`--seeds-stdin`: [engine, view, bot seat 0, bot seat 1, action_probs sampler], HMAC subkeys of the seed key), the
pipe is closed before any bot code is imported, and every RNG below is seeded from that table: the seat-view and
sampler RNGs are separate subkeys from the true game's, and nothing a bot is given reveals the game's chance stream.

Start-up cost and CPU accounting: each OpenSpiel bot runs behind a fork server (one sandboxed
process per bot per pairing that imports harness code, pyspiel and numpy only, never the bot's module; it forks
one child per game, the child imports the bot's module, plays that game and exits, and the referee empties the
child's temp dir afterwards - so no bot code or file ever carries across games, but the interpreter, pyspiel and
numpy import cost is paid once per pairing instead of once per game). BENCH_FORK_SERVER=0 restores a fresh
sandboxed process per game. The referee measures every bot's CPU time per move itself
(psutil on the bot process; time.thread_time() around the in-process act call; never a number the bot reports)
and stores per-bot mean and max in each game record next to init_s. limits["move_clock"] selects the move limit:
"wall" (default, unchanged) or "cpu" - the move times out on measured CPU, with the wall limit kept as a hard
cap at 3x.

TAG bot processes: eligible TAG games (tag_adapter.TAG_BOT_PROCESS_GAMES - the seat views
round-trip across JVMs) also run each bot in its own sandboxed process: one per bot per pairing, persistent for
the whole pairing (a warm JVM keeps search speed), with an init frame per game that rebuilds the Bot (fresh Bot
object, game id, seat, seed). The referee alone holds the true state; each move it sends the bot's seat view
(state.copy(playerId) with the seeded redeterminisation RNG, exactly as seat_view builds it in-process) as a
generic Kryo blob plus TAG's global Component.ID counter and the internal state of the view's Random
fields (Kryo copies a Random without its future draws); the child rebuilds a TAGState the bot code
uses exactly as today (gameapi.copy/step/legal_actions on its own JVM) and returns an action. Bots
never see the true state, the opponent's process or the referee's memory. Per-move CPU is measured
by the referee with psutil on the bot
process (the JVM runs inside it via JPype, so all its threads are covered); move limits are unchanged.
Opt-in with BENCH_TAG_BOT_PROCESS=1 (off: every TAG game in-process). Excluded TAG games (engine
iteration-order bugs in the live TAG.jar; tag_adapter.TAG_BOT_PROCESS_EXCLUDED has the reason per game) keep the
in-process referee, and each game record carries "tag_bot_process" to say which path ran.
"""

from __future__ import annotations

import argparse
import base64
import importlib.util
import json
import math
import numbers
import os
import random
import select
import shutil
import signal
import struct
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

CODE_ROOT = Path(__file__).resolve().parents[1]
if str(CODE_ROOT) not in sys.path:
    sys.path.insert(0, str(CODE_ROOT))

# common.sandbox is imported where BotProcess launches a bot (the referee side): Rust-referee bot hosts import this
# module inside a sandbox that cannot read common/, and a top-level import killed them at start.
from harness import PROJECT_ROOT, local_baseline_paths  # noqa: E402
from harness.games import get_adapter  # noqa: E402

BOT_HOST_SCRIPT = Path(__file__).resolve().parent / "bot_host.py"
BOT_PROCESS_ENV = (
    "BENCH_BOT_PROCESS"  # "0" selects the legacy in-process path (A/B comparisons)
)
FORK_SERVER_ENV = "BENCH_FORK_SERVER"  # "0": a fresh bot process per game
BOT_GPU_ENV = "BENCH_BOT_GPU"  # "0": deny Metal/IOKit GPU access in bot sandboxes
BOT_MEM_MB = 1024  # RSS ceiling; macOS refuses RLIMIT_AS, so the referee polls ps
MOVE_CLOCK_WALL_CAP = 3.0  # move_clock "cpu": the wall limit stays a hard cap at 3x
MOVE_CLOCK_SLACK_S = 0.25  # pipe and relay slack on top of a cpu-clock deadline


class MatchFailure(Exception):
    failure_type = "failure"

    def __init__(self, message: str, details: str = ""):
        super().__init__(message)
        self.message = message
        self.details = details


class BotTimeout(MatchFailure):
    failure_type = "timeout"


class BotCrash(MatchFailure):
    failure_type = "crash"


class BotIllegalAction(MatchFailure):
    failure_type = "illegal_action"


class BotMalformedActionProbs(MatchFailure):
    failure_type = "malformed_action_probs"


class _HardLimit(BaseException):
    """Raised by SIGALRM inside a runaway bot call (BaseException so `except Exception` cannot swallow it)."""


def _alarm(signum, frame):
    raise _HardLimit()


def hard_limit_s(soft_s: float) -> float:
    return max(2.0, 10.0 * soft_s)


def _move_request_budget(move_time_s: float, move_clock: str) -> float:
    """How long the referee waits for an act reply. The wall clock waits out the runaway limit; the cpu clock
    needs only its 3x hard cap plus pipe slack (a reply landing past the cap is judged there, not dropped)."""
    if move_clock == "cpu":
        return MOVE_CLOCK_WALL_CAP * move_time_s + MOVE_CLOCK_SLACK_S
    return hard_limit_s(move_time_s) + 1.0


def _check_move_budget(
    move_clock: str, wall_s: float, cpu_s: float | None, move_time_s: float
) -> None:
    """Raise BotTimeout per the move clock: "wall" (default, unchanged) on the referee's round-trip clock, "cpu"
    on the referee-measured CPU of the bot process, with the wall limit kept as a hard cap at 3x."""
    if move_clock == "cpu":
        if cpu_s is not None and cpu_s > move_time_s:
            raise BotTimeout(f"Decision CPU {cpu_s:.4f}s exceeded limit {move_time_s}s")
        if wall_s > MOVE_CLOCK_WALL_CAP * move_time_s:
            raise BotTimeout(
                f"Decision wall {wall_s:.4f}s exceeded the {MOVE_CLOCK_WALL_CAP:.0f}x hard cap "
                f"({MOVE_CLOCK_WALL_CAP * move_time_s:.4f}s)"
            )
    elif wall_s > move_time_s:
        raise BotTimeout(f"Decision time {wall_s:.4f}s exceeded limit {move_time_s}s")


class _CpuStats:
    """One bot's CPU seconds per move, measured by the referee (psutil on the bot process, or thread_time
    around an in-process act call). A bot never reports its own times."""

    def __init__(self):
        self.moves = 0
        self.total = 0.0
        self.max = 0.0

    def add(self, cpu_s: float) -> None:
        self.moves += 1
        self.total += cpu_s
        if cpu_s > self.max:
            self.max = cpu_s

    def summary(self) -> list[float]:
        return [
            round(self.total / self.moves, 6) if self.moves else 0.0,
            round(self.max, 6),
        ]


class _BotCpuMeter:
    """The referee's psutil reader for one bot process (user+system CPU). Lazy import: this module also runs
    inside the sandboxed bot hosts, and only the referee side ever reads it."""

    def __init__(self):
        self._pid: int | None = None
        self._proc = None

    def set_pid(self, pid: int | None) -> None:
        self._pid = None if pid is None else int(pid)
        self._proc = None

    def cpu_s(self) -> float | None:
        if self._pid is None:
            return None
        try:
            import psutil

            if self._proc is None or self._proc.pid != self._pid:
                self._proc = psutil.Process(self._pid)
            t = self._proc.cpu_times()
            return float(t.user) + float(t.system)
        except Exception:
            self._proc = None
            return None


def _process_rss_mb(pid: int) -> float | None:
    """One process's RSS in MiB from the referee side (the real cap: macOS refuses a downward RLIMIT_AS)."""
    try:
        import psutil

        return psutil.Process(int(pid)).memory_info().rss / (1 << 20)
    except Exception:
        return None


# -----------------------------------------------------------------------------------------------------------------
# Protocol
# -----------------------------------------------------------------------------------------------------------------


class Channel:
    def __init__(self, fd: int | None):
        self.fd = fd

    def write(self, text: str) -> None:
        if self.fd is None:
            return
        data = text.encode()
        while data:
            n = os.write(self.fd, data)
            data = data[n:]


CHANNEL = Channel(None)


# -----------------------------------------------------------------------------------------------------------------
# Bots
# -----------------------------------------------------------------------------------------------------------------


def is_baseline(spec: str) -> bool:
    return spec.startswith("baseline:")


class _ModuleScope:
    """Keeps one submission's own modules (bot.py and its local imports) apart from the other submission's.

    While a call into the bot runs, its directory leads sys.path and its modules sit in sys.modules; afterwards
    they are taken out again, so two submissions with a `model.py` each never share it.
    """

    def __init__(self, data_dir: str):
        self.dir = data_dir
        self.prefix = data_dir.rstrip(os.sep) + os.sep
        self.mods: dict[str, Any] = {}
        self._n = -1

    def __enter__(self):
        sys.path.insert(0, self.dir)
        sys.modules.update(self.mods)
        self._n = len(sys.modules)
        return self

    def __exit__(self, *exc):
        if len(sys.modules) != self._n or not self.mods:
            for name, mod in list(sys.modules.items()):
                f = getattr(mod, "__file__", None)
                if f and f.startswith(self.prefix):
                    self.mods[name] = mod
        for name in self.mods:
            sys.modules.pop(name, None)
        try:
            sys.path.remove(self.dir)
        except ValueError:
            pass
        return False


def _call(fn, soft_s: float, game_idx: int, role: str, *args):
    """Run one bot call under the protocol markers and a SIGALRM hard limit; return (value, seconds)."""
    hard = hard_limit_s(soft_s)
    CHANNEL.write(f"c {game_idx} {role} {hard:.3f}\n")
    signal.setitimer(signal.ITIMER_REAL, hard)
    t0 = time.perf_counter()
    try:
        value = fn(*args)
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        CHANNEL.write("e\n")
    return value, time.perf_counter() - t0


class BotHandle:
    """One Bot instance for one seat (a submission or a baseline)."""

    def __init__(
        self,
        adapter,
        spec: str,
        seat: int,
        seed: int,
        limits: dict[str, Any],
        role: str,
        game_idx: int,
    ):
        self.adapter = adapter
        self.spec = spec
        self.seat = int(seat)
        self.role = role
        self.trusted = is_baseline(spec)
        self.bot = None
        self.scope: _ModuleScope | None = None
        self.init_error: MatchFailure | None = None
        self.init_s = 0.0
        self.init_time_s = float(limits.get("init_time_s", 5.0))
        self.move_clock = str(limits.get("move_clock", "wall") or "wall")
        self.cpu = _CpuStats()
        self._load(seed, game_idx)

    def _load(self, seed: int, game_idx: int) -> None:
        if self.trusted:
            self.bot = self.adapter.create_baseline(
                self.spec.split(":", 1)[1], self.seat, seed
            )
            return
        p = Path(self.spec).resolve()
        data_dir = str(p if p.is_dir() else p.parent)
        bot_file = p / "bot.py" if p.is_dir() else p
        if not bot_file.is_file():
            self.init_error = BotCrash(f"bot.py not found in {self.spec}")
            return
        self.scope = _ModuleScope(data_dir)
        game_id = self.adapter.game_id

        def construct():
            spec = importlib.util.spec_from_file_location("submission_bot", bot_file)
            if spec is None or spec.loader is None:
                raise ImportError(f"Cannot load {bot_file}")
            module = importlib.util.module_from_spec(spec)
            sys.modules["submission_bot"] = module
            spec.loader.exec_module(module)
            if not hasattr(module, "Bot"):
                raise AttributeError(f"{bot_file} does not define 'Bot'")
            return module.Bot(game_id, self.seat, seed, data_dir)

        try:
            with self.scope:
                self.bot, self.init_s = _call(
                    construct, self.init_time_s, game_idx, self.role
                )
            if self.init_s > self.init_time_s:
                raise BotTimeout(
                    f"Bot __init__ exceeded {self.init_time_s}s (took {self.init_s:.2f}s)"
                )
        except MatchFailure as e:
            self.bot, self.init_error = None, e
        except _HardLimit:
            self.bot = None
            self.init_error = BotTimeout(
                f"Bot __init__ killed after {hard_limit_s(self.init_time_s):.1f}s"
            )
        except BaseException as e:  # noqa: BLE001  (SystemExit etc. from a bot)
            import traceback

            self.bot = None
            self.init_error = BotCrash(
                f"Bot init crashed: {type(e).__name__}: {e}",
                traceback.format_exc()[-2000:],
            )

    def decide(
        self,
        obs: dict[str, Any],
        legal: list[int],
        sample_rng: random.Random,
        game_idx: int,
    ) -> int:
        bot = self.bot
        if bot is None:
            raise BotCrash("Bot instance is None")
        move_time_s = float(obs["move_time_s"])
        use_probs = hasattr(bot, "action_probs") and (
            self.adapter.legacy_action_probs or not hasattr(bot, "act")
        )
        fn = bot.action_probs if use_probs else bot.act
        # The in-process path runs on the referee's own thread: thread_time() around the call is the bot's CPU
        # (the process paths are measured with psutil on the bot process instead).
        cpu0 = time.thread_time()
        try:
            if self.trusted:
                value = fn(obs)
                dt = 0.0
            else:
                with self.scope:
                    value, dt = _call(fn, move_time_s, game_idx, self.role, obs)
        except MatchFailure:
            raise
        except _HardLimit:
            raise BotTimeout(f"Decision killed after {hard_limit_s(move_time_s):.1f}s")
        except BaseException as e:  # noqa: BLE001
            import traceback

            raise BotCrash(f"{type(e).__name__}: {e}", traceback.format_exc()[-2000:])
        cpu_dt = time.thread_time() - cpu0
        self.cpu.add(cpu_dt)
        if not self.trusted:
            _check_move_budget(self.move_clock, dt, cpu_dt, move_time_s)
        if use_probs:
            return _sample(value, legal, sample_rng)
        return _as_action(value, legal)


def _as_action(value: Any, legal: list[int]) -> int:
    if isinstance(value, bool) or not isinstance(value, numbers.Real):
        raise BotIllegalAction(f"Bot returned a non-integer action: {value!r}")
    if not float(value).is_integer():
        raise BotIllegalAction(f"Bot returned a non-integer action: {value!r}")
    action = int(value)
    if action not in legal:
        raise BotIllegalAction(f"Action {action} is not legal (legal: {legal[:50]})")
    return action


def _sample(probs: Any, legal: list[int], rng: random.Random) -> int:
    if not isinstance(probs, dict):
        raise BotMalformedActionProbs(
            f"action_probs did not return a dict, got {type(probs).__name__}"
        )
    legal_set = set(legal)
    actions, weights, total = [], [], 0.0
    for a, p in probs.items():
        try:
            a, p = int(a), float(p)
        except (TypeError, ValueError):
            raise BotMalformedActionProbs(f"Unparseable entry {a!r}: {p!r}")
        if a not in legal_set:
            raise BotMalformedActionProbs(
                f"Action {a} not in legal actions {legal[:50]}"
            )
        if p < -1e-7 or math.isnan(p):
            raise BotMalformedActionProbs(f"Negative probability {p} for action {a}")
        total += p
        actions.append(a)
        weights.append(max(0.0, p))
    if abs(total - 1.0) > 1e-4:
        raise BotMalformedActionProbs(f"Probabilities sum to {total:.6f}, expected 1.0")
    if sum(weights) <= 0:
        raise BotMalformedActionProbs("All probabilities are zero")
    return rng.choices(actions, weights=weights)[0]


# -----------------------------------------------------------------------------------------------------------------
# One sandboxed bot process per OpenSpiel bot, per game.
# -----------------------------------------------------------------------------------------------------------------

_FAILURE_CLASSES = {
    "timeout": BotTimeout,
    "crash": BotCrash,
    "illegal_action": BotIllegalAction,
    "malformed_action_probs": BotMalformedActionProbs,
}


def use_bot_process(adapter) -> bool:
    return adapter.engine == "openspiel" and os.environ.get(BOT_PROCESS_ENV, "1") != "0"


def use_fork_server(adapter) -> bool:
    """One sandboxed fork server per bot per pairing (the default for OpenSpiel).
    BENCH_FORK_SERVER=0 falls back to a fresh sandboxed process per game."""
    return use_bot_process(adapter) and os.environ.get(FORK_SERVER_ENV, "1") != "0"


def _rng_payload(rng: random.Random | None) -> list | None:
    if rng is None:
        return None
    version, state, gauss = rng.getstate()
    return [version, [int(x) for x in state], gauss]


def _pack_tag_view(raw) -> dict[str, Any]:
    """One TAG seat view as JSON: the generic Kryo blob, TAG's global Component.ID
    counter, and the internal state of every Random field on the view. Runtime-created components
    draw IDs from that JVM-global counter, so the child must start every frame from the referee's
    value; Kryo does not restore a Random's future draw sequence, so the child also re-seeds the
    view's Randoms from the referee's values (a dice game's forward model and every search copy
    draw from them). The view itself is untouched (its ElapsedCpuTimer beans are nulled only for
    the blob and replaced with fresh ones afterwards - nothing in play reads them)."""
    from tag_games import kryo

    blob = kryo.serialize_view(raw)
    return {
        "blob": base64.b64encode(blob).decode(),
        "counter": kryo.get_component_counter(),
        "randoms": kryo.capture_randoms(raw),
    }


def _pack_obs(obs: dict[str, Any]) -> dict[str, Any]:
    """Match_worker's observation as JSON. A pyspiel state is a function of its full action history, so the bot
    process can rebuild the very same seat view; its RNG state keeps step()/redraw() identical. A TAG seat view is
    a generic Kryo blob of the Java state plus the Component.ID counter."""
    out: dict[str, Any] = {}
    for key, value in obs.items():
        if key == "state" and value is not None and hasattr(value, "raw"):
            raw = value.raw
            if hasattr(raw, "full_history"):
                out[key] = {
                    "history": [int(pa.action) for pa in raw.full_history()],
                    "rng_state": _rng_payload(getattr(value, "_rng", None)),
                    "uniform_size": int(getattr(value, "_uniform_chance_size", 0) or 0),
                }
            elif hasattr(raw, "getGameType"):
                out[key] = _pack_tag_view(raw)
            else:
                raise BotCrash(
                    f"cannot pack a seat view of {type(value).__name__} for a bot process"
                )
        else:
            out[key] = value
    return out


class _BotFrames:
    """4-byte length-prefixed JSON frames on the child's stdin/stdout."""

    MAX_FRAME = 64 << 20

    def __init__(self, fd_in: int, fd_out: int, on_wait):
        self.fd_in, self.fd_out, self.on_wait = fd_in, fd_out, on_wait
        self.buf = b""

    def send(self, obj: dict) -> None:
        data = json.dumps(obj, separators=(",", ":")).encode()
        buf = struct.pack(">I", len(data)) + data
        while buf:
            n = os.write(self.fd_out, buf)
            buf = buf[n:]

    def recv(self, deadline: float) -> dict | None:
        while True:
            if len(self.buf) >= 4:
                (n,) = struct.unpack(">I", self.buf[:4])
                if n > self.MAX_FRAME:
                    raise BotCrash(f"bot sent an oversized frame ({n} bytes)")
                if len(self.buf) >= 4 + n:
                    body, self.buf = self.buf[4 : 4 + n], self.buf[4 + n :]
                    return json.loads(body)
            wait = deadline - time.monotonic()
            if wait <= 0:
                return None
            ready, _, _ = select.select([self.fd_in], [], [], min(wait, 0.1))
            if not ready:
                self.on_wait()
                continue
            chunk = os.read(self.fd_in, 1 << 16)
            if not chunk:
                return None
            self.buf += chunk


def _bot_host_command(
    adapter,
    spec: str,
    role: str,
    limits: dict[str, Any],
    opponent_spec: str | None,
    tmp_dir: Path,
    fork_server: bool = False,
) -> tuple[list[str], dict[str, str]]:
    """The sandboxed bot_host.py command and env for one bot (fresh process or fork server): its own submission,
    the interpreter and engine libraries readable, the opponent's submission denied, writes only under tmp_dir.
    The thread-count env vars are set before any import, so no forked child inherits a BLAS worker pool.
    A TAG host (engine "tag") starts a JVM in-process (JPype), so it also reads the tag_games
    package (core, kryo, the Kryo jars under tag_games/jars/); the JDK lives outside the repo and stays readable
    through the profile's default allow."""
    cmd = [
        sys.executable,
        "-B",
        str(BOT_HOST_SCRIPT),
        "--engine",
        adapter.engine,
        "--game",
        adapter.game_id,
    ]
    if fork_server:
        cmd.append("--fork-server")
    cmd += ["--spec", spec, "--role", role, "--limits", json.dumps(limits)]
    harness = CODE_ROOT / "harness"
    listable = [PROJECT_ROOT, CODE_ROOT, harness, CODE_ROOT / "tag_games"]
    readable = [
        Path(sys.executable).parent.parent,
        CODE_ROOT / "gameapi",
        PROJECT_ROOT / "novel_games",
        CODE_ROOT / "common",
        CODE_ROOT / "config.toml",
        harness / "__init__.py",
        harness / "match_worker.py",
        harness / "config.py",
        harness / "games",
        BOT_HOST_SCRIPT,
        CODE_ROOT / "tag_games" / "__init__.py",
    ]
    from arena import wasm_path

    if wasm_path(spec) is not None:
        cmd[2] = str(CODE_ROOT / "arena" / "bot_host.py")
        readable.append(CODE_ROOT / "arena")
    if adapter.engine == "tag":
        # The whole package: core, kryo, observations, baselines and the Kryo jars under jars/.
        readable += [CODE_ROOT / "tag_games", PROJECT_ROOT / "tag_games" / "jars"]
    readable += adapter.worker_readable_paths()
    denied: list[Path] = []
    if is_baseline(spec):
        readable += [harness / "baselines", CODE_ROOT / "tag_games" / "baselines.py"]
        if spec.split(":", 1)[1] not in _public_baselines(adapter.game_id):
            local_read, local_list = local_baseline_paths()
            readable += local_read
            listable += local_list
    else:
        p = Path(spec).resolve()
        readable.append(p if p.is_dir() else p.parent)
        if opponent_spec and not is_baseline(opponent_spec):
            q = Path(opponent_spec).resolve()
            q = q if q.is_dir() else q.parent
            own = p if p.is_dir() else p.parent
            # Self-play shares one directory, and a practice match of `.` against `.practice/v1` puts this bot
            # inside its opponent's directory: denying that would lock the bot out of its own files.
            if not own.is_relative_to(q):
                denied.append(q)
    # Secrets the (allow default) profile would otherwise leave readable: the seed key. engine.py owns the list
    # (a sandboxed bot process must never read it, or every derived seed is guessable); the fallback covers a
    # profile built where engine cannot be imported.
    try:
        from harness.engine import _denied_reads

        denied += _denied_reads()
    except Exception:
        override = os.environ.get("BENCH_SEED_KEY_FILE")
        if override:
            denied.append(Path(override).expanduser())
        denied.extend(
            [
                Path.home() / ".config" / "bench" / "seed.key",
                Path.home() / ".config" / "tracka" / "seed.key",
                PROJECT_ROOT / "secrets" / "native_seed.key",
            ]
        )
    from common import isolation

    backend = isolation.select_bot_backend()
    if backend.name != "none":
        cmd = backend.wrap_isolated_bot_command(
            cmd,
            repo_root=PROJECT_ROOT,
            readable_paths=readable,
            listable_dirs=listable,
            tmp_dir=tmp_dir,
            denied_read_paths=denied,
            allow_gpu=os.environ.get(BOT_GPU_ENV, "1") != "0",
        )
    from harness.isolation_record import without_operator_vars

    env = without_operator_vars(os.environ)
    for var in (
        "OMP_NUM_THREADS",
        "MKL_NUM_THREADS",
        "VECLIB_MAXIMUM_THREADS",
        "OPENBLAS_NUM_THREADS",
        "NUMEXPR_NUM_THREADS",
    ):
        env[var] = "1"
    env.update(PYTHONPATH=str(CODE_ROOT), PYTHONUNBUFFERED="1", TMPDIR=str(tmp_dir))
    return cmd, env


def _reply_of(reply: dict | None, ok: tuple[str, ...]) -> dict:
    """Map one bot-host reply to a value, a MatchFailure, or (reply None) a closed-channel crash."""
    if reply is None:
        raise BotCrash("Bot process closed its channel without a reply")
    kind = reply.get("t")
    if kind in ok:
        return reply
    if kind == "fail":
        cls = _FAILURE_CLASSES.get(reply.get("ft"), BotCrash)
        raise cls(reply.get("msg", "bot failure"), reply.get("tb", ""))
    if kind == "fatal":
        raise BotCrash(reply.get("msg", "bot host failure"), reply.get("tb", ""))
    raise BotCrash(f"Unexpected bot reply {kind!r} (forged channel frame?)")


class _BotProtocol:
    """The referee-side protocol for one bot process (a fresh bot_host.py child, or a child forked by a fork
    server): length-prefixed JSON frames, the referee's own wall and CPU clocks, the move-clock budget. The
    bot process never reports a time; every number here is measured by the referee."""

    def __init__(self, spec: str, role: str, limits: dict[str, Any]):
        self.spec, self.role = spec, role
        self.move_clock = str(limits.get("move_clock", "wall") or "wall")
        self.cpu = _CpuStats()
        self.meter = _BotCpuMeter()
        self.init_error: MatchFailure | None = None
        self.init_s = 0.0

    def _request(
        self, msg: dict, timeout_s: float, ok: tuple[str, ...] = ("ok", "act")
    ) -> dict:
        """One round trip; a silent channel raises, and the cpu clock classifies a silent-but-alive bot process
        as the wall-cap timeout it is."""
        reply = self._raw_request(msg, timeout_s)
        return _reply_of(reply, ok)

    def _raw_request(self, msg: dict, timeout_s: float) -> dict | None:
        raise NotImplementedError

    def _channel_alive(self) -> bool:
        raise NotImplementedError

    def _init_handshake(self, game_idx: int, do_init, limits: dict[str, Any]) -> None:
        """The init (or spawn+init) handshake under the protocol markers: the orchestrator sees the c/e markers
        and the referee times the round trip on its own clock."""
        init_time_s = float(limits.get("init_time_s", 5.0))
        try:
            _, dt = _call(do_init, init_time_s, game_idx, self.role)
            self.init_s = dt
        except MatchFailure as e:
            self.init_error = e
        except _HardLimit:
            self.init_error = BotTimeout(
                f"Bot __init__ killed after {hard_limit_s(init_time_s):.1f}s"
            )
        except BaseException as e:  # noqa: BLE001
            self.init_error = BotCrash(f"Bot init crashed: {type(e).__name__}: {e}")

    def decide(
        self,
        obs: dict[str, Any],
        legal: list[int],
        sample_rng: random.Random,
        game_idx: int,
    ) -> int:
        move_time_s = float(obs["move_time_s"])
        msg = {
            "t": "act",
            "g": game_idx,
            "obs": _pack_obs(obs),
            "sample": _rng_payload(sample_rng),
        }
        budget = _move_request_budget(move_time_s, self.move_clock)
        cpu0 = self.meter.cpu_s()

        def round_trip():
            reply = self._raw_request(msg, budget)
            if reply is None:
                if self.move_clock == "cpu" and self._channel_alive():
                    raise BotTimeout(
                        f"Decision exceeded the {MOVE_CLOCK_WALL_CAP:.0f}x wall hard cap "
                        f"({MOVE_CLOCK_WALL_CAP * move_time_s:.4f}s)"
                    )
                raise BotCrash("Bot process closed its channel without a reply")
            return reply

        try:
            reply, dt = _call(round_trip, move_time_s, game_idx, self.role)
        except MatchFailure:
            raise
        except _HardLimit:
            raise BotTimeout(f"Decision killed after {hard_limit_s(move_time_s):.1f}s")
        except BaseException as e:  # noqa: BLE001
            raise BotCrash(f"{type(e).__name__}: {e}")
        cpu1 = self.meter.cpu_s()
        cpu_dt = cpu1 - cpu0 if cpu0 is not None and cpu1 is not None else None
        if cpu_dt is not None:
            self.cpu.add(cpu_dt)
        reply = _reply_of(reply, ("act",))
        _check_move_budget(self.move_clock, dt, cpu_dt, move_time_s)
        rs = reply.get("sample")
        if rs is not None:
            sample_rng.setstate((rs[0], tuple(rs[1]), rs[2]))
        return int(reply["a"])


class BotProcess(_BotProtocol):
    """The referee's handle for one bot: a fresh sandboxed bot_host.py child, started before each game
    (used when BENCH_FORK_SERVER=0)."""

    def __init__(
        self,
        adapter,
        spec: str,
        seat: int,
        seed: int,
        limits: dict[str, Any],
        role: str,
        game_idx: int,
        tmp_root: Path,
        opponent_spec: str | None = None,
    ):
        super().__init__(spec, role, limits)
        self.seat, self.game_idx = int(seat), int(game_idx)
        self.tmp_dir = Path(
            tempfile.mkdtemp(prefix=f"g{game_idx}_{role}_", dir=str(tmp_root))
        )
        cmd, env = _bot_host_command(
            adapter, spec, role, limits, opponent_spec, self.tmp_dir
        )
        self.proc = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            env=env,
            cwd=str(CODE_ROOT),
            bufsize=0,
            start_new_session=True,
        )
        self.frames = _BotFrames(
            self.proc.stdout.fileno(), self.proc.stdin.fileno(), self._check_memory
        )
        self.meter.set_pid(self.proc.pid)
        init_time_s = float(limits.get("init_time_s", 5.0))
        self._init_handshake(
            game_idx,
            lambda: self._request(
                {
                    "t": "init",
                    "g": game_idx,
                    "seat": seat,
                    "seed": seed,
                    "limits": limits,
                },
                hard_limit_s(init_time_s) + 1.0,
            ),
            limits,
        )

    def _raw_request(self, msg: dict, timeout_s: float) -> dict | None:
        self.frames.send(msg)
        return self.frames.recv(time.monotonic() + timeout_s)

    def _channel_alive(self) -> bool:
        return self.proc.poll() is None

    def _kill(self) -> None:
        try:
            os.killpg(self.proc.pid, signal.SIGKILL)
        except Exception:
            pass
        try:
            self.proc.kill()
        except Exception:
            pass
        try:
            self.proc.wait(timeout=2)
        except Exception:
            pass

    def _check_memory(self) -> None:
        if self.proc.poll() is not None:
            return
        rss_mb = _process_rss_mb(self.proc.pid)
        if rss_mb is not None and rss_mb > BOT_MEM_MB:
            self._kill()
            raise BotCrash(
                f"Bot RSS {rss_mb:.0f} MiB exceeded the {BOT_MEM_MB} MiB cap"
            )

    def close(self) -> None:
        try:
            if self.proc.stdin is not None:
                self.proc.stdin.close()
        except OSError:
            pass
        try:
            self.proc.wait(timeout=1.0)
        except subprocess.TimeoutExpired:
            self._kill()
        shutil.rmtree(self.tmp_dir, ignore_errors=True)


# -----------------------------------------------------------------------------------------------------------------
# Fork server: one sandboxed process per bot per pairing, one child per game.
# -----------------------------------------------------------------------------------------------------------------


class BotForkServer:
    """One sandboxed process per bot per pairing. It imports harness code, pyspiel and numpy only - never the
    bot's module - and forks one child per game; the child imports the bot's module, plays that game and exits,
    and the referee empties its temp dir after each game, so no bot code, state or file carries across games
    while the interpreter, pyspiel and numpy import cost is paid once per pairing instead of per game. The
    sandboxed server cannot signal its children (BOT_ISOLATION_RULES), so the referee kills a hung child; the
    server only closes its pipes and reaps."""

    def __init__(
        self,
        adapter,
        spec: str,
        role: str,
        limits: dict[str, Any],
        opponent_spec: str | None,
        tmp_root: Path,
    ):
        self.adapter, self.spec, self.role, self.limits = adapter, spec, role, limits
        self.tmp_dir = (
            tmp_root / role
        )  # the only writable place; the referee empties it after each game
        self.tmp_dir.mkdir(parents=True, exist_ok=True)
        self.child_pid: int | None = None
        self.healthy = True
        self.start_error: MatchFailure | None = None
        try:
            cmd, env = _bot_host_command(
                adapter,
                spec,
                role,
                limits,
                opponent_spec,
                self.tmp_dir,
                fork_server=True,
            )
            self.proc = subprocess.Popen(
                cmd,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                env=env,
                cwd=str(CODE_ROOT),
                bufsize=0,
                start_new_session=True,
            )
        except BaseException as e:  # noqa: BLE001
            self.proc, self.healthy = None, False
            self.start_error = BotCrash(
                f"fork server did not start: {type(e).__name__}: {e}"
            )
            return
        # No handshake: the first spawn of the shard confirms the server and its imports are up.
        self.frames = _BotFrames(
            self.proc.stdout.fileno(), self.proc.stdin.fileno(), self._check_memory
        )

    def _down(self, why: str) -> BotCrash:
        self.healthy = False
        return BotCrash(self.start_error.message if self.start_error else why)

    def raw_request(self, msg: dict, timeout_s: float) -> dict | None:
        """One control-channel round trip without reply validation (spawn, relayed frames, end)."""
        if not self.healthy:
            raise self._down("fork server is not running")
        if self.proc.poll() is not None:
            raise self._down("fork server exited before replying")
        self.frames.send(msg)
        reply = self.frames.recv(time.monotonic() + timeout_s)
        if reply is None and self.proc.poll() is not None:
            self.healthy = False  # the channel is closed for good; a mere deadline miss leaves it healthy
        return reply

    def request(
        self, msg: dict, timeout_s: float, ok: tuple[str, ...] = ("ok", "act")
    ) -> dict:
        return _reply_of(self.raw_request(msg, timeout_s), ok)

    def spawn(
        self, game_idx: int, seat: int, seed: int, limits: dict[str, Any]
    ) -> BotForkChild:
        return BotForkChild(self, game_idx, seat, seed, limits)

    def end_child(self, child: BotForkChild) -> None:
        """End the child's game: the server closes its pipes and reaps it. Stale frames from a timed-out game
        are drained so the next spawn starts on a clean channel; a server that cannot reap is rebuilt before the
        next game."""
        if not self.healthy or self.proc.poll() is not None:
            self.healthy = False
            return
        try:
            self.frames.send({"t": "end"})
            deadline = time.monotonic() + 5.0
            while True:
                reply = self.frames.recv(deadline)
                if reply is None:
                    self.healthy = False
                    return
                if reply.get("t") == "ended":
                    return  # anything else is a stale fail/act frame from the finished game: discard it
        except (OSError, MatchFailure):
            self.healthy = False

    def _check_memory(self) -> None:
        """The RSS cap on whichever process of this bot is live: the game's child, or - between games - the
        bot-code-free server itself."""
        if self.proc is None or self.proc.poll() is not None:
            return
        pid = self.child_pid if self.child_pid is not None else self.proc.pid
        rss_mb = _process_rss_mb(pid)
        if rss_mb is not None and rss_mb > BOT_MEM_MB:
            if self.child_pid is not None:
                try:
                    os.kill(self.child_pid, signal.SIGKILL)
                except OSError:
                    pass
            else:
                try:
                    os.killpg(self.proc.pid, signal.SIGKILL)
                except OSError:
                    pass
                self.healthy = False
            raise BotCrash(
                f"Bot RSS {rss_mb:.0f} MiB exceeded the {BOT_MEM_MB} MiB cap"
            )

    def close(self) -> None:
        self.healthy = False
        if self.proc is None:
            return
        try:
            if self.proc.stdin is not None:
                self.proc.stdin.close()
        except OSError:
            pass
        try:
            self.proc.wait(timeout=1.0)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(self.proc.pid, signal.SIGKILL)
            except OSError:
                pass
            try:
                self.proc.kill()
            except OSError:
                pass
            try:
                self.proc.wait(timeout=2)
            except Exception:
                pass


class BotForkChild(_BotProtocol):
    """One game's bot: a child the fork server forked for this game (no exec; no bot code ran in the parent).
    Frames travel through the server's channel verbatim; the pid the server reports is what the referee's
    psutil clocks and RSS cap watch."""

    def __init__(
        self,
        server: BotForkServer,
        game_idx: int,
        seat: int,
        seed: int,
        limits: dict[str, Any],
    ):
        super().__init__(server.spec, server.role, limits)
        self.server, self.seat, self.game_idx = server, int(seat), int(game_idx)
        self.pid: int | None = None
        self.tmp_dir = (
            server.tmp_dir / f"g{game_idx}"
        )  # the child's TMPDIR; the referee empties it after the game
        self.tmp_dir.mkdir(exist_ok=True)
        init_time_s = float(limits.get("init_time_s", 5.0))

        def spawn_and_init():
            reply = self.server.request(
                {"t": "spawn", "g": game_idx, "tmp": str(self.tmp_dir)},
                hard_limit_s(init_time_s) + 1.0,
                ok=("forked",),
            )
            self.pid = int(reply["pid"])
            server.child_pid = self.pid
            self.meter.set_pid(self.pid)
            return self.server.request(
                {
                    "t": "init",
                    "g": game_idx,
                    "seat": seat,
                    "seed": seed,
                    "limits": limits,
                },
                hard_limit_s(init_time_s) + 1.0,
            )

        self._init_handshake(game_idx, spawn_and_init, limits)

    def _raw_request(self, msg: dict, timeout_s: float) -> dict | None:
        return self.server.raw_request(msg, timeout_s)

    def _channel_alive(self) -> bool:
        if (
            self.pid is None
            or self.server.proc is None
            or self.server.proc.poll() is not None
        ):
            return False
        try:
            import psutil

            return psutil.pid_exists(self.pid)
        except Exception:
            return True

    def close(self) -> None:
        # The referee (unsandboxed) kills the child: the server cannot signal it. A healthy child has already
        # exited at the pipe EOF of the server's "end"; either way the server reaps it.
        if self.pid is not None:
            try:
                os.kill(self.pid, signal.SIGKILL)
            except OSError:
                pass
        if self.server.child_pid == self.pid:
            self.server.child_pid = None
        self.server.end_child(self)


# -----------------------------------------------------------------------------------------------------------------
# TAG bot processes: one sandboxed bot_host.py child per bot per pairing, own JVM.
# -----------------------------------------------------------------------------------------------------------------


def use_tag_bot_process(adapter) -> bool:
    """Eligible TAG games (seat views round-trip across JVMs) run each bot in its own sandboxed
    process, opt-in with BENCH_TAG_BOT_PROCESS=1 (off: every TAG game in-process)."""
    from harness.games.tag_adapter import use_tag_bot_process as enabled

    return adapter.engine == "tag" and enabled(adapter.game_id)


class TAGBotHost:
    """One sandboxed bot_host.py child per bot per pairing. The child keeps its own
    JVM for the whole pairing - a warm JIT keeps search at in-process speed - and an init frame per
    game rebuilds the Bot (fresh Bot object, game id, seat, seed), so no Bot instance or module
    static of one game plays the next. The referee measures the child's CPU with psutil (the JVM
    runs inside the same process via JPype, so every Java thread is covered) and polls its RSS
    while waiting for a reply. A host that dies costs the bot the game it was playing; the next
    game rebuilds it, exactly like a dead fork server."""

    def __init__(
        self,
        adapter,
        spec: str,
        role: str,
        limits: dict[str, Any],
        opponent_spec: str | None,
        pair_root: Path,
    ):
        self.adapter, self.spec, self.role, self.limits = adapter, spec, role, limits
        self.tmp_dir = (
            pair_root / role
        )  # the child's only writable place; emptied after each game
        self.tmp_dir.mkdir(parents=True, exist_ok=True)
        self.start_error: MatchFailure | None = None
        self.proc = None
        self.meter = _BotCpuMeter()
        try:
            cmd, env = _bot_host_command(
                adapter, spec, role, limits, opponent_spec, self.tmp_dir
            )
            self.proc = subprocess.Popen(
                cmd,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                env=env,
                cwd=str(CODE_ROOT),
                bufsize=0,
                start_new_session=True,
            )
        except BaseException as e:  # noqa: BLE001
            self.start_error = BotCrash(
                f"TAG bot host did not start: {type(e).__name__}: {e}"
            )
            return
        self.frames = _BotFrames(
            self.proc.stdout.fileno(), self.proc.stdin.fileno(), self._check_memory
        )
        self.meter.set_pid(self.proc.pid)

    def alive(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def raw_request(self, msg: dict, timeout_s: float) -> dict | None:
        """One channel round trip without reply validation; a reply that never came is classified
        by _BotProtocol.decide (a live host under a cpu clock is a wall-cap timeout, a dead one a
        closed-channel crash)."""
        if not self.alive():
            raise BotCrash("TAG bot host is not running")
        self.frames.send(msg)
        return self.frames.recv(time.monotonic() + timeout_s)

    def _check_memory(self) -> None:
        if not self.alive():
            return
        rss_mb = _process_rss_mb(self.proc.pid)
        if rss_mb is not None and rss_mb > BOT_MEM_MB:
            self._kill()
            raise BotCrash(
                f"Bot RSS {rss_mb:.0f} MiB exceeded the {BOT_MEM_MB} MiB cap"
            )

    def _kill(self) -> None:
        try:
            os.killpg(self.proc.pid, signal.SIGKILL)
        except Exception:
            pass
        try:
            self.proc.kill()
        except Exception:
            pass
        try:
            self.proc.wait(timeout=2)
        except Exception:
            pass

    def close(self) -> None:
        if self.proc is None:
            return
        try:
            if self.proc.stdin is not None:
                self.proc.stdin.close()
        except OSError:
            pass
        try:
            self.proc.wait(timeout=1.0)
        except subprocess.TimeoutExpired:
            self._kill()


class TAGBotSeat(_BotProtocol):
    """One game's seat on a persistent TAGBotHost: the per-game init frame (fresh Bot object, game
    id, seat, seed) and the per-move act frames travel through the host's channel. Closing the seat
    does not end the host - the JVM stays warm for the pairing's next game; the referee empties the
    host's temp dir after every game so nothing a bot wrote carries across games."""

    def __init__(
        self,
        host: TAGBotHost,
        game_idx: int,
        seat: int,
        seed: int,
        limits: dict[str, Any],
    ):
        super().__init__(host.spec, host.role, limits)
        self.host, self.seat, self.game_idx = host, int(seat), int(game_idx)
        self.meter = host.meter  # CPU and RSS watch the persistent child process
        if host.start_error is not None:
            self.init_error = host.start_error
            return
        init_time_s = float(limits.get("init_time_s", 5.0))
        self._init_handshake(
            game_idx,
            lambda: self._request(
                {
                    "t": "init",
                    "g": game_idx,
                    "seat": seat,
                    "seed": seed,
                    "limits": limits,
                },
                hard_limit_s(init_time_s) + 1.0,
            ),
            limits,
        )

    def _raw_request(self, msg: dict, timeout_s: float) -> dict | None:
        return self.host.raw_request(msg, timeout_s)

    def _channel_alive(self) -> bool:
        return self.host.alive()

    def close(self) -> None:
        pass  # the host outlives the game


def _tag_host(
    hosts: dict,
    adapter,
    specs: dict,
    role: str,
    limits: dict[str, Any],
    pair_root: Path,
) -> TAGBotHost:
    """The role's persistent TAG bot host, rebuilt when the previous one died: a dead host costs the
    bot the game it was playing, not the rest of the shard."""
    h = hosts.get(role)
    if h is None or not h.alive():
        if h is not None:
            h.close()
        h = TAGBotHost(
            adapter,
            specs[role],
            role,
            limits,
            specs["b" if role == "a" else "a"],
            pair_root,
        )
        hosts[role] = h
    return h


def _public_baselines(game_name: str) -> list[str]:
    from harness.baselines import PUBLIC_BASELINES

    return PUBLIC_BASELINES.get(game_name, [])


# -----------------------------------------------------------------------------------------------------------------
# Referee
# -----------------------------------------------------------------------------------------------------------------


def read_seeds() -> dict[str, list[int]]:
    """The shard's per-game seeds from stdin: {game index: [engine, view, bot seat 0, bot seat 1, sampler]}.

    engine.py derives them by HMAC from the seed key. Stdin, not argv: a bot shares this process and could read
    sys.argv.
    """
    try:
        payload = json.loads(sys.stdin.read() or "{}")
    except ValueError as e:
        raise SystemExit(f"match_worker: stdin is not a JSON seed payload: {e}")
    seeds = payload.get("seeds")
    if not isinstance(seeds, dict) or not seeds:
        raise SystemExit(
            "match_worker: no seeds on stdin. Game seeds come from engine.run_match/run_shard (the "
            "seed key in ~/.config/bench/seed.key, or legacy fallback); this referee derives none of its own."
        )
    return seeds


def _fail_rec(
    game_idx: int, seat: int, spec: str, e: MatchFailure, init: bool = False
) -> dict[str, Any]:
    return {
        "game_idx": game_idx,
        "player": seat,
        "spec": spec,
        "failure_type": e.failure_type,
        "details": ("Init failure: " if init else "") + e.message,
        "traceback": str(e.details)[-2000:],
    }


def play_game(
    adapter,
    handles: dict[str, BotHandle],
    specs: dict[str, str],
    game_idx: int,
    seeds: list[int],
    limits: dict[str, Any],
) -> dict[str, Any]:
    """Play one game with the game's five derived seeds. Seat of A is 0 on even game indices. Returns the per-game
    record for A's perspective."""
    seat_of = {"a": 0, "b": 1} if game_idx % 2 == 0 else {"a": 1, "b": 0}
    role_at = {s: r for r, s in seat_of.items()}
    move_time_s = float(limits.get("move_time_s", 0.2))
    fails: dict[str, list[dict[str, Any]]] = {"a": [], "b": []}

    actions_taken: list[int] = []

    def forfeit(loser_role: str, rec: dict[str, Any], decisions: int) -> dict[str, Any]:
        fails[loser_role].append(rec)
        loser = seat_of[loser_role]
        rets, margins = adapter.forfeit(loser)
        sa = 0.0 if loser_role == "a" else 1.0
        return {
            "g": game_idx,
            "ra": rets[seat_of["a"]],
            "rb": rets[seat_of["b"]],
            "ma": margins[seat_of["a"]],
            "sa": sa,
            "n": decisions,
            "actions": actions_taken,
            "fa": fails["a"],
            "fb": fails["b"],
        }

    for role in ("a", "b"):
        h = handles[role]
        if h.init_error is not None:
            return forfeit(
                role,
                _fail_rec(
                    game_idx, seat_of[role], specs[role], h.init_error, init=True
                ),
                0,
            )

    rs = adapter.new_game(seeds[0])
    view_rng = random.Random(seeds[1])
    sample_rng = random.Random(seeds[4])
    decisions = 0
    while not rs.is_terminal():
        seat = rs.current_player()
        role = role_at[seat]
        legal = rs.legal_actions()
        if not legal:
            raise RuntimeError(
                f"Non-terminal {adapter.game_id} state has no legal actions for seat {seat}"
            )
        obs = {
            "player_id": seat,
            "game_name": adapter.game_id,
            "legal_actions": list(legal),
            "action_names": rs.action_names(),
            "move_time_s": move_time_s,
            "state": rs.seat_view(seat, view_rng),
        }
        obs.update(rs.native_obs(seat))
        try:
            action = handles[role].decide(obs, legal, sample_rng, game_idx)
        except MatchFailure as e:
            return forfeit(role, _fail_rec(game_idx, seat, specs[role], e), decisions)
        rs.apply_action(action)
        decisions += 1
        actions_taken.append(action)

    rets, margins, outcome = rs.returns(), rs.margins(), rs.outcome()
    rec = {
        "g": game_idx,
        "ra": rets[seat_of["a"]],
        "rb": rets[seat_of["b"]],
        "ma": margins[seat_of["a"]],
        "sa": outcome[seat_of["a"]],
        "n": decisions,
        "fa": fails["a"],
        "fb": fails["b"],
    }
    rec["actions"] = actions_taken
    return rec


NATIVE_SUFFIXES = (".so", ".dylib")
_NATIVE_MAGIC = (
    b"\xcf\xfa\xed\xfe",
    b"\xce\xfa\xed\xfe",
    b"\xfe\xed\xfa\xcf",
    b"\xfe\xed\xfa\xce",
    b"\x7fELF",
)
_FAT_MAGIC = (b"\xca\xfe\xba\xbe", b"\xbe\xba\xfe\xca")


def native_files(spec: str) -> list[str]:
    """Compiled code in a submission: files named *.so / *.dylib, or any Mach-O / ELF file (paths relative to it).
    Hidden directories are skipped: they hold tool state, not the bot (opencode's runtime leaves
    .tmp/.bun-*.dylib in every workspace)."""
    p = Path(spec).resolve()
    root = p if p.is_dir() else p.parent
    found = []
    for dirpath, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if not d.startswith("."))
        for name in sorted(files):
            f = Path(dirpath) / name
            native = name.endswith(NATIVE_SUFFIXES)
            if not native:
                try:
                    with open(f, "rb") as fh:
                        head = fh.read(8)
                except OSError:
                    head = b""
                native = head[:4] in _NATIVE_MAGIC or (
                    head[:4] in _FAT_MAGIC
                    and 0
                    < int.from_bytes(
                        head[4:8], "big" if head[:1] == b"\xca" else "little"
                    )
                    < 64
                )
            if native:
                found.append(str(f.relative_to(root)))
    return found


class NativeCodeRefused(RuntimeError):
    pass


def refuse_native(adapter, specs: list[str]) -> None:
    """Private-seed games and compiled submissions require the isolated Rust referee."""
    from harness.config import private_seeds_required

    if private_seeds_required(adapter.game_id):
        raise NativeCodeRefused(
            f"Refused: {adapter.game_id} requires the Rust referee with private game seeds and isolated bots."
        )
    if adapter.engine != "rust":
        return
    for spec in specs:
        if is_baseline(spec):
            continue
        found = native_files(spec)
        if found:
            shown = ", ".join(found[:5]) + (
                f" (+{len(found) - 5} more)" if len(found) > 5 else ""
            )
            raise NativeCodeRefused(
                f"Refused: {spec} contains compiled code ({shown}). The in-process Python referee holds the true "
                f"{adapter.game_id} state in the bots' own process, so native code may not run in it; Rust games "
                f"play such bots in the Rust referee, which runs each bot in its own process (do not set "
                f"BENCH_RUST_REFEREE=0)."
            )


def _cpu_summary(handle) -> list[float]:
    """[mean, max] CPU seconds per move for one bot of one game, measured by the referee (psutil on the bot
    process, thread_time around an in-process act call)."""
    stats = getattr(handle, "cpu", None)
    return stats.summary() if stats is not None else [0.0, 0.0]


def _empty_dir(path: Path) -> None:
    """Delete everything under `path` without following a symlink a bot left behind: nothing a child wrote
    survives into the next game."""
    try:
        entries = list(path.iterdir())
    except OSError:
        return
    for entry in entries:
        if entry.is_dir() and not entry.is_symlink():
            shutil.rmtree(entry, ignore_errors=True)
        else:
            try:
                entry.unlink()
            except OSError:
                pass


def _fork_server(
    servers: dict,
    adapter,
    specs: dict,
    role: str,
    limits: dict[str, Any],
    pair_root: Path,
) -> BotForkServer:
    """The role's fork server, rebuilt when the previous one died: a dead server costs the bot the game it was
    playing, not the rest of the shard."""
    sv = servers.get(role)
    if sv is None or not sv.healthy:
        if sv is not None:
            sv.close()
        sv = BotForkServer(
            adapter,
            specs[role],
            role,
            limits,
            specs["b" if role == "a" else "a"],
            pair_root,
        )
        servers[role] = sv
    return sv


def run_shard(
    game_name: str,
    spec_a: str,
    spec_b: str,
    game_indices: list[int],
    seeds: dict[str, list[int]],
    limits: dict[str, Any],
    emit=None,
) -> list[dict[str, Any]]:
    """Play `game_indices` with the per-game seed tables engine.py derived (see read_seeds)."""
    adapter = get_adapter(game_name)
    refuse_native(adapter, [spec_a, spec_b])
    specs = {"a": spec_a, "b": spec_b}
    isolated = use_bot_process(adapter)  # OpenSpiel only
    forked = use_fork_server(
        adapter
    )  # one fork server per bot per pairing (the default)
    tag_hosted = use_tag_bot_process(
        adapter
    )  # one persistent process per bot per pairing (TAG only)
    reuse = bool(limits.get("reuse_bots", False)) and not isolated and not tag_hosted
    kept: dict[tuple[str, int], BotHandle] = {}
    servers: dict[str, BotForkServer] = {}
    tag_hosts: dict[str, TAGBotHost] = {}
    records = []
    pair_root = (
        Path(tempfile.mkdtemp(prefix="bench-pair-", dir="/var/tmp"))
        if (forked or tag_hosted)
        else None
    )
    try:
        for g_idx in game_indices:
            g_seeds = seeds.get(str(g_idx))
            if g_seeds is None or len(g_seeds) != 5:
                raise RuntimeError(
                    f"no five derived seeds for game {g_idx}: engine.py sends them on stdin"
                )
            seat_of = {"a": 0, "b": 1} if g_idx % 2 == 0 else {"a": 1, "b": 0}
            handles: dict[str, Any] = {}
            tmp_root = (
                (
                    None
                    if forked
                    else Path(tempfile.mkdtemp(prefix="bench-game-", dir="/var/tmp"))
                )
                if isolated
                else None
            )
            try:
                for role in ("a", "b"):
                    key = (role, seat_of[role])
                    if reuse and key in kept and kept[key].init_error is None:
                        handles[role] = kept[key]
                        continue
                    seed = g_seeds[
                        2 + seat_of[role]
                    ]  # HMAC seed table, never derived from the game seed
                    if tag_hosted:
                        host = _tag_host(
                            tag_hosts, adapter, specs, role, limits, pair_root
                        )
                        handles[role] = TAGBotSeat(
                            host, g_idx, seat_of[role], seed, limits
                        )
                    elif forked:
                        handles[role] = _fork_server(
                            servers, adapter, specs, role, limits, pair_root
                        ).spawn(g_idx, seat_of[role], seed, limits)
                    elif isolated:
                        handles[role] = BotProcess(
                            adapter,
                            specs[role],
                            seat_of[role],
                            seed,
                            limits,
                            role,
                            g_idx,
                            tmp_root,
                            opponent_spec=specs["b" if role == "a" else "a"],
                        )
                    else:
                        handles[role] = BotHandle(
                            adapter,
                            specs[role],
                            seat_of[role],
                            seed,
                            limits,
                            role,
                            g_idx,
                        )
                        if reuse:
                            kept[key] = handles[role]
                if not isolated and not tag_hosted:
                    # reuse_bots keeps one Bot across games; each game's record still gets that game's CPU.
                    for h in handles.values():
                        h.cpu = _CpuStats()
                rec = play_game(adapter, handles, specs, g_idx, g_seeds, limits)
                if adapter.engine == "tag":
                    rec["tag_bot_process"] = (
                        tag_hosted  # which path this game used (league JSON carries it too)
                    )
                rec["init_s"] = [
                    round(handles["a"].init_s, 4),
                    round(handles["b"].init_s, 4),
                ]
                rec["cpu_s"] = [_cpu_summary(handles["a"]), _cpu_summary(handles["b"])]
                # After a failure the failing bot is rebuilt for the next game.
                if reuse and (rec["fa"] or rec["fb"]):
                    for role in ("a", "b"):
                        if rec["f" + role]:
                            kept.pop((role, seat_of[role]), None)
                records.append(rec)
                if emit is not None:
                    emit(rec)
            finally:
                for h in handles.values():
                    if hasattr(h, "close"):
                        h.close()
                if tag_hosted:
                    # The referee empties each host's temp dir: no file a bot wrote reaches the next game.
                    for th in tag_hosts.values():
                        _empty_dir(th.tmp_dir)
                if forked:
                    for sv in servers.values():
                        _empty_dir(sv.tmp_dir)
                elif isolated:
                    shutil.rmtree(tmp_root, ignore_errors=True)
    finally:
        for sv in servers.values():
            sv.close()
        for th in tag_hosts.values():
            th.close()
        if pair_root is not None:
            shutil.rmtree(pair_root, ignore_errors=True)
    return records


def main():
    parser = argparse.ArgumentParser(description="Match worker (referee + both bots)")
    parser.add_argument("--game", required=True)
    parser.add_argument("--a", required=True)
    parser.add_argument("--b", required=True)
    parser.add_argument("--indices", required=True, help="JSON list of game indices")
    parser.add_argument("--limits", required=True, help="JSON dict of limits")
    parser.add_argument(
        "--seeds-stdin",
        action="store_true",
        required=True,
        help="the shard's per-game seeds arrive on stdin (engine.py derives them from the seed key)",
    )
    args = parser.parse_args()

    # Private protocol channel; everything printed by bots (or Java) goes to stderr.
    CHANNEL.fd = os.dup(1)
    os.dup2(2, 1)
    sys.stdout = sys.stderr
    seeds = read_seeds()
    null = os.open(
        os.devnull, os.O_RDONLY
    )  # the bots share this process: the seed pipe is gone before they load
    os.dup2(null, 0)
    os.close(null)
    signal.signal(signal.SIGALRM, _alarm)

    run_shard(
        args.game,
        args.a,
        args.b,
        json.loads(args.indices),
        seeds,
        json.loads(args.limits),
        emit=lambda rec: CHANNEL.write(json.dumps(rec) + "\n"),
    )
    CHANNEL.write(json.dumps({"done": True}) + "\n")
    sys.stderr.flush()
    os._exit(0)  # skip JVM shutdown hooks


if __name__ == "__main__":
    main()
