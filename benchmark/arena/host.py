"""Run one untrusted WASM bot under hard limits.

Everything that comes from the guest (module bytes, pointers, lengths, the returned index) is checked here.
There is no WASI; the only import is `arena.fuel_left`. The ABI is documented in submissions/wasm_sdk.
"""

from __future__ import annotations

import hashlib
import json
import os
import struct
import threading
import time
import weakref
from pathlib import Path

import wasmtime as wt

ABI_VERSION = 1

MAX_MODULE_BYTES = 24 << 20  # whole .wasm, embedded weights included
MAX_CODE_BYTES = 4 << 20  # code section: bounds Cranelift compile time
MAX_FUNCTION_BYTES = 256 << 10  # one function body: compile time is superlinear in it
MAX_FUNCTIONS = 20_000
MAX_MEMORY_BYTES = 256 << 20  # linear memory; the build links with this maximum
MAX_TABLE_ELEMENTS = 20_000
MAX_STACK_BYTES = 1 << 20
MAX_OBS_BYTES = 4 << 20
MAX_PANIC_BYTES = 4096
# Fuel is about one unit per instruction and is the deterministic budget of a call: FUEL_PER_SECOND x the time
# limit. Measured 23 Dec 2026 (Apple Silicon): 1 to 12 Gfuel/s, slowest for cache-missing loads and float
# divide/sqrt. At 1 G a bot that stays within fuel meets the clock there; the epoch deadline is the backstop.
FUEL_PER_SECOND = 1_000_000_000

_I32, _I64 = "i32", "i64"
IMPORTS = {("arena", "fuel_left"): ([], [_I64])}
REQUIRED_EXPORTS = {
    "arena_abi_version": ([], [_I32]),
    "arena_input": ([_I32], [_I32]),
    "arena_decide": ([_I32, _I64], [_I32]),
}
OPTIONAL_EXPORTS = {"arena_panic": ([], [_I64])}


class Rejected(Exception):
    """The module is not an acceptable bot."""


class BotFault(Exception):
    """A call failed. `kind` is the referee's failure type: crash, timeout or illegal_action."""

    def __init__(self, kind: str, message: str):
        super().__init__(message)
        self.kind = kind
        self.message = message


# --- static checks ------------------------------------------------------------------------------------------


def _leb(raw: bytes, i: int) -> tuple[int, int]:
    value = shift = 0
    while True:
        if i >= len(raw) or shift > 63:
            raise Rejected("malformed module: bad integer")
        byte = raw[i]
        i += 1
        value |= (byte & 0x7F) << shift
        if byte < 0x80:
            return value, i
        shift += 7


def measure(raw: bytes) -> dict:
    """Sizes that must be bounded before Cranelift sees the module."""
    if len(raw) > MAX_MODULE_BYTES:
        raise Rejected(f"module is {len(raw)} bytes, limit {MAX_MODULE_BYTES}")
    if raw[:8] != b"\0asm\x01\0\0\0":
        raise Rejected("not a binary WebAssembly module")
    out = {"bytes": len(raw), "code_bytes": 0, "max_function_bytes": 0, "functions": 0}
    i = 8
    while i < len(raw):
        section = raw[i]
        size, i = _leb(raw, i + 1)
        end = i + size
        if end > len(raw):
            raise Rejected("malformed module: truncated section")
        if section == 10:  # code
            out["code_bytes"] += size
            if out["code_bytes"] > MAX_CODE_BYTES:
                raise Rejected(f"code section exceeds {MAX_CODE_BYTES} bytes")
            count, j = _leb(raw, i)
            if count > MAX_FUNCTIONS:
                raise Rejected(f"more than {MAX_FUNCTIONS} functions")
            out["functions"] = count
            for _ in range(count):
                body, j = _leb(raw, j)
                if body > MAX_FUNCTION_BYTES:
                    raise Rejected(
                        f"a function body exceeds {MAX_FUNCTION_BYTES} bytes"
                    )
                out["max_function_bytes"] = max(out["max_function_bytes"], body)
                j += body
        i = end
    return out


_engine: tuple[int, wt.Engine] | None = None


def engine() -> wt.Engine:
    """One engine per process, created on first use so that a fork server never inherits one."""
    global _engine
    if _engine is None or _engine[0] != os.getpid():
        cfg = wt.Config()
        cfg.consume_fuel = True
        cfg.epoch_interruption = True
        cfg.parallel_compilation = False
        cfg.wasm_threads = False
        cfg.wasm_memory64 = False
        cfg.wasm_multi_memory = False
        cfg.wasm_relaxed_simd = False
        cfg.cranelift_nan_canonicalization = True
        cfg.max_wasm_stack = MAX_STACK_BYTES
        cfg.memory_reservation = MAX_MEMORY_BYTES
        cfg.macos_use_mach_ports = False  # plain signals work after fork
        _engine = (os.getpid(), wt.Engine(cfg))
    return _engine[1]


def _signature(ty) -> tuple[list[str], list[str]]:
    return [str(p) for p in ty.params], [str(r) for r in ty.results]


def validate(raw: bytes) -> wt.Module:
    """Compile `raw` and check its whole interface. Raises Rejected with the reason."""
    measure(raw)
    try:
        module = wt.Module(engine(), raw)
    except wt.WasmtimeError as e:
        raise Rejected(f"wasmtime refused the module: {str(e)[:500]}") from None
    for imp in module.imports:
        key = (imp.module, imp.name)
        if (
            key not in IMPORTS
            or not isinstance(imp.type, wt.FuncType)
            or _signature(imp.type) != IMPORTS[key]
        ):
            raise Rejected(
                f"forbidden import {imp.module}.{imp.name} (allowed: arena.fuel_left)"
            )
    exports = {e.name: e.type for e in module.exports}
    memory = exports.get("memory")
    if not isinstance(memory, wt.MemoryType) or memory.is_shared or memory.is_64:
        raise Rejected("a private 32-bit memory must be exported as `memory`")
    if memory.limits.max is None:
        raise Rejected(
            "unbounded memory: no declared maximum (build with build_submission.sh)"
        )
    if memory.limits.max * 65536 > MAX_MEMORY_BYTES:
        raise Rejected(f"declared memory maximum exceeds {MAX_MEMORY_BYTES} bytes")
    for name, want in (REQUIRED_EXPORTS | OPTIONAL_EXPORTS).items():
        ty = exports.get(name)
        if ty is None and name in OPTIONAL_EXPORTS:
            continue
        if not isinstance(ty, wt.FuncType) or _signature(ty) != want:
            raise Rejected(f"export {name} is missing or has the wrong signature")
    return module


# --- observations -------------------------------------------------------------------------------------------


def _str(out: list[bytes], text: str) -> None:
    data = text.encode("utf-8", "replace")
    out.append(struct.pack("<I", len(data)))
    out.append(data)


def encode_observation(
    *,
    player: int,
    game: str,
    state: str,
    info: str,
    history: list[int],
    legal: list[int],
    names: list[str],
) -> bytes:
    out = [b"AOB1", struct.pack("<I", player)]
    _str(out, game)
    _str(out, state)
    _str(out, info)
    out.append(struct.pack(f"<I{len(history)}I", len(history), *history))
    out.append(struct.pack("<I", len(legal)))
    for action, name in zip(legal, names, strict=True):
        out.append(struct.pack("<I", action))
        _str(out, name)
    return b"".join(out)


def encode_openspiel(obs: dict) -> bytes:
    """From match_worker's observation. Only these seat-visible fields are read; obs["state"] (a sampled world
    and its RNG) is deliberately ignored, so hidden information cannot reach the bot."""
    legal = [int(a) for a in obs["legal_actions"]]
    names = {int(a): str(n) for a, n in (obs.get("action_names") or {}).items()}
    info = str(obs.get("info_state") or "")
    return encode_observation(
        player=int(obs["player_id"]),
        game=str(obs["game_name"]),
        state=str(obs.get("observation") or info),
        info=info,
        history=[int(a) for a in obs.get("history") or []],
        legal=legal,
        names=[names.get(a, "") for a in legal],
    )


def encode_rust(
    game: str, player: int, view_json: str, legal: list[int], names: list[str]
) -> bytes:
    """A Rust game's seat view (hidden information already resampled by the referee), passed through."""
    json.loads(view_json)
    return encode_observation(
        player=player,
        game=game,
        state=view_json,
        info="",
        history=[],
        legal=legal,
        names=names,
    )


# --- execution ----------------------------------------------------------------------------------------------


class _Watchdog:
    """Increments the engine epoch once if a call is still running at its deadline."""

    def __init__(self, eng: wt.Engine):
        self.eng = eng
        self.cond = threading.Condition()
        self.deadline: float | None = None
        threading.Thread(target=self._run, daemon=True, name="arena-epoch").start()

    def _run(self) -> None:
        with self.cond:
            while True:
                if self.deadline is None:
                    self.cond.wait()
                    continue
                left = self.deadline - time.monotonic()
                if left > 0:
                    self.cond.wait(left)
                    continue
                self.eng.increment_epoch()
                self.deadline = None

    def arm(self, seconds: float) -> None:
        with self.cond:
            self.deadline = time.monotonic() + seconds
            self.cond.notify()

    def disarm(self) -> None:
        with self.cond:
            self.deadline = None  # no notify: the thread notices when its wait ends


_watchdog: tuple[int, _Watchdog] | None = None


def _guard() -> _Watchdog:
    global _watchdog
    if _watchdog is None or _watchdog[0] != os.getpid():
        _watchdog = (os.getpid(), _Watchdog(engine()))
    return _watchdog[1]


class Bot:
    """One instance for one game: its own store, memory and seed."""

    def __init__(self, module: wt.Module, seed: int, init_time_s: float):
        self.seed = int(seed) & (2**64 - 1)
        self.decisions = 0
        self.fuel_used = 0
        self.store = wt.Store(engine())
        self.store.set_limits(
            memory_size=MAX_MEMORY_BYTES,
            table_elements=MAX_TABLE_ELEMENTS,
            instances=1,
            tables=1,
            memories=1,
        )
        ref = weakref.ref(self.store)
        fuel_left = wt.Func(
            self.store, wt.FuncType([], [wt.ValType.i64()]), lambda: ref().get_fuel()
        )
        imports = [fuel_left for _ in module.imports]

        def instantiate():
            exports = wt.Instance(self.store, module, imports).exports(self.store)
            self.memory = exports["memory"]
            names = {e.name for e in module.exports}
            self.fn = {
                n: exports[n]
                for n in (*REQUIRED_EXPORTS, *OPTIONAL_EXPORTS)
                if n in names
            }
            version = self.fn["arena_abi_version"](self.store)
            if version != ABI_VERSION:
                raise BotFault(
                    "crash", f"bot uses ABI {version}, this host runs ABI {ABI_VERSION}"
                )

        self._limited(init_time_s, instantiate, "init")

    def _limited(self, seconds: float, call, what: str):
        fuel = max(1, int(seconds * FUEL_PER_SECOND))
        self.store.set_fuel(fuel)
        self.store.set_epoch_deadline(1)
        guard = _guard()
        guard.arm(seconds)
        try:
            return call()
        except wt.Trap as trap:
            raise self._fault(trap, what) from None
        except wt.WasmtimeError as e:
            raise BotFault("crash", f"{what} failed: {str(e)[:800]}") from None
        finally:
            guard.disarm()
            try:
                self.fuel_used = fuel - self.store.get_fuel()
            except wt.WasmtimeError:
                pass

    def _fault(self, trap: wt.Trap, what: str) -> BotFault:
        code = trap.trap_code
        if code == wt.TrapCode.OUT_OF_FUEL:
            return BotFault("timeout", f"{what} ran out of fuel")
        if code == wt.TrapCode.INTERRUPT:
            return BotFault("timeout", f"{what} passed its wall-clock deadline")
        text = f"{what} trapped: {code.name.lower() if code else trap.message[:200]}"
        pages = self.memory.size(self.store) if hasattr(self, "memory") else 0
        panic = self._panic()
        if panic:
            text += f"; panic: {panic}"
        elif pages * 65536 >= MAX_MEMORY_BYTES * 3 // 4:
            text += f"; memory limit ({pages * 65536} of {MAX_MEMORY_BYTES} bytes in use, growth refused)"
        return BotFault("crash", text)

    def _panic(self) -> str:
        fn = getattr(self, "fn", {}).get("arena_panic")
        if fn is None:
            return ""
        try:
            self.store.set_fuel(1_000_000)
            self.store.set_epoch_deadline(1)
            packed = fn(self.store) & (2**64 - 1)
            ptr, size = packed >> 32, packed & 0xFFFFFFFF
            if not 0 < size <= MAX_PANIC_BYTES or ptr + size > self.memory.data_len(
                self.store
            ):
                return ""
            return bytes(self.memory.read(self.store, ptr, ptr + size)).decode(
                "utf-8", "replace"
            )
        except (wt.Trap, wt.WasmtimeError):
            return ""

    def decide(self, observation: bytes, n_legal: int, time_s: float) -> int:
        """Index of the chosen legal action. Raises BotFault."""
        if len(observation) > MAX_OBS_BYTES:
            raise BotFault("crash", "observation exceeds the host limit")
        digest = hashlib.sha256(
            b"arena-seed" + struct.pack("<QQ", self.seed, self.decisions)
        ).digest()
        seed = int.from_bytes(digest[:8], "little", signed=True)
        self.decisions += 1
        size = len(observation)

        def call():
            ptr = self.fn["arena_input"](self.store, size) & 0xFFFFFFFF
            if ptr == 0 or ptr + size > self.memory.data_len(self.store):
                raise BotFault(
                    "crash",
                    f"arena_input returned an invalid pointer {ptr:#x} for {size} bytes",
                )
            self.memory.write(self.store, observation, ptr)
            return self.fn["arena_decide"](self.store, size, seed)

        index = self._limited(time_s, call, "decision")
        if not 0 <= index < n_legal:
            raise BotFault(
                "illegal_action",
                f"policy returned index {index}; there are {n_legal} legal actions",
            )
        return index


# --- module files --------------------------------------------------------------------------------------------


def read_module(path: Path) -> bytes:
    with open(path, "rb") as f:
        raw = f.read(MAX_MODULE_BYTES + 1)
    if len(raw) > MAX_MODULE_BYTES:
        raise Rejected(f"module exceeds {MAX_MODULE_BYTES} bytes")
    return raw
