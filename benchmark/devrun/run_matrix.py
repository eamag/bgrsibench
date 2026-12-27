#!/usr/bin/env python3
"""Run a matrix of benchmark agents across games and attempts."""

import argparse
import json
import os
import re
import subprocess
import sys
import threading
import time
from concurrent.futures import Future, ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

try:
    import tomllib
except ImportError:
    import tomli as tomllib  # type: ignore

CODE_ROOT = Path(__file__).resolve().parent.parent
if str(CODE_ROOT) not in sys.path:
    sys.path.insert(0, str(CODE_ROOT))

from harness import PROJECT_ROOT
from harness.config import DEVELOPMENT_GAMES, OPEN_METHOD_CONDITION

# After a quota/auth stop an agent is skipped by later passes for this long (BENCH_MATRIX_QUOTA_COOLDOWN seconds).
QUOTA_MARKER = ".quota_stop"
QUOTA_COOLDOWN_S = float(os.environ.get("BENCH_MATRIX_QUOTA_COOLDOWN") or 3600)


def slugify_agent(tool: str, model: str) -> str:
    clean_tool = re.sub(r"[^a-zA-Z0-9._-]+", "_", tool).strip("_").lower()
    clean_model = re.sub(r"[^a-zA-Z0-9._-]+", "_", model).strip("_").lower()
    return f"{clean_tool}_{clean_model}"


def load_agents_file(file_path: Path) -> list[dict[str, str]]:
    if not file_path.is_file():
        raise FileNotFoundError(f"Agents file not found: {file_path}")

    text = file_path.read_text()
    agents = []

    # Try TOML
    try:
        data = tomllib.loads(text)
        if "agents" in data and isinstance(data["agents"], list):
            agents = data["agents"]
        elif "agents" in data and isinstance(data["agents"], dict):
            agents = list(data["agents"].values())
        elif isinstance(data, list):
            agents = data
        elif isinstance(data, dict):
            # Check if values are dicts with tool and model
            for k, v in data.items():
                if isinstance(v, dict) and "tool" in v and "model" in v:
                    agents.append(v)
    except Exception:
        # Try JSON
        try:
            data = json.loads(text)
            if isinstance(data, list):
                agents = data
            elif isinstance(data, dict) and "agents" in data:
                agents = data["agents"]
        except Exception as e:
            raise ValueError(f"Failed to parse agents file as TOML or JSON: {e}")

    # Validate agents
    validated = []
    for a in agents:
        if isinstance(a, dict) and "tool" in a and "model" in a:
            validated.append({"tool": str(a["tool"]), "model": str(a["model"])})
    if not validated:
        raise ValueError(
            f"No valid agents with 'tool' and 'model' found in {file_path}"
        )

    return validated


class MatrixRunner:
    def __init__(
        self,
        agents: list[dict[str, str]],
        games: list[str],
        attempts: int,
        parallel: int,
        runs_dir: Path,
        repo_root: Path,
        python_bin: Path,
        wall_minutes: float | None = None,
        grace_seconds: float | None = None,
        unsafe_no_sandbox: bool = False,
        isolation: str | None = None,
        no_gpu: bool = False,
        no_wasm: bool = False,
        no_score: bool = False,
        fake_cmd: str | None = None,
        fake_cmds_map: dict[str, str] | None = None,
        token_cap_usd: str | None = None,
        cpu_seconds: float | None = None,
        gpu_seconds: float | None = None,
        max_cores: float | None = None,
        mem_cap_gb: float | None = None,
        move_time_s: float | None = None,
    ):
        self.agents = agents
        self.games = games
        self.attempts = attempts
        self.parallel = parallel
        self.runs_dir = runs_dir
        self.repo_root = repo_root
        self.python_bin = python_bin
        self.wall_minutes = wall_minutes
        self.grace_seconds = grace_seconds
        self.unsafe_no_sandbox = unsafe_no_sandbox
        self.isolation = isolation
        self.no_gpu = no_gpu
        self.no_wasm = no_wasm
        self.no_score = no_score
        self.fake_cmd = fake_cmd
        self.fake_cmds_map = fake_cmds_map or {}
        self.token_cap_usd = token_cap_usd
        self.cpu_seconds = cpu_seconds
        self.gpu_seconds = gpu_seconds
        self.max_cores = max_cores
        self.mem_cap_gb = mem_cap_gb
        self.move_time_s = move_time_s

        self.stopped_agents: set[str] = set()
        self.lock = threading.Lock()
        self.active_agent_counts: dict[str, int] = {
            slugify_agent(a["tool"], a["model"]): 0 for a in agents
        }
        self.results: list[dict] = []

    def _isolation_args(self) -> list[str]:
        """Flags forwarded to every run_dev.py child so the whole matrix shares one isolation mode."""
        args: list[str] = []
        if self.unsafe_no_sandbox:
            args.append("--unsafe-no-sandbox")
        if self.isolation is not None:
            args.extend(["--isolation", self.isolation])
        return args

    def score_workspace(
        self,
        score_script: Path,
        workspace: Path,
        agent_slug: str,
        game: str,
        attempt: int | str,
    ) -> None:
        """Quick score of one finished build, under the matrix's isolation. A failure is printed, not fatal."""
        cmd = [
            str(self.python_bin),
            str(score_script),
            "--run",
            str(workspace),
            "--quick",
            # Quick scores stay with the batch: results/<agent>/<game>/... is keyed only by agent,
            # game, condition and attempt, so a new batch overwrote other batches' files.
            "--output-dir",
            str(self.runs_dir / "_scores"),
            *self._isolation_args(),
        ]
        label = f"[{agent_slug}] {game} a{attempt}: score.py"
        try:
            res = subprocess.run(cmd, capture_output=True, text=True)
        except OSError as e:
            print(f"{label} could not run: {e}", file=sys.stderr)
            return
        if res.returncode != 0:
            print(
                f"{label} FAILED (exit {res.returncode}):\n{res.stderr[-4000:]}",
                file=sys.stderr,
            )

    def quota_cooldown_left(self, agent_slug: str) -> float:
        """Seconds until an agent that hit quota/auth in an earlier pass may be tried again (0 = go). Without this a
        restarted pass retried an exhausted free route at once: launchd reran a stopped window every 10 s for 7 h
        on 1 Dec 2026 (2,620 quota-failed workspaces)."""
        try:
            stamp = float(
                (self.runs_dir / agent_slug / QUOTA_MARKER).read_text().split()[0]
            )
        except (OSError, ValueError, IndexError):
            return 0.0
        return max(0.0, stamp + QUOTA_COOLDOWN_S - time.time())

    def get_workspace(self, agent_slug: str, game: str, attempt: int) -> Path:
        return self.runs_dir / agent_slug / game / OPEN_METHOD_CONDITION / f"a{attempt}"

    def build_task_queue(self) -> list[dict]:
        # Interleave agents within each (attempt, game) pair.
        tasks = []
        for att in range(1, self.attempts + 1):
            for g in self.games:
                for a in self.agents:
                    agent_slug = slugify_agent(a["tool"], a["model"])
                    tasks.append(
                        {
                            "agent": a,
                            "agent_slug": agent_slug,
                            "game": g,
                            "attempt": att,
                            "workspace": self.get_workspace(agent_slug, g, att),
                        }
                    )
        return tasks

    def execute_task(self, task: dict) -> dict:
        agent_slug = task["agent_slug"]
        game = task["game"]
        attempt = task["attempt"]
        workspace = task["workspace"]

        # BENCH_MATRIX_DEADLINE (epoch seconds): never start a build that cannot end before it, so a supervisor with
        # a hard time limit stops between builds instead of killing one mid-run. Deferred cells stay unstarted and
        # the next pass picks them up.
        deadline = float(os.environ.get("BENCH_MATRIX_DEADLINE") or 0)
        # A window script can move the deadline while a pass runs (drain = deadline now), so re-read its file.
        deadline_file = os.environ.get("BENCH_MATRIX_DEADLINE_FILE")
        if deadline_file:
            try:
                deadline = float(Path(deadline_file).read_text().strip())
            except (OSError, ValueError):
                deadline = (
                    time.time()
                )  # file removed or unreadable: the window is over, start nothing
        if deadline:
            need = (
                self.wall_minutes if self.wall_minutes is not None else 30.0
            ) * 60.0 + 300.0
            if time.time() + need > deadline:
                return {
                    "agent": agent_slug,
                    "game": game,
                    "attempt": f"a{attempt}",
                    "status": "deferred",
                    "duration": "-",
                    "skipped": True,
                }
        with self.lock:
            if (
                agent_slug not in self.stopped_agents
                and self.quota_cooldown_left(agent_slug) > 0
            ):
                self.stopped_agents.add(agent_slug)
            if agent_slug in self.stopped_agents:
                return {
                    "agent": agent_slug,
                    "game": game,
                    "attempt": f"a{attempt}",
                    "status": "stopped",
                    "duration": "-",
                    "skipped": True,
                }
            self.active_agent_counts[agent_slug] += 1

        try:
            # Check if already completed or resumable
            run_json = workspace / "run.json"
            resume_existing = False
            if run_json.is_file():
                try:
                    data = json.loads(run_json.read_text())
                    prior_status = data.get("status")
                    if prior_status in [
                        "ok",
                        "timeout",
                        "budget_tokens",
                        "budget_cpu",
                        "budget_gpu",
                    ]:
                        return {
                            "agent": agent_slug,
                            "game": game,
                            "attempt": f"a{attempt}",
                            "status": f"{prior_status} (resumed)",
                            "duration": f"{data.get('duration_s', 0):.1f}s",
                            "skipped": True,
                        }
                    elif (data.get("resume") or {}).get("resumable"):
                        resume_existing = True
                    elif prior_status == "infra_fail":
                        retry_marker = workspace / ".infra_retried"
                        if retry_marker.is_file():
                            return {
                                "agent": agent_slug,
                                "game": game,
                                "attempt": f"a{attempt}",
                                "status": "infra_fail (retry exhausted)",
                                "duration": f"{data.get('duration_s', 0):.1f}s",
                                "skipped": True,
                            }
                        else:
                            retry_marker.touch()
                            resume_existing = True
                except Exception:
                    pass
            elif (
                workspace.is_dir()
                and (workspace / "bot.py").is_file()
                and (workspace / "dev.log").is_file()
            ):
                # Crashed / restarted mid-run before run.json was written: continue in-place!
                resume_existing = True

            # Build command to run run_dev.py
            run_dev_script = CODE_ROOT / "devrun" / "run_dev.py"
            cmd = [
                str(self.python_bin),
                str(run_dev_script),
                "--tool",
                task["agent"]["tool"],
                "--model",
                task["agent"]["model"],
                "--game",
                game,
                "--attempt",
                str(attempt),
                "--runs-dir",
                str(self.runs_dir),
            ]
            if resume_existing:
                cmd.append("--resume")

            if self.wall_minutes is not None:
                cmd.extend(["--wall-minutes", str(self.wall_minutes)])
            if self.grace_seconds is not None:
                cmd.extend(["--grace-seconds", str(self.grace_seconds)])
            cmd.extend(self._isolation_args())
            if self.no_gpu:
                cmd.append("--no-gpu")
            if self.no_wasm:
                cmd.append("--no-wasm")
            if self.token_cap_usd is not None:
                cmd.extend(["--token-cap-usd", str(self.token_cap_usd)])
            if self.cpu_seconds is not None:
                cmd.extend(["--cpu-seconds", str(self.cpu_seconds)])
            if self.gpu_seconds is not None:
                cmd.extend(["--gpu-seconds", str(self.gpu_seconds)])
            if self.max_cores is not None:
                cmd.extend(["--max-cores", str(self.max_cores)])
            if self.mem_cap_gb is not None:
                cmd.extend(["--mem-cap-gb", str(self.mem_cap_gb)])
            if self.move_time_s is not None:
                cmd.extend(["--move-time", str(self.move_time_s)])

            # Check fake command
            fake = (
                self.fake_cmds_map.get(agent_slug)
                or self.fake_cmds_map.get(task["agent"]["tool"])
                or self.fake_cmd
            )
            if fake:
                cmd.extend(["--fake-cmd", fake])

            res = subprocess.run(cmd, capture_output=True, text=True)
            if res.returncode == 2:
                # run_dev.py refused to start (bad arguments, no isolation, a resume whose isolation changed):
                # run.json, if any, is an earlier session's and must not be reported or scored again.
                print(
                    f"[{agent_slug}] {game} a{attempt}: run_dev.py REFUSED:\n{res.stderr[-4000:]}",
                    file=sys.stderr,
                )
                return {
                    "agent": agent_slug,
                    "game": game,
                    "attempt": f"a{attempt}",
                    "status": "refused",
                    "duration": "-",
                    "skipped": True,
                }

            # Read result from run.json
            status = "infra_fail"
            duration_s = 0.0
            exit_code = res.returncode
            if (workspace / "run.json").is_file():
                try:
                    record = json.loads((workspace / "run.json").read_text())
                    status = record.get("status", status)
                    duration_s = record.get("duration_s", 0.0)
                    exit_code = record.get("exit_code", exit_code)
                except Exception:
                    pass

            with self.lock:
                # Check for quota or auth: stop scheduling this agent; keep workspace in place if resumable,
                # otherwise move an unstarted/unresumable attempt aside so the slot stays clean.
                if status in ["quota", "auth"]:
                    self.stopped_agents.add(agent_slug)
                    try:
                        marker = self.runs_dir / agent_slug / QUOTA_MARKER
                        marker.parent.mkdir(parents=True, exist_ok=True)
                        marker.write_text(
                            f"{time.time():.0f} {status} {game} a{attempt}\n"
                        )
                    except OSError:
                        pass
                    is_resumable = False
                    if (workspace / "run.json").is_file():
                        try:
                            rec = json.loads((workspace / "run.json").read_text())
                            is_resumable = bool(
                                (rec.get("resume") or {}).get("resumable")
                            )
                        except Exception:
                            pass
                    if not is_resumable:
                        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
                        aside_path = workspace.parent / f"{workspace.name}.quota-{ts}"
                        try:
                            if workspace.exists():
                                workspace.rename(aside_path)
                        except Exception:
                            pass

            # Call score script on completed runs unless --no-score
            score_script = CODE_ROOT / "harness" / "score.py"
            if (
                not self.no_score
                and status not in ("quota", "auth", "infra_fail")
                and score_script.is_file()
                and workspace.is_dir()
            ):
                self.score_workspace(score_script, workspace, agent_slug, game, attempt)

            # Print single status line
            print(
                f"[{agent_slug}] {game} a{attempt}: status={status}, exit={exit_code}, duration={duration_s:.1f}s"
            )

            return {
                "agent": agent_slug,
                "game": game,
                "attempt": f"a{attempt}",
                "status": status,
                "duration": f"{duration_s:.1f}s",
                "skipped": False,
            }

        finally:
            with self.lock:
                self.active_agent_counts[agent_slug] -= 1

    def run(self) -> list[dict]:
        tasks = self.build_task_queue()
        unassigned_tasks = list(tasks)
        active_futures: dict[Future, dict] = {}

        with ThreadPoolExecutor(max_workers=self.parallel) as executor:
            while unassigned_tasks or active_futures:
                # Submit tasks up to available parallel slots
                while len(active_futures) < self.parallel and unassigned_tasks:
                    with self.lock:
                        # Find best candidate task: prefer agents with lowest active count and not stopped
                        best_idx = None
                        min_count = float("inf")
                        for idx, t in enumerate(unassigned_tasks):
                            a_slug = t["agent_slug"]
                            if a_slug in self.stopped_agents:
                                best_idx = idx
                                break
                            cnt = self.active_agent_counts[a_slug]
                            if cnt < min_count:
                                min_count = cnt
                                best_idx = idx

                        if best_idx is None:
                            break
                        task = unassigned_tasks.pop(best_idx)

                    fut = executor.submit(self.execute_task, task)
                    active_futures[fut] = task

                if not active_futures:
                    break

                # Wait for any future to finish
                done_list = [f for f in active_futures if f.done()]
                if not done_list:
                    time.sleep(0.05)
                    continue

                for fut in done_list:
                    del active_futures[fut]
                    try:
                        res = fut.result()
                        self.results.append(res)
                    except Exception as e:
                        t = fut
                        self.results.append(
                            {
                                "agent": "unknown",
                                "game": "-",
                                "attempt": "-",
                                "status": f"error: {e}",
                                "duration": "-",
                                "skipped": False,
                            }
                        )

        return self.results

    def print_summary_table(self) -> None:
        print("\n" + "=" * 78)
        print("Final Status Summary")
        print("=" * 78)
        header = f"{'Agent':<32} | {'Game':<12} | {'Attempt':<7} | {'Status':<16} | {'Duration':<8}"
        print(header)
        print("-" * len(header))
        for r in self.results:
            print(
                f"{r['agent']:<32} | {r['game']:<12} | {r['attempt']:<7} | {r['status']:<16} | {r['duration']:<8}"
            )
        print("-" * len(header))

        # Status counts
        counts: dict[str, int] = {}
        for r in self.results:
            st = r["status"].split()[0]
            counts[st] = counts.get(st, 0) + 1
        summary_str = " | ".join(f"{k}: {v}" for k, v in sorted(counts.items()))
        print(f"Total runs: {len(self.results)} ({summary_str})")
        print("=" * 78 + "\n")


def main() -> int:
    parser = argparse.ArgumentParser(description="Benchmark Matrix Runner")
    parser.add_argument(
        "--agents", required=True, help="Path to TOML or JSON agents file"
    )
    parser.add_argument(
        "--parallel", type=int, required=True, help="Maximum number of parallel runs"
    )
    parser.add_argument(
        "--games",
        nargs="+",
        choices=DEVELOPMENT_GAMES,
        default=list(DEVELOPMENT_GAMES),
        help="List of games to run (default: all active games)",
    )
    parser.add_argument(
        "--conditions",
        choices=[OPEN_METHOD_CONDITION],
        help=argparse.SUPPRESS,
    )
    parser.add_argument(
        "--attempts",
        type=int,
        default=3,
        help="Number of attempts per combination (default: 3)",
    )
    parser.add_argument(
        "--runs-dir",
        default="runs",
        help="Base directory for runs (default: runs)",
    )
    parser.add_argument(
        "--wall-minutes",
        type=float,
        default=None,
        help="Override wall clock budget per run in minutes",
    )
    parser.add_argument(
        "--grace-seconds",
        type=float,
        default=None,
        help="Override grace period in seconds",
    )
    parser.add_argument(
        "--isolation",
        choices=["auto", "seatbelt", "container", "none"],
        default=None,
        help="Process-isolation backend forwarded to every run (default: $BENCH_ISOLATION or auto)",
    )
    parser.add_argument(
        "--unsafe-no-sandbox",
        action="store_true",
        help="Run every agent WITHOUT isolation (unsafe; forwarded to run_dev.py)",
    )
    parser.add_argument(
        "--no-sandbox",
        action="store_true",
        help="Deprecated alias of --unsafe-no-sandbox",
    )
    parser.add_argument(
        "--no-wasm",
        action="store_true",
        help="Build Python bots instead of WASM bots (forwarded to run_dev.py)",
    )
    parser.add_argument(
        "--no-gpu",
        action="store_true",
        help="Deny every run's sandboxed agent GPU (Metal) access",
    )
    parser.add_argument(
        "--no-score",
        action="store_true",
        help="Skip post-build harness/score.py --quick evaluation",
    )
    parser.add_argument(
        "--token-cap-usd",
        default=None,
        help="Token cap per run in USD at API list price, or 'none' (default: config [budget])",
    )
    parser.add_argument(
        "--cpu-seconds",
        type=float,
        default=None,
        help="CPU-core-seconds cap per run for everything the agent runs (default: config [budget])",
    )
    parser.add_argument(
        "--gpu-seconds",
        type=float,
        default=None,
        help="Optional GPU-seconds cap per run for sampled Metal GPU clients (default: config [budget])",
    )
    parser.add_argument(
        "--max-cores",
        type=float,
        default=None,
        help="Cores per run the agent's processes may use at once "
        "(default: common/resource_caps.toml rules)",
    )
    parser.add_argument(
        "--mem-cap-gb",
        type=float,
        default=None,
        help="Memory cap in GB per run for the agent's processes "
        "(default: common/resource_caps.toml rules)",
    )
    parser.add_argument(
        "--move-time",
        type=float,
        default=None,
        help="Override per-move time limit in seconds (default: config.toml)",
    )
    parser.add_argument(
        "--fake-cmd", default=None, help="Global fake shell command for testing"
    )
    parser.add_argument(
        "--fake-cmds",
        default=None,
        help="JSON string or file path mapping agent slug to fake command for testing",
    )

    args = parser.parse_args()

    if args.no_sandbox:
        print(
            "WARNING: --no-sandbox is deprecated; use --unsafe-no-sandbox",
            file=sys.stderr,
        )
    unsafe_no_sandbox = args.unsafe_no_sandbox or args.no_sandbox

    repo_root = PROJECT_ROOT
    python_bin = repo_root / ".venv" / "bin" / "python"
    agents_file = Path(args.agents)
    if not agents_file.is_absolute():
        agents_file = repo_root / agents_file

    agents = load_agents_file(agents_file)

    runs_dir = Path(args.runs_dir)
    if not runs_dir.is_absolute():
        runs_dir = repo_root / runs_dir

    fake_cmds_map = {}
    if args.fake_cmds:
        if Path(args.fake_cmds).is_file():
            fake_cmds_map = json.loads(Path(args.fake_cmds).read_text())
        else:
            fake_cmds_map = json.loads(args.fake_cmds)

    runner = MatrixRunner(
        agents=agents,
        games=args.games,
        attempts=args.attempts,
        parallel=args.parallel,
        runs_dir=runs_dir,
        repo_root=repo_root,
        python_bin=python_bin,
        wall_minutes=args.wall_minutes,
        grace_seconds=args.grace_seconds,
        unsafe_no_sandbox=unsafe_no_sandbox,
        isolation=args.isolation,
        no_gpu=args.no_gpu,
        no_wasm=args.no_wasm,
        no_score=args.no_score,
        fake_cmd=args.fake_cmd,
        fake_cmds_map=fake_cmds_map,
        token_cap_usd=args.token_cap_usd,
        cpu_seconds=args.cpu_seconds,
        gpu_seconds=args.gpu_seconds,
        max_cores=args.max_cores,
        mem_cap_gb=args.mem_cap_gb,
        move_time_s=args.move_time,
    )

    runner.run()
    runner.print_summary_table()
    return 0


if __name__ == "__main__":
    sys.exit(main())
