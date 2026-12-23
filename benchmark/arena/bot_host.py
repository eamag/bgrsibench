"""Drop-in replacement for harness/bot_host.py that runs WASM bots.

    python -m arena.bot_host [bot.wasm] [--engine rust|openspiel|tag] [--fork-server]
                             --game G --spec SPEC --role a|b --limits JSON

Same frames, same modes and same failure types as harness/bot_host.py. A spec that is not a WASM bot
(Python bot, baseline) is handed to harness/bot_host.py unchanged, so one host command can serve both sides of
a Rust-referee match. The framing and the fork server are harness/bot_host.py's own code.
"""

from __future__ import annotations

import argparse
import functools
import json
import os
import sys
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if __package__ in (
    None,
    "",
):  # run as a script: import from benchmark/, not from benchmark/arena/
    sys.path = [p for p in sys.path if Path(p or ".").resolve() != ROOT / "arena"]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from arena import wasm_path
from harness import bot_host as hb
from harness import match_worker as mw

_FAILURES = {
    "crash": mw.BotCrash,
    "timeout": mw.BotTimeout,
    "illegal_action": mw.BotIllegalAction,
}


def _move_seconds(move_time_s: float, limits: dict) -> float:
    if str(limits.get("move_clock", "wall")) == "cpu":
        return mw.MOVE_CLOCK_WALL_CAP * move_time_s
    return move_time_s


class WasmHandle:
    """One game's bot, or the failure that stopped it from starting."""

    def __init__(self, path: Path | None, seed: int, limits: dict, engine_name: str):
        self.init_error: mw.MatchFailure | None = None
        self.bot = None
        self.limits = limits
        init_time_s = float(limits.get("init_time_s", 5.0))
        start = time.perf_counter()
        try:
            if engine_name == "tag":
                raise mw.BotCrash(
                    "TAG games are not supported by WASM bots (their seat views are Java objects)"
                )
            from arena import host

            if path is None or not path.is_file():
                raise mw.BotCrash(
                    f"WASM module not found: {path} (run arena/build_submission.sh)"
                )
            self.bot = host.Bot(
                host.validate(host.read_module(path)), seed, init_time_s
            )
            self.init_s = time.perf_counter() - start
            if self.init_s > init_time_s:
                raise mw.BotTimeout(
                    f"Bot __init__ exceeded {init_time_s}s (took {self.init_s:.2f}s)"
                )
        except mw.MatchFailure as e:
            self.bot, self.init_error = None, e
        except Exception as e:  # noqa: BLE001  (rejected module, trap or fuel in start code, host error)
            kind = getattr(e, "kind", "crash")
            self.bot = None
            self.init_error = _FAILURES.get(kind, mw.BotCrash)(
                f"Bot init failed: {type(e).__name__}: {e}",
                traceback.format_exc()[-2000:],
            )
        self.init_s = time.perf_counter() - start

    def decide(self, encode, legal: list[int], move_time_s: float) -> int:
        if self.bot is None:
            raise mw.BotCrash("Bot instance is None")
        try:
            index = self.bot.decide(
                encode(), len(legal), _move_seconds(move_time_s, self.limits)
            )
        except Exception as e:  # noqa: BLE001
            kind = getattr(e, "kind", None)
            if kind is None:
                raise mw.BotCrash(
                    f"{type(e).__name__}: {e}", traceback.format_exc()[-2000:]
                ) from None
            raise _FAILURES[kind](e.message) from None
        return legal[index]


def _frames_loop(pipe, adapter, args, limits: dict) -> None:
    """OpenSpiel (and TAG, which only reports "unsupported"): init and act frames from match_worker."""
    handle: WasmHandle | None = None
    while True:
        frame = pipe.recv()
        if frame is None:
            break
        msg = json.loads(frame)
        kind = msg.get("t")
        if kind == "init":
            handle = WasmHandle(args.module, int(msg["seed"]), limits, args.engine)
            pipe.send(hb._fail(handle.init_error) if handle.init_error else {"t": "ok"})
        elif kind == "act":
            try:
                from arena import host

                obs = msg["obs"]
                if handle is None:
                    raise mw.BotCrash("Bot instance is None")
                action = handle.decide(
                    functools.partial(host.encode_openspiel, obs),
                    [int(a) for a in obs["legal_actions"]],
                    float(obs["move_time_s"]),
                )
            except mw.MatchFailure as e:
                pipe.send(hb._fail(e))
                continue
            except Exception as e:  # noqa: BLE001
                pipe.send(
                    hb._fail(
                        mw.BotCrash(
                            f"{type(e).__name__}: {e}", traceback.format_exc()[-2000:]
                        )
                    )
                )
                continue
            # The referee's sampler state is untouched: a WASM bot returns an action, never probabilities.
            pipe.send({"t": "act", "a": action, "sample": msg.get("sample")})
        else:
            pipe.send({"t": "fatal", "msg": f"unknown request {kind!r}"})
    sys.stderr.flush()
    os._exit(0)


def _rust_loop(pipe, args, limits: dict) -> None:
    """The Rust referee's protocol. Seat views pass through as JSON, so there is no engine here to disagree with
    the referee's and the build check is trivially "ok"."""
    if pipe.recv() is None:
        os._exit(0)
    pipe.send({"t": "ready", "check": "ok", "pid": os.getpid()})
    handle: WasmHandle | None = None
    kept: dict[int, WasmHandle] = {}  # reuse_bots
    while True:
        frame = pipe.recv()
        if frame is None:
            break
        head, _, body = frame.partition(b"\n")
        msg = json.loads(head)
        kind = msg.get("t")
        if kind == "act":
            legal = [int(a) for a in msg["legal"]]
            move_time_s = float(msg["mt"])
            start = time.perf_counter()
            try:
                from arena import host

                if handle is None:
                    raise mw.BotCrash("Bot instance is None")
                action = handle.decide(
                    functools.partial(
                        host.encode_rust,
                        args.game,
                        int(msg["p"]),
                        body.decode(),
                        legal,
                        msg["names"],
                    ),
                    legal,
                    move_time_s,
                )
                dt = time.perf_counter() - start
                if dt > move_time_s:
                    raise mw.BotTimeout(
                        f"Decision time {dt:.4f}s exceeded limit {move_time_s}s"
                    )
            except mw.MatchFailure as e:
                pipe.send(hb._fail(e))
                continue
            except Exception as e:  # noqa: BLE001
                pipe.send(
                    hb._fail(
                        mw.BotCrash(
                            f"{type(e).__name__}: {e}", traceback.format_exc()[-2000:]
                        )
                    )
                )
                continue
            pipe.send({"t": "act", "a": action, "dt": dt})
        elif kind == "init":
            seat = int(msg["seat"])
            if msg.get("drop") is not None:
                kept.pop(int(msg["drop"]), None)
            if msg.get("reuse") and seat in kept and kept[seat].init_error is None:
                handle = kept[seat]
            else:
                handle = WasmHandle(args.module, int(msg["seed"]), limits, "rust")
                if msg.get("reuse"):
                    kept[seat] = handle
            init_s = round(handle.init_s, 4)
            if handle.init_error is not None:
                pipe.send(hb._fail(handle.init_error, init_s=init_s))
            else:
                pipe.send({"t": "ok", "init_s": init_s})
        else:
            pipe.send({"t": "fatal", "msg": f"unknown request {kind!r}"})
    sys.stderr.flush()
    os._exit(0)


def main(argv: list[str] | None = None) -> None:
    argv = sys.argv[1:] if argv is None else argv
    parser = argparse.ArgumentParser(description="Isolated WASM bot host (one side)")
    parser.add_argument(
        "module", nargs="?", type=Path, help="the .wasm; default: resolved from --spec"
    )
    parser.add_argument(
        "--engine", choices=("rust", "openspiel", "tag"), default="rust"
    )
    parser.add_argument("--fork-server", action="store_true")
    parser.add_argument("--game", required=True)
    parser.add_argument("--spec", required=True)
    parser.add_argument("--role", required=True, choices=("a", "b"))
    parser.add_argument("--limits", required=True, help="JSON dict of limits")
    args = parser.parse_args(argv)

    args.module = args.module.resolve() if args.module else wasm_path(args.spec)
    if args.module is None:
        sys.argv = [str(ROOT / "harness" / "bot_host.py"), *argv]
        hb.main()
        return

    # As harness/bot_host.py: private protocol descriptors; stdin is /dev/null, prints go to stderr.
    if args.engine != "tag":
        # A host without wasmtime must die here: that is the operator's failure, never a bot's forfeit.
        import arena.host  # noqa: F401
    pipe = hb._Pipe(os.dup(0), os.dup(1))
    null = os.open(os.devnull, os.O_RDONLY)
    os.dup2(null, 0)
    os.close(null)
    os.dup2(2, 1)
    sys.stdout = sys.stderr
    limits = json.loads(args.limits)

    if args.engine == "rust":
        _rust_loop(pipe, args, limits)
    elif args.fork_server:
        # The server only relays; each forked child runs _frames_loop and creates its own engine and threads.
        hb._openspiel_loop = _frames_loop
        hb._fork_server_loop(pipe, None, args, limits)
    else:
        _frames_loop(pipe, None, args, limits)


if __name__ == "__main__":
    main()
