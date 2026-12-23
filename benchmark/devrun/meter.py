#!/usr/bin/env python3
"""Process tree CPU meter for a metered training build."""

import argparse
import fcntl
import json
import math
import os
import resource
import signal
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

try:
    import tomllib
except ImportError:
    import tomli as tomllib  # type: ignore

import psutil

# devrun/ sits directly under the repository root.
REPO_ROOT = Path(__file__).resolve().parents[1]
# Where .venv lives (harness.PROJECT_ROOT, read here because meter runs where harness/ cannot be imported).
PROJECT_ROOT = Path(os.environ.get("BENCH_PROJECT_ROOT") or REPO_ROOT)


def get_budget_seconds(
    workspace: Path, budget_sec_override: float | None = None
) -> float:
    pinned = workspace / ".cpu_budget"
    if pinned.is_file():
        cap = float(pinned.read_text())
        return cap if budget_sec_override is None else min(cap, budget_sec_override)
    if budget_sec_override is not None:
        return float(budget_sec_override)

    config_path = REPO_ROOT / "config.toml"
    if not config_path.is_file():
        raise FileNotFoundError(f"Configuration file not found: {config_path}")
    with open(config_path, "rb") as f:
        data = tomllib.load(f)
    return float(data["conditions"]["training"]["meter_budget_core_seconds"])


def is_heuristics_workspace(workspace: Path) -> bool:
    # Check directory path parts
    for part in workspace.resolve().parts:
        if "heuristics" in part.lower():
            return True

    # Check .condition file
    cond_file = workspace / ".condition"
    if cond_file.is_file():
        if "heuristics" in cond_file.read_text().lower():
            return True

    # Check run.json
    run_file = workspace / "run.json"
    if run_file.is_file():
        try:
            d = json.loads(run_file.read_text())
            if str(d.get("condition", "")).lower() == "heuristics":
                return True
        except Exception:
            pass

    # Check TASK.md
    task_file = workspace / "TASK.md"
    if task_file.is_file():
        try:
            content = task_file.read_text()
            if (
                "## Condition Rules: Heuristics" in content
                or "Condition: heuristics" in content
            ):
                return True
        except Exception:
            pass

    return False


def read_prior_cpu_seconds(meter_file: Path) -> float:
    if not meter_file.is_file():
        return 0.0
    total = 0.0
    try:
        with open(meter_file) as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    record = json.loads(line)
                    total += float(record.get("cpu_seconds", 0.0))
                except Exception:
                    pass
    except Exception:
        pass
    return total


def run_cpu_left(workspace: Path) -> float | None:
    """CPU-core-seconds left of the whole run's budget (every process counts, and the runner kills the run when it is
    spent). Written by run_dev.py into .budget_status.json; None outside a developer run."""
    try:
        st = json.loads((workspace / ".budget_status.json").read_text())
        return max(0.0, float(st["cpu_cap_s"]) - float(st["cpu_used_s"]))
    except Exception:
        return None


def kill_process_group(pgid: int) -> None:
    try:
        os.killpg(pgid, signal.SIGTERM)
    except ProcessLookupError:
        return
    except Exception:
        pass

    # Brief grace period before SIGKILL
    t0 = time.time()
    while time.time() - t0 < 0.5:
        try:
            os.killpg(pgid, 0)
            time.sleep(0.02)
        except ProcessLookupError:
            return
        except Exception:
            break

    try:
        os.killpg(pgid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    except Exception:
        pass


def main() -> int:
    raw_argv = sys.argv[1:]
    pre_args = []
    cmd_args = []
    if "--" in raw_argv:
        idx = raw_argv.index("--")
        pre_args = raw_argv[:idx]
        cmd_args = raw_argv[idx + 1 :]
    else:
        pre_args = raw_argv

    parser = argparse.ArgumentParser(description="Metered Compute Runner")
    parser.add_argument("--workspace", required=True, help="Workspace directory")
    parser.add_argument(
        "--status", action="store_true", help="Print CPU meter status and exit"
    )
    overrides = parser.add_mutually_exclusive_group()
    overrides.add_argument(
        "--budget-seconds",
        type=float,
        default=None,
        help="Override CPU budget in seconds",
    )
    overrides.add_argument(
        "--budget-minutes",
        type=float,
        default=None,
        help="Override CPU budget in minutes",
    )
    parser.add_argument(
        "remaining_cmd",
        nargs=argparse.REMAINDER,
        help="Command to run (if not using --)",
    )

    parsed_args = parser.parse_args(pre_args)

    workspace = Path(parsed_args.workspace).resolve()
    if not workspace.exists():
        workspace.mkdir(parents=True, exist_ok=True)

    meter_file = workspace / "meter.jsonl"
    override = parsed_args.budget_seconds
    if parsed_args.budget_minutes is not None:
        override = parsed_args.budget_minutes * 60
    budget_s = get_budget_seconds(workspace, override)
    if not math.isfinite(budget_s) or budget_s < 0:
        parser.error("CPU budget must be finite and nonnegative")

    if parsed_args.status:
        prior_cpu_s = read_prior_cpu_seconds(meter_file)
        rem_s = max(0.0, budget_s - prior_cpu_s)
        print(f"Used: {prior_cpu_s:.2f}s, Left: {rem_s:.2f}s (Budget: {budget_s:.2f}s)")
        run_left = run_cpu_left(workspace)
        if run_left is not None:
            print(f"Whole run (everything you run counts): {run_left:.2f}s CPU left")
        return 0

    # In a heuristics workspace the meter refuses to run anything
    if is_heuristics_workspace(workspace):
        sys.stderr.write(
            "Error: Metered compute is forbidden in a heuristics workspace.\n"
        )
        return 1

    command = cmd_args if cmd_args else parsed_args.remaining_cmd
    if not command:
        sys.stderr.write("Error: No command specified to run under meter.\n")
        return 2

    if os.environ.get("BENCH_METER_WORKSPACE") == str(workspace):
        parser.error(
            "This workspace already meters the calling command and its children"
        )
    # Give simultaneous meter calls a consistent remaining allowance; commands may still use multiple cores.
    with (workspace / ".meter.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        return run_command(workspace, command, meter_file, budget_s)


def run_command(
    workspace: Path, command: list[str], meter_file: Path, budget_s: float
) -> int:
    prior_cpu_s = read_prior_cpu_seconds(meter_file)
    # Check if budget already exhausted
    if prior_cpu_s >= budget_s:
        sys.stderr.write(
            f"Error: Cumulative CPU budget exhausted ({prior_cpu_s:.2f}s >= {budget_s:.2f}s). Refusing to run.\n"
        )
        return 1

    remaining_budget_s = budget_s - prior_cpu_s
    run_left = run_cpu_left(workspace)
    if run_left is not None:
        remaining_budget_s = min(remaining_budget_s, run_left)

    # Setup environment with thread caps
    env = os.environ.copy()
    env["BENCH_METER_WORKSPACE"] = str(workspace)
    env["OMP_NUM_THREADS"] = "4"
    env["MKL_NUM_THREADS"] = "4"
    env["OPENBLAS_NUM_THREADS"] = "4"
    env["NUMEXPR_NUM_THREADS"] = "4"
    env["VECLIB_MAXIMUM_THREADS"] = "4"
    env["TORCH_NUM_THREADS"] = "4"

    start_wall = time.time()
    start_iso = datetime.now(UTC).astimezone().isoformat()

    # Determine command invocation format
    if len(command) == 1 and any(
        ch in command[0] for ch in [" ", "|", ">", "<", "&", ";"]
    ):
        proc_cmd = ["/bin/sh", "-c", command[0]]
    else:
        proc_cmd = list(command)

    # If first argument is a relative path (e.g. .venv/bin/python), resolve it if not in workspace
    if proc_cmd and not os.path.isabs(proc_cmd[0]) and "/" in proc_cmd[0]:
        cand = Path(proc_cmd[0])
        if not (workspace / cand).exists():
            if cand.exists():
                proc_cmd[0] = str(cand.resolve())
            elif (PROJECT_ROOT / cand).exists():
                proc_cmd[0] = str((PROJECT_ROOT / cand).resolve())

    usage_before = resource.getrusage(resource.RUSAGE_CHILDREN)
    proc = subprocess.Popen(
        proc_cmd,
        cwd=str(workspace),
        env=env,
        start_new_session=True,
    )
    pgid = proc.pid

    seen_proc_cpu: dict[tuple[int, float], float] = {}
    killed = False

    try:
        parent_proc = psutil.Process(proc.pid)
    except (psutil.NoSuchProcess, psutil.AccessDenied):
        parent_proc = None

    while proc.poll() is None:
        try:
            procs = [parent_proc] if parent_proc else []
            if parent_proc and parent_proc.is_running():
                try:
                    procs.extend(parent_proc.children(recursive=True))
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    pass

            for p in procs:
                if not p:
                    continue
                try:
                    k = (p.pid, p.create_time())
                    ct = p.cpu_times()
                    seen_proc_cpu[k] = ct.user + ct.system
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    pass

            current_cmd_cpu = sum(seen_proc_cpu.values())
            if current_cmd_cpu >= remaining_budget_s:
                killed = True
                kill_process_group(pgid)
                break
        except Exception:
            pass

        time.sleep(0.02)

    # Wait for process termination
    try:
        proc.wait(timeout=3)
    except subprocess.TimeoutExpired:
        kill_process_group(pgid)
        proc.wait()

    # One final sampling check
    if parent_proc:
        try:
            for p in [parent_proc] + parent_proc.children(recursive=True):
                try:
                    k = (p.pid, p.create_time())
                    ct = p.cpu_times()
                    seen_proc_cpu[k] = ct.user + ct.system
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    pass
        except Exception:
            pass

    end_wall = time.time()
    end_iso = datetime.now(UTC).astimezone().isoformat()
    usage_after = resource.getrusage(resource.RUSAGE_CHILDREN)
    reaped_cpu = (usage_after.ru_utime - usage_before.ru_utime) + (
        usage_after.ru_stime - usage_before.ru_stime
    )
    cmd_cpu_seconds = max(reaped_cpu, sum(seen_proc_cpu.values()))

    # Record log entry
    record = {
        "command": command if len(command) > 1 else command[0],
        "start": start_iso,
        "end": end_iso,
        "cpu_seconds": round(cmd_cpu_seconds, 4),
        "wall_seconds": round(end_wall - start_wall, 4),
        "exit_code": proc.returncode,
        "killed": killed,
    }

    with open(meter_file, "a") as f:
        f.write(json.dumps(record) + "\n")

    if killed:
        sys.stderr.write(
            f"Killed: CPU budget reached ({prior_cpu_s + cmd_cpu_seconds:.2f}s >= {budget_s:.2f}s)\n"
        )
        return 137

    return proc.returncode


if __name__ == "__main__":
    sys.exit(main())
