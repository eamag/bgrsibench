"""bot_host.py: one side of a match in its own process.

The Rust referee (rust_games/referee, run by engine.py for engine "rust") holds the true game and starts one host
per side, as its child (so the host inherits the referee's sandbox). The host loads its side exactly as
match_worker.py does (a submission directory with bot.py, or `baseline:<name>` through the adapter, held-out
anchors included), builds every observation exactly as match_worker builds it (the seat view arrives as
engine_state_json and is rebuilt with the game's benchpy class, `from_json`), times `act()` itself with
match_worker's own code and replies with the action and that time. The bot never shares a process with the true
game or with the other bot, so it may ship native code (a compiled module next to bot.py is importable).

OpenSpiel mode (--engine openspiel): the same host is driven by match_worker.py instead of the Rust referee, one
fresh host per bot per game. `--fork-server` runs one host per bot per pairing that imports harness code, pyspiel
and numpy only (never the bot's module) and forks one child per game; the child imports the bot's module, plays
that game and exits. The referee measures every time itself and never trusts a number the bot process reports.

TAG mode (--engine tag): one host per bot per TAG pairing, persistent for the whole pairing. The host keeps
its own JVM (started through tag_games.core with the Kryo jars on the classpath) warm across games; an init
frame per game rebuilds the Bot exactly as match_worker's in-process path does (fresh Bot object, game id, seat,
seed). Each act frame carries the seat view as a base64 Kryo blob plus TAG's global Component.ID
counter and the internal state of the view's Random fields: the host deserializes it into an
equivalent state on its own JVM, re-syncs the counter, restores the Randoms (Kryo copies a
java.util.Random without its future draws), derives the forward model
with state.getGameType().createForwardModel(state.getGameParameters(), nPlayers) and hands the bot a TAGState it
uses exactly as in-process (gameapi.copy/step/legal_actions). The true state never leaves the referee: nothing
in this process holds it.

Protocol: frames of a 4-byte big-endian length and a payload on this process's original stdin/stdout (see
rust_games/referee/src/main.rs). The bot gets /dev/null as stdin and stderr as stdout. End of input: exit.
    referee -> host   probe (once, before any bot code: the build check)   host -> referee   ready
    referee -> host   init {g, seat, seed, gseed, reuse, drop, tmpdir}      host -> referee   ok | fail | fatal
                       (seed: this bot's HMAC-derived constructor seed; gseed: the sampler seed, a separate subkey)
    referee -> host   act {g, p, mt, rs, legal, names} + "\n" + view JSON    host -> referee   act {a, dt} | fail
`tmpdir`: this host's private directory for game g (the referee creates and deletes it); it becomes TMPDIR for the
bot - the only writable temp dir allowed by the sandbox - before the Bot is built.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import random
import signal
import struct
import sys
import tempfile
import time
import traceback
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

# Bot loading, timing, failure types: one copy.
from harness import match_worker as mw  # noqa: E402
from harness.games import get_adapter  # noqa: E402

MAX_FRAME = 64 << 20


class _Pipe:
    """Length-prefixed frames on two private file descriptors."""

    def __init__(self, fd_in: int, fd_out: int):
        self.fd_in, self.fd_out = fd_in, fd_out

    def _read(self, n: int) -> bytes | None:
        chunks, got = [], 0
        while got < n:
            b = os.read(self.fd_in, n - got)
            if not b:
                return None
            chunks.append(b)
            got += len(b)
        return b"".join(chunks)

    def recv(self) -> bytes | None:
        head = self._read(4)
        if head is None:
            return None
        (n,) = struct.unpack(">I", head)
        if n > MAX_FRAME:
            raise RuntimeError(f"oversized request ({n} bytes)")
        return self._read(n)

    def send(self, obj: dict) -> None:
        self.send_raw(json.dumps(obj, separators=(",", ":")).encode())

    def send_raw(self, payload: bytes) -> None:
        """One verbatim frame: the fork server relays a child's reply without re-encoding it."""
        buf = struct.pack(">I", len(payload)) + payload
        while buf:
            n = os.write(self.fd_out, buf)
            buf = buf[n:]


def _read_exact(fd: int, n: int) -> bytes | None:
    chunks, got = [], 0
    while got < n:
        b = os.read(fd, n - got)
        if not b:
            return None
        chunks.append(b)
        got += len(b)
    return b"".join(chunks)


class _OversizedFrame(RuntimeError):
    pass


def _write_frame(fd: int, payload: bytes) -> None:
    buf = struct.pack(">I", len(payload)) + payload
    while buf:
        n = os.write(fd, buf)
        buf = buf[n:]


def _read_frame(fd: int) -> bytes | None:
    """One frame from a child's pipe; None on EOF; _OversizedFrame on a forged length prefix."""
    head = _read_exact(fd, 4)
    if head is None:
        return None
    (n,) = struct.unpack(">I", head)
    if n > MAX_FRAME:
        raise _OversizedFrame(f"bot sent an oversized frame ({n} bytes)")
    return _read_exact(fd, n)


def _build_check(adapter, msg: dict, states: list[bytes]) -> str:
    """Benchpy probe replay (unchanged); the Dune observation_probe marker gets a cheap adapter sanity check."""
    if msg.get("t") == "observation_probe":
        # DuneTable::probe sends a marker frame and no states: the Node bridge is the only authoritative
        # engine and cannot be replayed here. Check only that this host can build the Dune state class.
        if msg.get("game") != "dune_imperium" or adapter.engine != "dune":
            return f"unexpected observation_probe for game={msg.get('game')!r} engine={adapter.engine!r}"
        try:
            st = adapter.cls.from_json(
                '{"round": 1, "currentPlayer": 0, "players": []}', 0
            )
            assert st.legal_actions() == [] and not st.is_terminal()
        except Exception as e:  # noqa: BLE001
            return f"{type(e).__name__}: {e}"
        return "ok"
    cls = getattr(adapter, "cls", None)
    if cls is None or not hasattr(cls, "from_json"):
        return "the installed benchpy has no from_json; rebuild it with rust_games/build.sh"
    if msg.get("config", "") != adapter.config:
        return f"config {msg.get('config')!r} differs from the adapter's {adapter.config!r}"
    try:
        texts = [s.decode() for s in states]
        st = cls(int(msg["seed"]), msg.get("config", ""))
        if st.engine_state_json() != texts[0]:
            return "the initial state differs"
        for i, a in enumerate(msg["actions"]):
            st.apply(int(a))
            if st.engine_state_json() != texts[i + 1]:
                return f"the state after probe action {i} ({a}) differs"
        for i, t in enumerate(texts):
            if cls.from_json(t, 0).engine_state_json() != t:
                return f"from_json does not round-trip probe state {i}"
    except Exception as e:  # noqa: BLE001
        return f"{type(e).__name__}: {e}"
    return "ok"


def _decide(
    h: mw.BotHandle,
    obs: dict,
    legal: list[int],
    sample_rng: random.Random,
    game_idx: int,
):
    """match_worker.BotHandle.decide, line for line, also returning the measured act() time."""
    bot = h.bot
    if bot is None:
        raise mw.BotCrash("Bot instance is None")
    move_time_s = float(obs["move_time_s"])
    use_probs = hasattr(bot, "action_probs") and (
        h.adapter.legacy_action_probs or not hasattr(bot, "act")
    )
    fn = bot.action_probs if use_probs else bot.act
    try:
        if h.trusted:
            value = fn(obs)
            dt = 0.0
        else:
            with h.scope:
                value, dt = mw._call(fn, move_time_s, game_idx, h.role, obs)
    except mw.MatchFailure:
        raise
    except mw._HardLimit:
        raise mw.BotTimeout(
            f"Decision killed after {mw.hard_limit_s(move_time_s):.1f}s"
        )
    except BaseException as e:  # noqa: BLE001
        raise mw.BotCrash(f"{type(e).__name__}: {e}", traceback.format_exc()[-2000:])
    if dt > move_time_s:
        raise mw.BotTimeout(f"Decision time {dt:.4f}s exceeded limit {move_time_s}s")
    if use_probs:
        return mw._sample(value, legal, sample_rng), dt
    return mw._as_action(value, legal), dt


def _fail(e: mw.MatchFailure, **extra) -> dict:
    return {
        "t": "fail",
        "ft": e.failure_type,
        "msg": e.message,
        "tb": str(e.details)[-2000:],
        **extra,
    }


# -----------------------------------------------------------------------------------------------------------------
# OpenSpiel mode: the same host, driven by match_worker.py instead of the Rust referee.
# -----------------------------------------------------------------------------------------------------------------


def _decide_os(
    h: mw.BotHandle,
    obs: dict,
    legal: list[int],
    sample_rng: random.Random,
    game_idx: int,
):
    """Load/decide exactly as match_worker.BotHandle.decide does, but report no time: the referee times the pipe
    round trip on its own clock. The local `mw._call` is only a runaway-call guard and emits no protocol lines."""
    bot = h.bot
    if bot is None:
        raise mw.BotCrash("Bot instance is None")
    use_probs = hasattr(bot, "action_probs") and (
        h.adapter.legacy_action_probs or not hasattr(bot, "act")
    )
    fn = bot.action_probs if use_probs else bot.act
    try:
        if h.trusted:
            value = fn(obs)
        else:
            with h.scope:
                value, _ = mw._call(
                    fn, float(obs["move_time_s"]), game_idx, h.role, obs
                )
    except mw.MatchFailure:
        raise
    except mw._HardLimit:
        raise mw.BotTimeout(
            f"Decision killed after {mw.hard_limit_s(float(obs['move_time_s'])):.1f}s"
        )
    except BaseException as e:  # noqa: BLE001
        raise mw.BotCrash(f"{type(e).__name__}: {e}", traceback.format_exc()[-2000:])
    if use_probs:
        return mw._sample(value, legal, sample_rng)
    return mw._as_action(value, legal)


def _unpack_os_obs(data: dict, adapter, OSState) -> dict:
    """Rebuild match_worker's observation from its JSON envelope. A pyspiel state is deterministic given its full
    action history, so replaying the view's history in the bot's own process reproduces the seat view exactly;
    the view's RNG state keeps `step`/`redraw` identical too."""
    obs: dict = {}
    for key, value in data.items():
        if key == "state" and isinstance(value, dict) and "history" in value:
            st = adapter.game.new_initial_state()
            for a in value["history"]:
                st.apply_action(int(a))
            rs = value.get("rng_state")
            rng = random.Random()
            if rs is not None:
                rng.setstate((rs[0], tuple(rs[1]), rs[2]))
            obs[key] = OSState(st, rng, value.get("uniform_size", 0))
        elif key == "action_names" and isinstance(value, dict):
            obs[key] = {int(a): name for a, name in value.items()}
        else:
            obs[key] = value
    return obs


def _openspiel_loop(pipe: _Pipe, adapter, args, limits: dict) -> None:
    """One bot, one game, one process: init and act frames only; no true game or chance RNG exists here."""
    from gameapi.openspiel import OSState

    try:
        import resource

        cap = int(limits.get("memory_mb", 1024)) * 1024 * 1024
        resource.setrlimit(
            resource.RLIMIT_AS, (cap, cap)
        )  # best effort: macOS refuses a downward change
    except Exception:
        pass
    handle: mw.BotHandle | None = None
    sample_rng = random.Random(0)
    while True:
        frame = pipe.recv()
        if frame is None:
            break
        msg = json.loads(frame)
        kind = msg.get("t")
        if kind == "init":
            handle = None
            sample_rng = random.Random(0)
            try:
                handle = mw.BotHandle(
                    adapter,
                    args.spec,
                    int(msg["seat"]),
                    int(msg["seed"]),
                    limits,
                    args.role,
                    int(msg["g"]),
                )
            except BaseException as e:  # noqa: BLE001  (a baseline that cannot be built: referee error)
                handle = None
                pipe.send(
                    {
                        "t": "fatal",
                        "msg": f"{type(e).__name__}: {e}",
                        "tb": traceback.format_exc()[-2000:],
                    }
                )
                continue
            if handle.init_error is not None:
                pipe.send(_fail(handle.init_error))
            else:
                pipe.send({"t": "ok"})
        elif kind == "act":
            try:
                obs = _unpack_os_obs(msg["obs"], adapter, OSState)
                rs = msg.get("sample")
                if rs is not None:
                    sample_rng.setstate((rs[0], tuple(rs[1]), rs[2]))
                if handle is None:
                    raise mw.BotCrash("Bot instance is None")
                action = _decide_os(
                    handle, obs, list(obs["legal_actions"]), sample_rng, int(msg["g"])
                )
            except mw.MatchFailure as e:
                pipe.send(_fail(e))
                continue
            except BaseException as e:  # noqa: BLE001
                pipe.send(
                    _fail(
                        mw.BotCrash(
                            f"{type(e).__name__}: {e}", traceback.format_exc()[-2000:]
                        )
                    )
                )
                continue
            # The sampler state goes back so the referee's own RNG stays in lockstep with the legacy path;
            # no timing value is reported.
            pipe.send({"t": "act", "a": action, "sample": mw._rng_payload(sample_rng)})
        else:
            pipe.send({"t": "fatal", "msg": f"unknown request {kind!r}"})
    sys.stderr.flush()
    os._exit(0)


# -----------------------------------------------------------------------------------------------------------------
# TAG mode: one host per bot per pairing, one JVM, one init frame per game.
# -----------------------------------------------------------------------------------------------------------------


def _unpack_tag_obs(data: dict) -> dict:
    """Rebuild match_worker's observation from its JSON envelope. The seat view is
    the referee's Kryo blob of `state.copy(playerId)` plus TAG's global Component.ID counter and
    the internal state of the view's Random fields: the counter is re-synced after deserialization
    (a fresh state draws component IDs from the JVM-global counter, and games that create
    components at runtime must draw the referee's values), and the Randoms are restored because
    Kryo copies a java.util.Random without its future draw sequence (a rebuilt state would roll
    different dice than the seat view it came from). The forward model is derived from the state
    alone, so the bot's TAGState behaves exactly like the in-process seat view."""
    from tag_games import kryo
    from tag_games.core import TAGState

    obs: dict = {}
    for key, value in data.items():
        if key == "state" and isinstance(value, dict) and "blob" in value:
            raw, _ = kryo.deserialize(base64.b64decode(value["blob"]))
            kryo.set_component_counter(int(value["counter"]))
            if value.get("randoms"):
                kryo.restore_randoms(raw, value["randoms"])
            fm = raw.getGameType().createForwardModel(
                raw.getGameParameters(), int(raw.getNPlayers())
            )
            obs[key] = TAGState(raw, fm)
        elif key == "action_names" and isinstance(value, dict):
            obs[key] = {int(a): name for a, name in value.items()}
        else:
            obs[key] = value
    return obs


def _warm_tag_child(game_id: str, seed: int, seat: int) -> None:
    """Warm the child JVM on the first init of a pairing: build a scratch instance
    of the same game (seed 0 semantics, no information), serialize + deserialize a seat view of it
    and compute its legal actions. The in-process path gets the same class loading and JIT warm-up
    for free - the referee creates the game and the seat view outside any move budget - and without
    this the child's FIRST act pays the cold cost inside its move budget, which times out on the
    tightest limits (tag_pentegrammai: 0.07 s). The scratch game carries nothing of the true game;
    the Component.ID counter is re-synced from the referee with every act frame anyway."""
    from tag_games import kryo, load_game

    game = load_game(game_id, seed=int(seed) & 0x7FFF_FFFF)
    view = game.get_player_view(int(seat))
    kryo.deserialize(kryo.serialize_view(view.raw))
    view._get_actions()


def _tag_loop(pipe: _Pipe, adapter, args, limits: dict) -> None:
    """One bot, one pairing, one JVM: init and act frames only; no true game or chance RNG exists
    in this process. The Bot is rebuilt per init frame exactly as the in-process referee rebuilds
    it per game (fresh module execution through mw.BotHandle), so no Bot instance or module static
    of one game plays the next; only the JVM (and its warm JIT) carries across games."""
    try:
        import resource

        cap = int(limits.get("memory_mb", 1024)) * 1024 * 1024
        resource.setrlimit(
            resource.RLIMIT_AS, (cap, cap)
        )  # best effort: macOS refuses a downward change
    except Exception:
        pass
    handle: mw.BotHandle | None = None
    warmed = False
    sample_rng = random.Random(0)
    while True:
        frame = pipe.recv()
        if frame is None:
            break
        msg = json.loads(frame)
        kind = msg.get("t")
        if kind == "init":
            handle = None
            sample_rng = random.Random(0)
            try:
                handle = mw.BotHandle(
                    adapter,
                    args.spec,
                    int(msg["seat"]),
                    int(msg["seed"]),
                    limits,
                    args.role,
                    int(msg["g"]),
                )
                if not warmed:
                    _warm_tag_child(adapter.game_id, int(msg["seed"]), int(msg["seat"]))
                    warmed = True
            except BaseException as e:  # noqa: BLE001  (a baseline that cannot be built: referee error)
                handle = None
                pipe.send(
                    {
                        "t": "fatal",
                        "msg": f"{type(e).__name__}: {e}",
                        "tb": traceback.format_exc()[-2000:],
                    }
                )
                continue
            if handle.init_error is not None:
                pipe.send(_fail(handle.init_error))
            else:
                pipe.send({"t": "ok"})
        elif kind == "act":
            try:
                obs = _unpack_tag_obs(msg["obs"])
                rs = msg.get("sample")
                if rs is not None:
                    sample_rng.setstate((rs[0], tuple(rs[1]), rs[2]))
                if handle is None:
                    raise mw.BotCrash("Bot instance is None")
                action = _decide_os(
                    handle, obs, list(obs["legal_actions"]), sample_rng, int(msg["g"])
                )
            except mw.MatchFailure as e:
                pipe.send(_fail(e))
                continue
            except BaseException as e:  # noqa: BLE001
                pipe.send(
                    _fail(
                        mw.BotCrash(
                            f"{type(e).__name__}: {e}", traceback.format_exc()[-2000:]
                        )
                    )
                )
                continue
            pipe.send({"t": "act", "a": action, "sample": mw._rng_payload(sample_rng)})
        else:
            pipe.send({"t": "fatal", "msg": f"unknown request {kind!r}"})
    sys.stderr.flush()
    os._exit(0)


# -----------------------------------------------------------------------------------------------------------------
# Fork server: one process per bot per pairing, one forked child per game.
# -----------------------------------------------------------------------------------------------------------------


def _fork_game_child(pipe: _Pipe, adapter, args, limits) -> tuple[int, int, int]:
    """Fork one child for one game. The child takes the game pipes as fds 0/1 and then runs exactly the hygiene
    of a fresh bot_host (private dups, /dev/null stdin, stderr stdout), so its fd layout matches the
    fresh-process path; every inherited fd of this server - above all the referee's control channel - is closed
    before any bot code is imported."""
    to_r, to_w = os.pipe()  # server -> child (requests)
    fr_r, fr_w = os.pipe()  # child -> server (replies)
    pid = os.fork()
    if pid == 0:
        try:
            os.dup2(
                to_r, 0
            )  # the game channel replaces the referee control channel at fd 0
            os.dup2(fr_w, 1)  # ... and at fd 1
            os.closerange(
                3, 1024
            )  # the server's own dups of the control channel and both spare pipe ends
            channel = _Pipe(os.dup(0), os.dup(1))
            null = os.open(
                os.devnull, os.O_RDONLY
            )  # the bot reads /dev/null, prints to stderr (fd 1 below)
            os.dup2(null, 0)
            os.close(null)
            os.dup2(2, 1)
            sys.stdout = sys.stderr
            _openspiel_loop(
                channel, adapter, args, limits
            )  # never returns (os._exit at channel EOF)
        except BaseException as e:  # noqa: BLE001  (EPIPE after the server reaped this child is normal)
            traceback.print_exc()
            print(
                f"fork child ended by exception: {type(e).__name__}: {e}",
                file=sys.stderr,
            )
        finally:
            os._exit(1)
    os.close(to_r)
    os.close(fr_w)
    return pid, to_w, fr_r


def _reap_child(child: tuple[int, int, int] | None) -> None:
    """Close the child's pipes and reap it. This process's sandbox denies signals, so a hung child is the
    referee's to kill; EOF ends a healthy child on its own, and WNOHANG keeps a hung one from blocking the
    pairing (its zombie is reaped when this server exits)."""
    if child is None:
        return
    pid, to_w, fr_r = child
    for fd in (to_w, fr_r):
        try:
            os.close(fd)
        except OSError:
            pass
    deadline = time.monotonic() + 2.0
    while True:
        try:
            done, _ = os.waitpid(pid, os.WNOHANG)
            if done == pid:
                return
        except OSError:  # not our child any more (reaped elsewhere)
            return
        if time.monotonic() > deadline:
            return
        time.sleep(0.01)


def _fork_server_loop(pipe: _Pipe, adapter, args, limits: dict) -> None:
    """One bot, one pairing. This process imports harness code, pyspiel and numpy only - never the bot's
    module - so nothing of a bot can live here; every game is a forked child that imports the bot's module,
    plays that game and exits. Requests and replies are relayed verbatim (the referee still measures every
    time itself; the children never report one), and this server cannot write a bot frame of its own.

    Protocol on the referee's control channel:
        spawn {g, tmp}      -> forked {pid}          (the child's TMPDIR is tmp, emptied by the referee)
        init / act frames   -> relayed to the child verbatim; its reply comes back verbatim
        end                 -> ended                 (pipes closed, child reaped)
    """
    child: tuple[int, int, int] | None = None  # (pid, write-to-child, read-from-child)
    while True:
        frame = pipe.recv()
        if frame is None:
            # The referee is gone: the child sees EOF on its pipe and exits on its own.
            os._exit(0)
        msg = json.loads(frame)
        kind = msg.get("t")
        if kind == "spawn":
            if (
                child is not None
            ):  # defensive: the referee sends "end" before the next spawn
                _reap_child(child)
            tmp = msg.get("tmp")
            if tmp:
                os.environ["TMPDIR"] = str(
                    tmp
                )  # the child inherits the per-game temp dir
            child = _fork_game_child(pipe, adapter, args, limits)
            pipe.send({"t": "forked", "pid": child[0]})
        elif kind == "end":
            _reap_child(child)
            child = None
            pipe.send({"t": "ended"})
        elif kind in ("init", "act"):
            if child is None:
                pipe.send(
                    {
                        "t": "fail",
                        "ft": "crash",
                        "msg": "no forked child for this pairing",
                    }
                )
                continue
            try:
                _write_frame(child[1], frame)
                reply = _read_frame(child[2])
            except (_OversizedFrame, OSError) as e:
                reply = None
                if isinstance(e, _OversizedFrame):
                    _reap_child(child)
                    child = None
                    pipe.send({"t": "fail", "ft": "crash", "msg": str(e)})
                    continue
            if reply is None:
                # The child died (or closed its channel): a fail frame keeps the referee's lockstep.
                _reap_child(child)
                child = None
                pipe.send(
                    {"t": "fail", "ft": "crash", "msg": "bot child closed its channel"}
                )
            else:
                pipe.send_raw(reply)
        else:
            pipe.send({"t": "fatal", "msg": f"unknown request {kind!r}"})


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Isolated bot host (one side, driven by the Rust referee or match_worker)"
    )
    parser.add_argument(
        "--engine",
        choices=("rust", "openspiel", "tag"),
        default="rust",
        help="'openspiel' is driven by match_worker.py; 'tag' is a persistent "
        "per-pairing host with its own JVM (seat views arrive as Kryo blobs)",
    )
    parser.add_argument(
        "--fork-server",
        action="store_true",
        help="serve one bot for a whole pairing; fork one child per game (openspiel only)",
    )
    parser.add_argument("--game", required=True)
    parser.add_argument("--spec", required=True)
    parser.add_argument("--role", required=True, choices=("a", "b"))
    parser.add_argument("--limits", required=True, help="JSON dict of limits")
    args = parser.parse_args()

    # Private protocol channel (non-inheritable duplicates); the bot reads /dev/null and prints to stderr.
    pipe = _Pipe(os.dup(0), os.dup(1))
    null = os.open(os.devnull, os.O_RDONLY)
    os.dup2(null, 0)
    os.close(null)
    os.dup2(2, 1)
    sys.stdout = sys.stderr
    signal.signal(signal.SIGALRM, mw._alarm)

    limits = json.loads(args.limits)
    adapter = get_adapter(args.game)
    if args.engine in ("openspiel", "tag"):
        # The fork server shares the adapter (and so pyspiel and numpy, already imported) with its children;
        # the bot's module is imported only inside each child. The TAG host keeps its own JVM (Kryo on the
        # classpath) and rebuilds the Bot per init frame.
        if args.fork_server:
            _fork_server_loop(pipe, adapter, args, limits)
        else:
            (_tag_loop if args.engine == "tag" else _openspiel_loop)(
                pipe, adapter, args, limits
            )
        return
    if adapter.engine not in ("rust", "dune"):
        raise SystemExit(
            f"bot_host: {args.game} is a {adapter.engine!r} game; only Rust-engine games run here"
        )
    cls, game_id, spec, role = adapter.cls, adapter.game_id, args.spec, args.role

    # Build check, before any bot code is loaded.
    frame = pipe.recv()
    if frame is None:
        os._exit(0)
    head, *states = frame.split(b"\n")
    pipe.send(
        {
            "t": "ready",
            "check": _build_check(adapter, json.loads(head), states),
            "pid": os.getpid(),
        }
    )

    handle: mw.BotHandle | None = None
    kept: dict[int, mw.BotHandle] = {}  # reuse_bots: one Bot per seat
    sample_rng = random.Random(0)
    while True:
        frame = pipe.recv()
        if frame is None:
            break
        head, _, body = frame.partition(b"\n")
        msg = json.loads(head)
        kind = msg.get("t")
        if kind == "act":
            g, legal = msg["g"], msg["legal"]
            try:
                state = cls.from_json(body.decode(), int(msg["rs"]))
                if adapter.engine == "dune":
                    # DuneTable.view sends only the bridge's `observation` object; the legal ids, their
                    # names and the acting agent seat arrive in the frame header.
                    state.set_decision_context(
                        legal=legal,
                        names=dict(zip(legal, msg["names"])),
                        seat=int(msg["p"]),
                    )
            except Exception as e:  # noqa: BLE001
                pipe.send(
                    {
                        "t": "fail",
                        "ft": "crash",
                        "msg": f"observation not rebuilt: {type(e).__name__}: {e}",
                        "tb": "",
                    }
                )
                continue
            obs = {
                "player_id": msg["p"],
                "game_name": game_id,
                "legal_actions": list(legal),
                "action_names": dict(zip(legal, msg["names"])),
                "move_time_s": float(msg["mt"]),
                "state": state,
            }
            if msg.get("x"):
                obs.update(msg["x"])
            try:
                if handle is None:
                    raise mw.BotCrash("Bot instance is None")
                action, dt = _decide(handle, obs, legal, sample_rng, g)
            except mw.MatchFailure as e:
                pipe.send(_fail(e))
                continue
            pipe.send({"t": "act", "a": action, "dt": dt})
        elif kind == "init":
            g, seat = int(msg["g"]), int(msg["seat"])
            td = msg.get("tmpdir")
            if td:
                # The bot's only writable temp dir, a fresh directory the referee deletes after the
                # game. os.environ covers the bot's own subprocesses; tempfile.tempdir overrides the cached
                # root when a host process spans games (reuse_bots).
                os.environ["TMPDIR"] = td
                tempfile.tempdir = td
            sample_rng = random.Random(int(msg["gseed"]))  # its own HMAC subkey
            reuse = bool(msg.get("reuse"))
            if msg.get("drop") is not None:
                kept.pop(int(msg["drop"]), None)
            if reuse and seat in kept and kept[seat].init_error is None:
                handle = kept[seat]
            else:
                try:
                    handle = mw.BotHandle(
                        adapter, spec, seat, int(msg["seed"]), limits, role, g
                    )
                except BaseException as e:  # noqa: BLE001  (a baseline that cannot be built: referee error)
                    handle = None
                    pipe.send(
                        {
                            "t": "fatal",
                            "msg": f"{type(e).__name__}: {e}",
                            "tb": traceback.format_exc()[-2000:],
                        }
                    )
                    continue
                if reuse:
                    kept[seat] = handle
            init_s = round(handle.init_s, 4)
            if handle.init_error is not None:
                pipe.send(_fail(handle.init_error, init_s=init_s))
            else:
                pipe.send({"t": "ok", "init_s": init_s})
        else:
            pipe.send({"t": "fatal", "msg": f"unknown request {kind!r}"})
    sys.stderr.flush()
    os._exit(0)


if __name__ == "__main__":
    main()
