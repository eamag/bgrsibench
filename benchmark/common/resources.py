"""Shared process, CPU, memory, and Metal GPU accounting, live resource caps, and sandboxed runner.

Used by devrun/run_dev.py and any script executing untrusted or resource-bounded workloads:
- ProcLedger: live CPU of a run's process tree, owned sidecars/servers, and escaped processes.
- GpuLog: sampled Metal GPU time from IOKit's AGXDeviceUserClient `accumulatedGPUTime` (no sudo).
- ResourceCaps: live enforcement of physical memory footprint (`phys_footprint`, covering both
  CPU RAM and Apple Silicon unified/Metal allocations) and CPU core duty cycling (`SIGSTOP`/`SIGCONT`).
- resolve_caps: per-dimension CLI override over `common/resource_caps.toml` rules and defaults.
- run_sandboxed: one-call launcher combining `common.sandbox` (Seatbelt + GPU/Metal toggle) with
  `ProcLedger`, `ResourceCaps`, `GpuLog`, and wall/CPU/GPU budget enforcement.
"""

from __future__ import annotations

import ctypes
import fnmatch
import os
import re
import signal
import subprocess
import sys
import threading
import time
import tomllib
import uuid
from collections import deque
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from common import isolation
from common.sandbox import DEFAULT_REPO_ROOT

try:
    import psutil
except ImportError:  # pragma: no cover
    psutil = None

DEFAULT_POLICY = Path(__file__).resolve().with_name("resource_caps.toml")

# Process names that belong to the agent CLI rather than to work the agent started.
AGENT_CLI_NAMES = {
    "claude",
    "codex",
    "opencode",
    "agy",
    "pi",
    "node",
    "bun",
    "sandbox-exec",
}


class TreeCPU:
    """Fallback process-tree CPU sampler (peak per pid + start time)."""

    def __init__(self, root_pid: int, include_root: bool):
        self.root_pid = root_pid
        self.include_root = include_root
        self.seen: dict[tuple[int, float], tuple[str, float]] = {}
        self.method = "psutil" if psutil is not None else "ps"
        self.samples = 0

    def sample(self) -> None:
        self.samples += 1
        try:
            procs = self._psutil() if psutil is not None else self._ps()
        except Exception:
            return
        for key, name, cpu in procs:
            prev = self.seen.get(key)
            if prev is None or cpu > prev[1]:
                self.seen[key] = (name, cpu)

    def _psutil(self):
        out = []
        try:
            root = psutil.Process(self.root_pid)
            members = [root] + root.children(recursive=True)
        except psutil.Error:
            return out
        for p in members:
            try:
                with p.oneshot():
                    t = p.cpu_times()
                    out.append(((p.pid, p.create_time()), p.name(), t.user + t.system))
            except psutil.Error:
                continue
        return out

    def _ps(self):
        text = subprocess.run(
            ["ps", "-A", "-o", "pid=,ppid=,time=,comm="],
            capture_output=True,
            text=True,
            timeout=10,
        ).stdout
        rows = {}
        kids: dict[int, list[int]] = {}
        for line in text.splitlines():
            parts = line.split(None, 3)
            if len(parts) < 4:
                continue
            pid, ppid = int(parts[0]), int(parts[1])
            rows[pid] = (parts[3].rsplit("/", 1)[-1], _ps_seconds(parts[2]))
            kids.setdefault(ppid, []).append(pid)
        out, stack = [], [self.root_pid]
        while stack:
            pid = stack.pop()
            if pid in rows:
                out.append(((pid, 0.0), rows[pid][0], rows[pid][1]))
            stack.extend(kids.get(pid, []))
        return out

    def summary(self) -> dict[str, Any]:
        root_cpu = sum(
            cpu for (pid, _), (_, cpu) in self.seen.items() if pid == self.root_pid
        )
        others = {k: v for k, v in self.seen.items() if k[0] != self.root_pid}
        by_name: dict[str, float] = {}
        for name, cpu in others.values():
            by_name[name] = by_name.get(name, 0.0) + cpu
        cli = sum(
            cpu for name, cpu in others.values() if name.lower() in AGENT_CLI_NAMES
        )
        total = sum(cpu for _, cpu in others.values())
        res = {
            "method": self.method,
            "samples": self.samples,
            "processes": len(others),
            "descendants_cpu_s": round(total, 2),
            "descendants_cpu_s_excl_agent_cli": round(total - cli, 2),
            "root_cpu_s": round(root_cpu, 2),
            "top_by_name": {
                k: round(v, 2)
                for k, v in sorted(by_name.items(), key=lambda kv: -kv[1])[:8]
            },
        }
        if self.include_root:
            res["tree_cpu_s"] = round(total + root_cpu, 2)
        return res


def _ps_seconds(text: str) -> float:
    """Parse ps TIME format: [[dd-]hh:]mm:ss[.cc]."""
    days = 0
    if "-" in text:
        d, text = text.split("-", 1)
        days = int(d)
    parts = [float(x) for x in text.split(":")]
    secs = 0.0
    for x in parts:
        secs = secs * 60 + x
    return days * 86400 + secs


class Sampler:
    """Rate-limited sampling helper for runner polling loops."""

    def __init__(self, interval_s: float = 1.0):
        self.interval_s = interval_s
        self.last = 0.0

    def due(self) -> bool:
        now = time.monotonic()
        if now - self.last >= self.interval_s:
            self.last = now
            return True
        return False


def _norm_cap(value: float | None) -> float | None:
    if value is None or value <= 0:
        return None
    return float(value)


def resolve_caps(
    runs_dir: str,
    attempt: int,
    max_cores: float | None,
    mem_cap_gb: float | None,
    policy: Path | str | None = None,
):
    """Return `(max_cores, mem_cap_gb, source)` combining CLI overrides and policy TOML.

    Per-dimension precedence:
    - An explicit CLI flag wins for that dimension (`0` explicitly disables the cap).
    - Any unset (`None`) dimension falls back to the first matching `[[rule]]` in the policy file,
      then to `[defaults]` if present.
    """
    policy_cores: float | None = None
    policy_mem: float | None = None
    policy_source: str | None = None

    policy_path = Path(policy) if policy is not None else DEFAULT_POLICY
    if policy_path.exists():
        cfg = tomllib.loads(policy_path.read_text())
        runs_path = Path(runs_dir).resolve()
        matched_rule = False
        for i, rule in enumerate(cfg.get("rule", [])):
            pattern = rule.get("runs_dir")
            path_pattern = rule.get("runs_path")
            matched = (
                pattern is not None and fnmatch.fnmatch(runs_path.name, pattern)
            ) or (
                path_pattern is not None
                and fnmatch.fnmatch(str(runs_path), path_pattern)
            )
            if matched and attempt >= int(rule.get("min_attempt", 1)):
                policy_cores = _norm_cap(rule.get("max_cores"))
                policy_mem = _norm_cap(rule.get("mem_cap_gb"))
                policy_source = (
                    f"{policy_path.name} rule {i + 1} ({pattern or path_pattern})"
                )
                matched_rule = True
                break
        if not matched_rule and isinstance(cfg.get("defaults"), dict):
            defaults = cfg["defaults"]
            policy_cores = _norm_cap(defaults.get("max_cores"))
            policy_mem = _norm_cap(defaults.get("mem_cap_gb"))
            if policy_cores is not None or policy_mem is not None:
                policy_source = f"{policy_path.name} defaults"

    final_cores = _norm_cap(max_cores) if max_cores is not None else policy_cores
    final_mem = _norm_cap(mem_cap_gb) if mem_cap_gb is not None else policy_mem

    if max_cores is not None and mem_cap_gb is not None:
        source = "command-line flags"
    elif max_cores is not None or mem_cap_gb is not None:
        source = (
            f"command-line flags + {policy_source}"
            if policy_source is not None
            else "command-line flags"
        )
    else:
        source = policy_source

    return final_cores, final_mem, source


def kill_pids(pids) -> None:
    """Best-effort SIGKILL for a collection of pids (and their process groups if detached)."""
    for pid in pids:
        try:
            os.kill(pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass


def apply_resource_env(
    env: dict[str, str],
    max_cores: float | None = None,
    mem_cap_gb: float | None = None,
    allow_gpu: bool = True,
) -> dict[str, str]:
    """Expose resource caps and GPU setting to the run and bound common thread pools."""
    if max_cores is not None and max_cores > 0:
        n = str(max(1, int(max_cores)))
        env["BENCH_MAX_CORES"] = n
        for k in (
            "OMP_NUM_THREADS",
            "OPENBLAS_NUM_THREADS",
            "MKL_NUM_THREADS",
            "VECLIB_MAXIMUM_THREADS",
            "NUMEXPR_MAX_THREADS",
            "RAYON_NUM_THREADS",
        ):
            env[k] = n
        try:
            existing_jobs = (
                int(env["CARGO_BUILD_JOBS"]) if "CARGO_BUILD_JOBS" in env else None
            )
        except ValueError:
            existing_jobs = None
        if existing_jobs is None or existing_jobs > int(n):
            env["CARGO_BUILD_JOBS"] = n
    if mem_cap_gb is not None and mem_cap_gb > 0:
        env["BENCH_MEM_CAP_GB"] = str(mem_cap_gb)
    if not allow_gpu:
        env["BENCH_ALLOW_GPU"] = "0"
    return env


class _RusageInfoV2(ctypes.Structure):
    _fields_ = [("uuid", ctypes.c_uint8 * 16)] + [
        (n, ctypes.c_uint64)
        for n in (
            "user",
            "system",
            "pkg_idle_wkups",
            "interrupt_wkups",
            "pageins",
            "wired_size",
            "resident_size",
            "phys_footprint",
            "proc_start_abstime",
            "proc_exit_abstime",
            "child_user",
            "child_system",
            "child_pkg_idle_wkups",
            "child_interrupt_wkups",
            "child_pageins",
            "child_elapsed_abstime",
            "diskio_bytesread",
            "diskio_byteswritten",
        )
    ]


class _Timebase(ctypes.Structure):
    _fields_ = [("numer", ctypes.c_uint32), ("denom", ctypes.c_uint32)]


try:
    _libproc = ctypes.CDLL("/usr/lib/libproc.dylib")
    _libc = ctypes.CDLL(None)
    _tb = _Timebase()
    _libc.mach_timebase_info(ctypes.byref(_tb))
    _TICK_S = _tb.numer / _tb.denom / 1e9
    _libc.mach_absolute_time.restype = ctypes.c_uint64
except Exception:  # pragma: no cover - not macOS
    _libproc = None
    _TICK_S = 1e-9


# Linux has no libproc: the same figures come from /proc. Without this branch every process reads as
# exited, so a run's agent would be stopped within seconds and nothing would be metered.
_LINUX = sys.platform.startswith("linux")
_CLK_TCK = os.sysconf("SC_CLK_TCK") if _LINUX else 100
_PAGE_SIZE = os.sysconf("SC_PAGE_SIZE") if _LINUX else 4096


def _linux_stat(pid: int) -> tuple[bytes, float, float, int] | None:
    """(state, own CPU s, reaped-children CPU s, start in clock ticks since boot) or None."""
    try:
        with open(f"/proc/{int(pid)}/stat", "rb") as f:
            data = f.read()
        v = data[data.rindex(b")") + 2 :].split()
        return (
            v[0],
            (int(v[11]) + int(v[12])) / _CLK_TCK,
            (int(v[13]) + int(v[14])) / _CLK_TCK,
            int(v[19]),
        )
    except (OSError, ValueError, IndexError):
        return None


def _linux_footprint(pid: int) -> int:
    """Proportional set size plus swap, the nearest Linux figure to phys_footprint (shared pages
    are split between their users); plain resident size when smaps_rollup cannot be read."""
    try:
        with open(f"/proc/{int(pid)}/smaps_rollup", "rb") as f:
            kb = sum(
                int(line.split()[1])
                for line in f
                if line.startswith((b"Pss:", b"SwapPss:"))
            )
        return kb * 1024
    except (OSError, ValueError, IndexError):
        pass
    try:
        with open(f"/proc/{int(pid)}/statm", "rb") as f:
            return int(f.read().split()[1]) * _PAGE_SIZE
    except (OSError, ValueError, IndexError):
        return 0


def _read_rusage(pid: int) -> _RusageInfoV2 | None:
    if _libproc is None:
        return None
    r = _RusageInfoV2()
    if _libproc.proc_pid_rusage(int(pid), 2, ctypes.byref(r)) != 0:
        return None
    return r


def mach_now() -> int:
    """Now, in the units of a process start time (mach ticks; on Linux clock ticks since boot)."""
    if _LINUX:
        return int(time.clock_gettime(time.CLOCK_BOOTTIME) * _CLK_TCK)
    return int(_libc.mach_absolute_time()) if _libproc is not None else 0


def proc_usage(pid: int) -> tuple[float, int, int] | None:
    """(own CPU s, physical footprint bytes, start abstime) or None."""
    if _LINUX:
        st = _linux_stat(pid)
        return None if st is None else (st[1], _linux_footprint(pid), st[3])
    r = _read_rusage(pid)
    if r is None:
        return None
    return (
        (r.user + r.system) * _TICK_S,
        int(r.phys_footprint),
        int(r.proc_start_abstime),
    )


def proc_rusage(pid: int) -> tuple[float, float, int] | None:
    """(own CPU s, reaped-children CPU s, start abstime) or None."""
    if _LINUX:
        st = _linux_stat(pid)
        return None if st is None else (st[1], st[2], st[3])
    r = _read_rusage(pid)
    if r is None:
        return None
    return (
        (r.user + r.system) * _TICK_S,
        (r.child_user + r.child_system) * _TICK_S,
        int(r.proc_start_abstime),
    )


def proc_exited(pid: int) -> bool:
    """True once a child has exited, before it is reaped (a zombie still has its rusage)."""
    if _LINUX:
        st = _linux_stat(pid)
        return st is None or st[0] in (b"Z", b"X")
    r = _read_rusage(pid)
    if r is None:
        return True
    return r.proc_exit_abstime != 0


class ResourceCaps:
    """Live enforcement of aggregate physical footprint (`phys_footprint`) and CPU core caps."""

    TICK = 0.25
    WINDOW = 8  # ticks in the moving average (2 s)

    def __init__(
        self, max_cores: float | None, mem_cap_gb: float | None, log_path: Path | None
    ):
        self.max_cores = _norm_cap(max_cores)
        self.mem_cap_gb = _norm_cap(mem_cap_gb)
        self.log_path = Path(log_path) if log_path is not None else None
        self.members: dict[tuple[int, int], str] = {}
        self.roles: dict[tuple[int, int], str] = {}
        self.prev: dict[tuple[int, int], float] = {}
        self.frac = 1.0
        self.window: deque = deque(maxlen=self.WINDOW)
        self.stopped: set[tuple[int, int]] = set()
        self.kills: list[dict[str, Any]] = []
        self.throttled_ticks = 0
        self.throttle_episodes = 0
        self.peak_cores = 0.0
        self.peak_mem_gb = 0.0
        self.peak_mem_gb_by_role: dict[str, float] = {}
        self.t_prev: float | None = None
        self.kill_quiet_until = 0.0
        self.done = threading.Event()
        self.thread = threading.Thread(
            target=self._run, daemon=True, name="resource-caps"
        )

    def set_members(self, nodes) -> None:
        nodes = list(nodes)
        self.members = {
            (n.pid, n.start): ("s" if n.role == "server" else "m")
            for n in nodes
            if not n.cli
        }
        self.roles = {(n.pid, n.start): n.role for n in nodes if not n.cli}

    def start(self) -> None:
        self.log(
            f"caps: at most {self.max_cores} cores at once, {self.mem_cap_gb} GB memory"
        )
        self.thread.start()

    def stop(self) -> None:
        self.done.set()
        if self.thread.is_alive() and threading.current_thread() is not self.thread:
            self.thread.join(timeout=5)
        try:
            self._resume()
        except RuntimeError:
            pass

    def log(self, text: str) -> None:
        if self.log_path is None:
            return
        try:
            with open(self.log_path, "a") as f:
                f.write(f"[{time.strftime('%F %T')}] {text}\n")
        except OSError:
            pass

    def summary(self) -> dict[str, Any]:
        return {
            "max_cores": self.max_cores,
            "mem_cap_gb": self.mem_cap_gb,
            "throttled_s": round(self.throttled_ticks * self.TICK, 1),
            "throttle_episodes": self.throttle_episodes,
            "peak_cores_2s": round(self.peak_cores, 2),
            "peak_mem_gb": round(self.peak_mem_gb, 2),
            "peak_mem_gb_by_role": {
                role: round(gb, 2)
                for role, gb in sorted(self.peak_mem_gb_by_role.items())
            },
            "mem_kills": self.kills,
            "method": "SIGSTOP/SIGCONT duty cycle over workload processes and owned model sidecars "
            "(not the agent CLI or eval server); physical footprint summed over all tracked processes "
            "(includes Apple Silicon unified/Metal memory)",
        }

    def _job_root(self, pid: int, members: set[int]) -> int:
        """Topmost ancestor of pid still inside the workload and not a shell or agent CLI."""
        if psutil is None:
            return pid
        stop = (
            "sh",
            "bash",
            "zsh",
            "dash",
            "fish",
            "node",
            "claude",
            "agy",
            "codex",
            "opencode",
            "pi",
        )
        root = pid
        try:
            p = psutil.Process(pid)
            for parent in p.parents():
                name = parent.name().lower()
                if (
                    parent.pid not in members
                    or name in stop
                    or "language_server" in name
                    or "antigravity" in name
                ):
                    break
                root = parent.pid
        except Exception:
            pass
        return root

    def _kill_tree(self, root: int) -> list[int]:
        if psutil is None:
            try:
                os.kill(root, signal.SIGKILL)
                return [root]
            except OSError:
                return []
        try:
            r = psutil.Process(root)
            procs = r.children(recursive=True) + [r]
        except Exception:
            return []
        for q in procs:
            try:
                q.kill()
            except Exception:
                pass
        return [q.pid for q in procs]

    def _alive(self, key: tuple[int, int]) -> bool:
        u = proc_usage(key[0])
        return u is not None and u[2] == key[1]

    def _signal(self, keys, sig: int) -> None:
        for key in keys:
            if self._alive(key):
                try:
                    os.kill(key[0], sig)
                except OSError:
                    pass

    def _resume(self) -> None:
        if self.stopped:
            self._signal(list(self.stopped), signal.SIGCONT)
            self.stopped.clear()

    def _measure(self):
        now = time.monotonic()
        dt = (now - self.t_prev) if self.t_prev else None
        self.t_prev = now
        members = self.members
        cur, cpu_m, cpu_s, mem = {}, 0.0, 0.0, {}
        for key, kind in members.items():
            u = proc_usage(key[0])
            if u is None or u[2] != key[1]:
                continue
            cur[key] = u[0]
            mem[key] = (u[1], kind)
            if key in self.prev:
                d = max(0.0, u[0] - self.prev[key])
                if kind == "m":
                    cpu_m += d
                else:
                    cpu_s += d
        self.prev = cur
        if not dt:
            return None
        return cpu_m / dt, cpu_s / dt, mem

    def _tick(self) -> None:
        m = self._measure()
        if m is None:
            self.done.wait(self.TICK)
            return
        m_cores, s_cores, mem = m
        total_mem = sum(b for b, _ in mem.values()) / 2**30
        self.peak_mem_gb = max(self.peak_mem_gb, total_mem)
        role_mem: dict[str, float] = {}
        for key, (bytes_used, _) in mem.items():
            role = self.roles.get(key, "unknown")
            role_mem[role] = role_mem.get(role, 0.0) + bytes_used / 2**30
        for role, gb in role_mem.items():
            self.peak_mem_gb_by_role[role] = max(
                self.peak_mem_gb_by_role.get(role, 0.0), gb
            )
        if (
            self.mem_cap_gb
            and total_mem > self.mem_cap_gb
            and time.monotonic() >= self.kill_quiet_until
        ):
            cand = [(b, k) for k, (b, kind) in mem.items() if kind == "m"]
            if cand:
                b, key = max(cand)
                name = "?"
                if psutil is not None:
                    try:
                        name = " ".join(psutil.Process(key[0]).cmdline())[:200]
                    except Exception:
                        pass
                root, killed = key[0], []
                if self._alive(key):
                    root = self._job_root(
                        key[0], {k[0] for k, (_, kind) in mem.items() if kind == "m"}
                    )
                    if psutil is not None:
                        try:
                            name = " ".join(psutil.Process(root).cmdline())[:200]
                        except Exception:
                            pass
                    killed = self._kill_tree(root)
                self.stopped = {k for k in self.stopped if k[0] not in killed}
                self.kill_quiet_until = time.monotonic() + 1.0
                ev = {
                    "t": time.strftime("%F %T"),
                    "pid": key[0],
                    "job_root": root,
                    "processes_killed": len(killed),
                    "cmd": name,
                    "process_gb": round(b / 2**30, 2),
                    "total_gb": round(total_mem, 2),
                }
                self.kills.append(ev)
                self.log(
                    f"memory {total_mem:.2f} GB > cap {self.mem_cap_gb} GB: killed the job of pid {key[0]} "
                    f"({b / 2**30:.2f} GB; {len(killed)} processes from pid {root}): {name}"
                )
        if not self.max_cores:
            self.done.wait(self.TICK)
            return
        self.window.append((m_cores, s_cores))
        avg_m = sum(x for x, _ in self.window) / len(self.window)
        avg_s = sum(y for _, y in self.window) / len(self.window)
        self.peak_cores = (
            max(self.peak_cores, avg_m + avg_s)
            if len(self.window) == self.WINDOW
            else self.peak_cores
        )
        target = max(0.5, self.max_cores - avg_s)
        if self.frac >= 1.0 and avg_m + avg_s <= self.max_cores * 1.02:
            new = 1.0
        else:
            demand = m_cores / max(self.frac, 0.02)
            new = min(1.0, max(0.03, target / max(demand, 1e-6)))
            new = 0.5 * self.frac + 0.5 * new
            if new > 0.97 and demand <= target:
                new = 1.0
        if new < 1.0 and self.frac >= 1.0:
            self.throttle_episodes += 1
            self.log(
                f"cores {avg_m + avg_s:.1f} > cap {self.max_cores} (agent {avg_m:.1f}, eval server {avg_s:.1f}): "
                f"pausing workload processes part of the time"
            )
        elif new >= 1.0 and self.frac < 1.0:
            self.log("cores back under the cap: no more pausing")
        self.frac = new
        if self.frac >= 1.0:
            self._resume()
            self.done.wait(self.TICK)
            return
        self.throttled_ticks += 1
        run_s = self.frac * self.TICK
        self._resume()
        if self.done.wait(run_s):
            return
        keys = [k for k, kind in self.members.items() if kind == "m"]
        self._signal(keys, signal.SIGSTOP)
        self.stopped.update(keys)
        self.done.wait(self.TICK - run_s)
        self._resume()

    def _run(self) -> None:
        try:
            while not self.done.is_set():
                self._tick()
        except Exception as e:  # never leave processes stopped
            self.log(f"caps error, enforcement off: {e!r}")
        finally:
            self._resume()


def _ppid_map() -> dict[int, int]:
    if psutil is None:
        return {}
    try:
        return psutil._ppid_map()
    except Exception:
        out = {}
        for p in psutil.process_iter(["ppid"]):
            out[p.pid] = p.info["ppid"]
        return out


def run_helper(cmd: list[str], timeout: float = 15.0) -> tuple[str, float]:
    """Run a measuring helper (e.g. ioreg) and return `(stdout, cpu_seconds)`.

    Reaped with wait4 so its CPU is known exactly and can be subtracted from RUSAGE_CHILDREN.
    """
    p = subprocess.Popen(
        cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL
    )
    chunks: list[bytes] = []

    def _read():
        assert p.stdout is not None
        try:
            chunks.append(p.stdout.read())
        finally:
            p.stdout.close()

    reader = threading.Thread(target=_read, daemon=True)
    reader.start()
    reader.join(timeout=timeout)
    if reader.is_alive():
        try:
            p.kill()
        except OSError:
            pass
        reader.join(timeout=2)
    _, status, ru = os.wait4(p.pid, 0)
    p.returncode = os.waitstatus_to_exitcode(status)
    return b"".join(chunks).decode(errors="replace"), ru.ru_utime + ru.ru_stime


class _Node:
    __slots__ = (
        "pid",
        "start",
        "ppid",
        "name",
        "role",
        "cli",
        "own",
        "child",
        "root",
        "escaped",
    )

    def __init__(self, pid, start, ppid, name, role, cli, root, escaped=False):
        self.pid, self.start, self.ppid, self.name, self.role, self.cli = (
            pid,
            start,
            ppid,
            name,
            role,
            cli,
        )
        self.own = self.child = 0.0
        self.root, self.escaped = root, escaped


class ProcLedger:
    """Live CPU accounting for a run's process tree, owned sidecars/servers, and escaped processes."""

    def __init__(
        self, workspace: Path, marker: tuple[str, str], cli_names=AGENT_CLI_NAMES
    ):
        self.workspace = str(Path(workspace).resolve())
        self.marker_key, self.marker_val = marker
        self.cli_names = {n.lower() for n in cli_names}
        self.nodes: dict[tuple[int, int], _Node] = {}
        self.roots: dict[int, tuple[str, bool]] = {}
        self.agent_sid: int | None = None
        self.t0_abs = mach_now()
        self.banked = 0.0
        self.banked_by_role: dict[str, float] = {}
        self.banked_escaped = 0.0
        self.cli_reaped = 0.0
        self.server_baseline = 0.0
        self.checked: set[tuple[int, int]] = set()
        self.prev_pids: set[int] = set()
        self.raw_prev: dict[str, float] = {}
        self.offset: dict[str, float] = {}
        self.escaped_seen = 0
        self.samples = 0
        self.sample_time = 0.0
        self.total = 0.0
        self.by_role: dict[str, float] = {}
        self.cli_own = 0.0

    def add_root(self, pid: int, role: str, cli_root: bool = False) -> None:
        self.roots[pid] = (role, cli_root)
        if role == "agent":
            try:
                self.agent_sid = os.getsid(pid)
            except OSError:
                pass

    def _name(self, pid: int) -> str:
        if psutil is None:
            return "?"
        try:
            return psutil.Process(pid).name()
        except Exception:
            return "?"

    def _is_escapee(self, pid: int) -> bool:
        try:
            if self.agent_sid is not None and os.getsid(pid) == self.agent_sid:
                return True
        except OSError:
            return False
        if psutil is None:
            return False
        try:
            p = psutil.Process(pid)
            cwd = p.cwd()
            if cwd == self.workspace or cwd.startswith(self.workspace + "/"):
                return True
            return p.environ().get(self.marker_key) == self.marker_val
        except Exception:
            return False

    def sample(self, scan: bool = False) -> float:
        t_start = time.perf_counter()
        self.samples += 1
        ppmap = _ppid_map()
        kids: dict[int, list[int]] = {}
        for pid, ppid in ppmap.items():
            kids.setdefault(ppid, []).append(pid)
        live_keys: dict[int, tuple[int, int]] = {}
        starts = [(pid, None) for pid in self.roots]
        starts += [(n.pid, None) for n in self.nodes.values() if n.escaped and n.root]
        seen_pids: set[int] = set()
        stack = list(starts)
        while stack:
            pid, parent = stack.pop()
            if pid in seen_pids:
                continue
            ru = proc_rusage(pid)
            if ru is None:
                continue
            seen_pids.add(pid)
            own, child, start = ru
            key = (pid, start)
            node = self.nodes.get(key)
            if node is None:
                if parent is None:
                    role, cli = self.roots.get(pid, ("escaped", False))
                    node = _Node(
                        pid,
                        start,
                        ppmap.get(pid),
                        self._name(pid),
                        role,
                        cli,
                        root=True,
                        escaped=pid not in self.roots,
                    )
                else:
                    name = self._name(pid)
                    cli = parent.cli and name.lower() in self.cli_names
                    node = _Node(
                        pid, start, parent.pid, name, parent.role, cli, root=False
                    )
                self.nodes[key] = node
            node.own, node.child = max(node.own, own), max(node.child, child)
            live_keys[pid] = key
            for c in kids.get(pid, []):
                stack.append((c, node))

        for key, node in list(self.nodes.items()):
            if node.pid in live_keys or node.pid not in ppmap:
                continue
            ru = proc_rusage(node.pid)
            if ru is None or ru[2] != node.start:
                continue
            node.root, node.escaped = True, True
            node.own, node.child = max(node.own, ru[0]), max(node.child, ru[1])
            live_keys[node.pid] = key
            self.escaped_seen += 1

        cand = ppmap.keys() if scan else ppmap.keys() - self.prev_pids
        self.prev_pids = set(ppmap)
        for pid in cand:
            if pid in live_keys or pid <= 1:
                continue
            ru = proc_rusage(pid)
            if ru is None or ru[2] < self.t0_abs:
                continue
            key = (pid, ru[2])
            if key in self.checked or key in self.nodes:
                continue
            self.checked.add(key)
            if self._is_escapee(pid):
                node = _Node(
                    pid,
                    ru[2],
                    ppmap.get(pid),
                    self._name(pid),
                    "escaped",
                    False,
                    root=True,
                    escaped=True,
                )
                node.own, node.child = ru[0], ru[1]
                self.nodes[key] = node
                live_keys[pid] = key
                self.escaped_seen += 1

        live = set(live_keys.values())
        for key in [k for k in self.nodes if k not in live]:
            node = self.nodes.pop(key)
            if not node.root:
                if node.cli:
                    self.cli_reaped += node.own
                continue
            val = node.child + (0.0 if node.cli else node.own)
            self.banked += val
            self.banked_by_role[node.role] = (
                self.banked_by_role.get(node.role, 0.0) + val
            )
            if node.escaped:
                self.banked_escaped += val
            if node.cli:
                self.cli_own += node.own
        by_role = dict(self.banked_by_role)
        cli_live = 0.0
        for node in self.nodes.values():
            v = node.child + (0.0 if node.cli else node.own)
            by_role[node.role] = by_role.get(node.role, 0.0) + v
            if node.cli:
                cli_live += node.own
        self.cli_live_own = cli_live
        by_role["agent"] = by_role.get("agent", 0.0) - self.cli_reaped
        by_role["server"] = by_role.get("server", 0.0) - self.server_baseline
        for role, v in by_role.items():
            prev = self.raw_prev.get(role)
            if prev is not None and v < prev:
                self.offset[role] = self.offset.get(role, 0.0) + (prev - v)
            self.raw_prev[role] = v
        self.by_role = {r: v + self.offset.get(r, 0.0) for r, v in by_role.items()}
        self.total = max(self.total, sum(self.by_role.values()))
        self.sample_time += time.perf_counter() - t_start
        return self.total

    def set_server_baseline(self) -> None:
        """Exclude eval server start-up CPU (e.g. JVM bootstrap) from the run's bill."""
        self.sample()
        self.server_baseline = sum(
            n.own + n.child for n in self.nodes.values() if n.role == "server"
        ) + self.banked_by_role.get("server", 0.0)
        self.total = 0.0
        self.raw_prev.pop("server", None)

    def live_pids(self) -> list[int]:
        return [n.pid for n in self.nodes.values()]

    def escaped_pids(self) -> list[int]:
        return [n.pid for n in self.nodes.values() if n.escaped]

    def summary(self) -> dict[str, Any]:
        by_name: dict[str, float] = {}
        for n in self.nodes.values():
            if not n.cli:
                by_name[n.name] = by_name.get(n.name, 0.0) + n.own
        return {
            "live_cpu_s": round(self.total, 2),
            "unreaped_kept_s": round(sum(self.offset.values()), 2),
            "by_role_s": {k: round(v, 2) for k, v in self.by_role.items()},
            "server_startup_cpu_s_not_charged": round(self.server_baseline, 2),
            "agent_cli_own_cpu_s": round(
                self.cli_own + getattr(self, "cli_live_own", 0.0) + self.cli_reaped, 2
            ),
            "escaped_processes": self.escaped_seen,
            "samples": self.samples,
            "sampler_cpu_s": round(self.sample_time, 2),
            "live_at_end_by_name": {
                k: round(v, 2)
                for k, v in sorted(by_name.items(), key=lambda kv: -kv[1])[:8]
            },
        }


_IOREG_CLIENT = re.compile(r"\+-o (\w*UserClient)\s+<class \w+, id (0x[0-9a-f]+)")
_IOREG_CREATOR = re.compile(r'"IOUserClientCreator" = "pid (\d+), ([^"]*)"')
_IOREG_GPU = re.compile(r'"accumulatedGPUTime"=(\d+)')


def ioreg_gpu_clients() -> tuple[dict[tuple[int, str], tuple[str, float]], float]:
    """Return `({(pid, client_id): (process_name, gpu_seconds)}, helper_cpu_seconds)`."""
    text, cpu = run_helper(["ioreg", "-r", "-c", "AGXDeviceUserClient", "-l", "-w0"])
    if "accumulatedGPUTime" not in text and "IOUserClientCreator" not in text:
        text2, cpu2 = run_helper(["ioreg", "-l", "-w0"])
        text, cpu = text2, cpu + cpu2
    out: dict[tuple[int, str], tuple[str, float]] = {}
    cid, gpu_ns, creator = None, 0, None

    def flush():
        if cid is not None and creator is not None:
            out[(creator[0], cid)] = (creator[1], gpu_ns / 1e9)

    for line in text.splitlines():
        m = _IOREG_CLIENT.search(line)
        if m:
            flush()
            cid, gpu_ns, creator = m.group(2), 0, None
            continue
        if cid is None:
            continue
        if "accumulatedGPUTime" in line:
            gpu_ns += sum(int(x) for x in _IOREG_GPU.findall(line))
        m = _IOREG_CREATOR.search(line)
        if m:
            creator = (int(m.group(1)), m.group(2))
    flush()
    return out, cpu


class GpuLog:
    """Sampled Metal GPU time across tracked PIDs via IOKit AGXDeviceUserClient."""

    def __init__(self):
        self.best: dict[tuple[int, str], tuple[str, float]] = {}
        self.helper_cpu = 0.0
        self.samples = 0
        self.errors = 0

    def sample(self, pids: set[int]) -> None:
        try:
            clients, cpu = ioreg_gpu_clients()
        except Exception:
            self.errors += 1
            return
        self.samples += 1
        self.helper_cpu += cpu
        for (pid, cid), (name, s) in clients.items():
            if pid in pids:
                prev = self.best.get((pid, cid))
                if prev is None or s > prev[1]:
                    self.best[(pid, cid)] = (name, s)

    def seconds(self) -> float:
        return sum(s for _, s in self.best.values())

    def summary(self) -> dict[str, Any]:
        if _LINUX and not self.samples:  # no ioreg here
            return {
                "gpu_s": None,
                "method": "unavailable on Linux",
                "note": "GPU time is not metered on Linux: no figure was measured",
            }
        by_name: dict[str, float] = {}
        for name, s in self.best.values():
            by_name[name] = by_name.get(name, 0.0) + s
        return {
            "gpu_s": round(self.seconds(), 2),
            "method": "ioreg AGXDeviceUserClient accumulatedGPUTime",
            "processes": len({k[0] for k in self.best}),
            "samples": self.samples,
            "errors": self.errors,
            "by_name": {
                k: round(v, 2)
                for k, v in sorted(by_name.items(), key=lambda kv: -kv[1])[:6]
            },
            "note": "sampled Metal GPU time; time after a process's last sample is lost "
            "(<= one interval). Apple Neural Engine time is not exposed by this metric",
        }


@dataclass
class SandboxedResult:
    returncode: int
    status: (
        str  # "ok" | "nonzero" | "timeout" | "budget_cpu" | "budget_gpu" | "mem_killed"
    )
    stdout: str
    stderr: str
    wall_s: float
    cpu_s: float
    gpu_s: float
    peak_mem_gb: float
    caps_summary: dict[str, Any]
    ledger_summary: dict[str, Any]
    gpu_summary: dict[str, Any]


def run_sandboxed(
    cmd: list[str],
    *,
    workspace: Path | str,
    repo_root: Path | str = DEFAULT_REPO_ROOT,
    readable_paths: Sequence[Path | str] | None = None,
    writable_paths: Sequence[Path | str] | None = None,
    listable_dirs: Sequence[Path | str] | None = None,
    write_protected_paths: Sequence[Path | str] | None = None,
    deny_read_paths: Sequence[Path | str] | None = None,
    deny_exec_paths: Sequence[Path | str] | None = None,
    allow_gpu: bool = True,
    max_cores: float | None = None,
    mem_cap_gb: float | None = None,
    wall_timeout_s: float | None = None,
    cpu_cap_s: float | None = None,
    gpu_cap_s: float | None = None,
    env: dict[str, str] | None = None,
    cwd: Path | str | None = None,
    caps_log: Path | str | None = None,
    poll_interval_s: float = 0.1,
    gpu_sample_interval_s: float = 2.0,
) -> SandboxedResult:
    """Run a command inside the Seatbelt sandbox with live CPU/memory/GPU caps and accounting."""
    ws = Path(workspace).resolve()
    ws.mkdir(parents=True, exist_ok=True)
    tmp_dir = ws / ".tmp"
    tmp_dir.mkdir(exist_ok=True)

    run_id = uuid.uuid4().hex[:12]
    run_env = dict(os.environ if env is None else env)
    run_env["TMPDIR"] = str(tmp_dir) + "/"
    run_env["BENCH_RUN_ID"] = run_id
    apply_resource_env(
        run_env, max_cores=max_cores, mem_cap_gb=mem_cap_gb, allow_gpu=allow_gpu
    )

    # Fail closed: when no isolation backend is available this raises IsolationUnavailable
    # instead of silently running the command unsandboxed.
    backend = isolation.select_backend()
    wrapped = backend.wrap_agent_command(
        cmd,
        workspace=ws,
        readable_paths=[Path(p) for p in (readable_paths or [])],
        writable_paths=[Path(p) for p in (writable_paths or [])],
        repo_root=repo_root,
        listable_dirs=listable_dirs,
        write_protected_paths=write_protected_paths,
        deny_read_paths=deny_read_paths,
        deny_exec_paths=deny_exec_paths,
        gpu=allow_gpu,
    )

    ledger = ProcLedger(ws, ("BENCH_RUN_ID", run_id))
    caps = ResourceCaps(max_cores, mem_cap_gb, Path(caps_log) if caps_log else None)
    gpu_log = GpuLog()
    gpu_sampler = Sampler(gpu_sample_interval_s)

    t0 = time.monotonic()
    proc = subprocess.Popen(
        wrapped,
        cwd=str(Path(cwd).resolve() if cwd is not None else ws),
        env=run_env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        start_new_session=True,
    )

    out_chunks: list[bytes] = []
    err_chunks: list[bytes] = []

    def _drain(stream, sink):
        try:
            sink.append(stream.read())
        finally:
            stream.close()

    t_out = threading.Thread(target=_drain, args=(proc.stdout, out_chunks), daemon=True)
    t_err = threading.Thread(target=_drain, args=(proc.stderr, err_chunks), daemon=True)
    t_out.start()
    t_err.start()

    ledger.add_root(proc.pid, "agent", cli_root=False)
    ledger.sample(scan=True)
    caps.set_members(ledger.nodes.values())
    if caps.max_cores or caps.mem_cap_gb:
        caps.start()

    stop_reason: str | None = None
    try:
        while proc.poll() is None:
            ledger.sample()
            caps.set_members(ledger.nodes.values())
            if allow_gpu and gpu_sampler.due():
                gpu_log.sample(set(ledger.live_pids()))
            elapsed = time.monotonic() - t0
            if wall_timeout_s is not None and elapsed >= wall_timeout_s:
                stop_reason = "timeout"
                break
            if cpu_cap_s is not None and ledger.total >= cpu_cap_s:
                stop_reason = "budget_cpu"
                break
            if allow_gpu and gpu_cap_s is not None and gpu_log.seconds() >= gpu_cap_s:
                stop_reason = "budget_gpu"
                break
            time.sleep(poll_interval_s)
    finally:
        if stop_reason is not None or proc.poll() is None:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except OSError:
                pass
            kill_pids(ledger.live_pids())
        caps.stop()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            try:
                proc.kill()
            except OSError:
                pass
            proc.wait(timeout=5)
        ledger.sample(scan=True)
        kill_pids(ledger.escaped_pids())
        t_out.join(timeout=5)
        t_err.join(timeout=5)

    wall_s = time.monotonic() - t0
    rc = proc.returncode if proc.returncode is not None else -9
    if stop_reason is not None:
        status = stop_reason
    elif caps.kills and rc != 0:
        status = "mem_killed"
    elif rc == 0:
        status = "ok"
    else:
        status = "nonzero"

    return SandboxedResult(
        returncode=rc,
        status=status,
        stdout=b"".join(out_chunks).decode(errors="replace"),
        stderr=b"".join(err_chunks).decode(errors="replace"),
        wall_s=round(wall_s, 3),
        cpu_s=round(ledger.total, 3),
        gpu_s=round(gpu_log.seconds(), 3),
        peak_mem_gb=round(caps.peak_mem_gb, 3),
        caps_summary=caps.summary(),
        ledger_summary=ledger.summary(),
        gpu_summary=gpu_log.summary(),
    )
