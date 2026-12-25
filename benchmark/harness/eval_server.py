#!/usr/bin/env python3
"""Workspace practice matches for benchmark runs.

The runner starts this service on a Unix socket in the workspace. Practice
matches use the league referee and accept two bot directories from that
workspace; spar_league plays a round robin over several workspace bots.
The old baseline protocol is available for operator reproductions
when the server is explicitly started with --legacy-ladder.
"""

from __future__ import annotations

import argparse
import itertools
import json
import os
import resource
import signal
import socket
import sys
import threading
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from harness.config import (
    GAME_INFO,
    get_game_limits,
    get_harness_config,
    load_config,
)
from harness.engine import referee_for, run_match

eval_lock = threading.Lock()


def workspace_bot(workspace: Path, name: object) -> str:
    """Resolve a relative bot directory, including '.' for the submission."""
    if not isinstance(name, str) or not name or Path(name).is_absolute():
        raise ValueError("Expected a bot directory relative to the workspace.")
    if name.startswith("baseline:"):
        raise ValueError("Each side needs a workspace directory containing bot.py.")
    directory = (workspace / name).resolve()
    if not directory.is_relative_to(workspace):
        raise ValueError(f"Bot directory must be inside the workspace: {name}")
    bot_file = (directory / "bot.py").resolve()
    if not bot_file.is_relative_to(directory) or not bot_file.is_file():
        raise ValueError(f"Expected bot.py inside {name}")
    return str(directory)


def practice_match(
    req: dict, workspace: Path, game: str, move_time_s: float | None = None
) -> dict:
    if req.get("command") != "spar" or set(req) - {
        "command",
        "a",
        "b",
        "games",
        "workers",
        "seed",
    }:
        return {
            "status": "error",
            "message": "Use spar with two workspace bot directories.",
        }

    try:
        spec_a = workspace_bot(workspace, req.get("a"))
        spec_b = workspace_bot(workspace, req.get("b"))
        cfg = load_config()
        limits = {**get_game_limits(game, cfg), "practice_workspace": str(workspace)}
        if move_time_s is not None:
            limits["move_time_s"] = float(move_time_s)
        max_games = int(limits["games_local"])
        games = req.get("games", 2)
        seed = req.get("seed", 1)
        workers = req.get("workers", 1)
        if type(games) is not int or not 1 <= games <= max_games:
            raise ValueError(f"Games must be an integer from 1 to {max_games}.")
        if type(seed) is not int or not 0 <= seed < 2**63:
            raise ValueError("Seed must be a non-negative 63-bit integer.")
        if type(workers) is not int or workers < 1:
            raise ValueError("Workers must be a positive integer.")
        worker_cap = int(
            os.environ.get("BENCH_EVAL_MAX_WORKERS")
            or get_harness_config(cfg).get("workers", 1)
        )
        workers = min(workers, max(1, worker_cap), games)
    except (ValueError, OSError, RuntimeError) as e:
        return {"status": "error", "message": str(e)}

    if not eval_lock.acquire(blocking=False):
        return {
            "status": "busy",
            "message": "A practice match is already running in this workspace.",
        }
    try:
        match = run_match(
            game,
            spec_a,
            spec_b,
            games,
            seed=seed,
            workers=workers,
            limits=limits,
            early_stop=False,
        )
        return {
            "status": "ok",
            "seed": seed,
            "referee": referee_for(game),
            "summary": match.summary(),
            "failure_examples": {"a": match.failures_a[:3], "b": match.failures_b[:3]},
        }
    except Exception as e:
        return {"status": "error", "message": f"Practice match failed: {e}"}
    finally:
        eval_lock.release()


def read_budget_left(bound_workspace: Path) -> dict | None:
    """Remaining run budget from the runner's files in the workspace.

    run_dev.py writes .start / .budget once and updates .budget_status.json about once a second (that is
    what time_left.sh prints inside the sandbox). The eval server runs outside the sandbox, like the
    runner, so it may read them; the agent inside the sandbox cannot."""
    try:
        start = float((bound_workspace / ".start").read_text().strip())
        budget = float((bound_workspace / ".budget").read_text().strip())
    except Exception:
        return None
    out: dict[str, float] = {
        "wall_seconds_budget": budget,
        "wall_seconds_left": max(0.0, budget - (time.time() - start)),
    }
    try:
        st = json.loads((bound_workspace / ".budget_status.json").read_text())
        cap, used = st.get("cpu_cap_s"), st.get("cpu_used_s")
        if cap is not None and used is not None:
            out["cpu_core_seconds_cap"] = float(cap)
            out["cpu_core_seconds_left"] = max(0.0, float(cap) - float(used))
    except Exception:
        pass
    return out


# A league stops on the next pair when either budget has this little left, so it can
# return its partial table cleanly instead of being killed by the runner mid-game.
LEAGUE_BUDGET_MARGIN_S = 10.0


def _child_cpu_seconds() -> float:
    """CPU used by this server's reaped children (match workers / bot hosts / referee)."""
    r = resource.getrusage(resource.RUSAGE_CHILDREN)
    return r.ru_utime + r.ru_stime


def _budget_allows_more(bound_workspace: Path) -> tuple[bool, dict | None]:
    budget = read_budget_left(bound_workspace)
    if budget is None:
        return True, None
    for key in ("cpu_core_seconds_left", "wall_seconds_left"):
        left = budget.get(key)
        if left is not None and left <= LEAGUE_BUDGET_MARGIN_S:
            return False, budget
    return True, budget


def league_match(
    req: dict, workspace: Path, game: str, move_time_s: float | None = None
) -> dict:
    """Round robin over workspace bot directories, using the same limits as a practice match.

    One request holds the eval lock for the whole league; every pair uses run_match with
    the league referee, seat alternation and early_stop=False. The runner's budget files
    are checked between pairs: when spent we skip the rest and return a partial table.
    """
    allowed = {"command", "bots", "games", "seed", "workers"}
    if req.get("command") != "spar_league" or set(req) - allowed:
        return {
            "status": "error",
            "message": "Use spar_league with a list of workspace bot directories.",
        }

    names = req.get("bots")
    if (
        not isinstance(names, list)
        or not 2 <= len(names) <= 16
        or not all(isinstance(n, str) for n in names)
    ):
        return {
            "status": "error",
            "message": "Provide between 2 and 16 bot directory names.",
        }
    if len(set(names)) != len(names):
        return {
            "status": "error",
            "message": "Bot directories must be distinct (no duplicate entries).",
        }
    try:
        specs = [workspace_bot(workspace, n) for n in names]
        cfg = load_config()
        limits = {**get_game_limits(game, cfg), "practice_workspace": str(workspace)}
        if move_time_s is not None:
            limits["move_time_s"] = float(move_time_s)
        max_games = int(limits["games_local"])
        games, seed, workers = (
            req.get("games", 2),
            req.get("seed", 1),
            req.get("workers", 1),
        )
        if type(games) is not int or not 1 <= games <= max_games:
            raise ValueError(
                f"Games per pair must be an integer from 1 to {max_games}."
            )
        if type(seed) is not int or not 0 <= seed < 2**63 - 100:
            raise ValueError(
                "Seed must be a non-negative 63-bit integer with room for pair offsets."
            )
        if type(workers) is not int or workers < 1:
            raise ValueError("Workers must be a positive integer.")
        worker_cap = int(
            os.environ.get("BENCH_EVAL_MAX_WORKERS")
            or get_harness_config(cfg).get("workers", 1)
        )
        core_cap = int(os.environ.get("BENCH_MAX_CORES") or 0)
        workers = min(workers, max(1, worker_cap), games)
        if core_cap > 0:
            workers = min(workers, max(1, core_cap))
    except (ValueError, OSError, RuntimeError) as e:
        return {"status": "error", "message": str(e)}

    if not eval_lock.acquire(blocking=False):
        return {
            "status": "busy",
            "message": "A practice match or league is already running in this workspace.",
        }
    try:
        pairs: list[dict] = []
        skipped: list[dict] = []
        cpu0, wall0 = _child_cpu_seconds(), time.time()
        more, budget = _budget_allows_more(workspace)
        for k, (i, j) in enumerate(itertools.combinations(range(len(names)), 2)):
            pair = {
                "a": names[i],
                "b": names[j],
                "a_index": i,
                "b_index": j,
                "seed": seed + k,
            }
            if not more:
                skipped.append({**pair, "reason": "budget"})
                continue
            try:
                match = run_match(
                    game,
                    specs[i],
                    specs[j],
                    games,
                    seed=seed + k,
                    workers=workers,
                    limits=limits,
                    early_stop=False,
                )
            except Exception as e:
                skipped.append({**pair, "reason": f"error: {e}"})
                continue
            pairs.append(
                {
                    **pair,
                    "summary": match.summary(),
                    "failure_examples": {
                        "a": match.failures_a[:3],
                        "b": match.failures_b[:3],
                    },
                }
            )
            more, budget = _budget_allows_more(workspace)
        budget_exhausted = any(s["reason"] == "budget" for s in skipped)
        return {
            "status": "ok",
            "game": game,
            "referee": referee_for(game),
            "bots": names,
            "games_per_pair": games,
            "seed": seed,
            "workers": workers,
            "pairs": pairs,
            "skipped_pairs": skipped,
            "budget_exhausted": budget_exhausted,
            "budget": budget,
            "cpu_core_seconds": round(_child_cpu_seconds() - cpu0, 3),
            "wall_seconds": round(time.time() - wall0, 3),
        }
    finally:
        eval_lock.release()


def parse_args():
    parser = argparse.ArgumentParser(description="Benchmark practice match server")
    parser.add_argument("--socket", required=True, help="Path to Unix domain socket")
    parser.add_argument(
        "--workspace", required=True, help="Bound workspace directory for this run"
    )
    parser.add_argument(
        "--game",
        required=True,
        choices=list(GAME_INFO.keys()),
        help="Bound game for this run",
    )
    parser.add_argument(
        "--legacy-ladder",
        action="store_true",
        help="Serve the historical baseline protocol",
    )
    parser.add_argument(
        "--move-time",
        type=float,
        default=None,
        help="Override move_time_s limit in seconds (default: config.toml)",
    )
    return parser.parse_args()


def handle_client(
    conn: socket.socket,
    bound_workspace: Path,
    bound_game: str,
    legacy_ladder: bool,
    move_time_s: float | None = None,
):
    if legacy_ladder:
        from harness.baselines import (
            PUBLIC_BASELINES,
            stronger_public_baselines_enabled,
        )
        from harness.feedback import saturation_warning

    try:
        f = conn.makefile("r", encoding="utf-8")
        out_f = conn.makefile("w", encoding="utf-8")

        for line in f:
            line = line.strip()
            if not line:
                continue

            try:
                req = json.loads(line)
                if not isinstance(req, dict):
                    raise ValueError("Expected a JSON object")
            except Exception as e:
                out_f.write(
                    json.dumps({"status": "error", "message": f"Invalid JSON: {e}"})
                    + "\n"
                )
                out_f.flush()
                continue

            cmd = req.get("command")
            if cmd == "ping":
                out_f.write(json.dumps({"status": "ok", "message": "pong"}) + "\n")
                out_f.flush()
                continue

            if not legacy_ladder:
                if cmd == "spar_league":
                    response = league_match(
                        req, bound_workspace, bound_game, move_time_s=move_time_s
                    )
                else:
                    response = practice_match(
                        req, bound_workspace, bound_game, move_time_s=move_time_s
                    )
                out_f.write(json.dumps(response) + "\n")
                out_f.flush()
                continue

            if cmd == "shutdown":
                out_f.write(
                    json.dumps({"status": "ok", "message": "shutting down"}) + "\n"
                )
                out_f.flush()
                conn.close()
                sys.exit(0)

            if cmd != "eval":
                out_f.write(
                    json.dumps(
                        {"status": "error", "message": f"Unknown command: {cmd}"}
                    )
                    + "\n"
                )
                out_f.flush()
                continue

            # Validate submission
            sub_raw = req.get("submission")
            if not sub_raw:
                out_f.write(
                    json.dumps(
                        {"status": "error", "message": "Missing submission directory"}
                    )
                    + "\n"
                )
                out_f.flush()
                continue

            sub_path = Path(sub_raw).resolve()
            if sub_path != bound_workspace:
                out_f.write(
                    json.dumps(
                        {
                            "status": "error",
                            "message": f"Refused: submission '{sub_path}' does not match bound workspace '{bound_workspace}'",
                        }
                    )
                    + "\n"
                )
                out_f.flush()
                continue

            # Validate game
            req_game = req.get("game", bound_game)
            if req_game != bound_game:
                out_f.write(
                    json.dumps(
                        {
                            "status": "error",
                            "message": f"Refused: game '{req_game}' does not match bound game '{bound_game}'",
                        }
                    )
                    + "\n"
                )
                out_f.flush()
                continue

            # Configuration & limits
            cfg = load_config()
            limits = get_game_limits(bound_game, cfg)
            if move_time_s is not None:
                limits["move_time_s"] = float(move_time_s)
            harness_cfg = get_harness_config(cfg)
            max_games = int(limits["games_local"])

            req_games = req.get("games")
            if req_games is not None and int(req_games) > max_games:
                out_f.write(
                    json.dumps(
                        {
                            "status": "error",
                            "message": f"Refused: requested game count {req_games} exceeds configured limit of {max_games}",
                        }
                    )
                    + "\n"
                )
                out_f.flush()
                continue

            games_count = max_games if req_games is None else int(req_games)
            req_workers = req.get("workers", 0)
            workers = req_workers if req_workers > 0 else harness_cfg.get("workers", 6)
            cap_workers = int(
                os.environ.get("BENCH_EVAL_MAX_WORKERS") or 0
            )  # run_dev's core cap (common/resources.py)
            if cap_workers > 0:
                workers = min(int(workers), cap_workers)
            seed = req.get("seed", 42)

            # Validate baselines: ONLY public baselines allowed
            req_baselines = req.get("baselines")
            allowed_public = PUBLIC_BASELINES[bound_game]
            if req_baselines is not None:
                for b in req_baselines:
                    if b not in allowed_public:
                        out_f.write(
                            json.dumps(
                                {
                                    "status": "error",
                                    "message": f"Refused: baseline '{b}' is not a permitted public baseline for {bound_game}",
                                }
                            )
                            + "\n"
                        )
                        out_f.flush()
                        return
                baselines_to_run = req_baselines
            else:
                baselines_to_run = allowed_public

            # Acquire lock: one evaluation at a time
            acquired = eval_lock.acquire(blocking=False)
            if not acquired:
                out_f.write(
                    json.dumps(
                        {
                            "status": "busy",
                            "message": "Refused: an evaluation is already in progress for this workspace",
                        }
                    )
                    + "\n"
                )
                out_f.flush()
                continue

            try:
                is_imperfect = (
                    GAME_INFO.get(bound_game, {}).get("information") == "imperfect"
                )

                # Send start event. The budget object tells the agent what the runner still has left,
                # when the runner's files are present; saturation warnings follow on each baseline_done event.
                out_f.write(
                    json.dumps(
                        {
                            "event": "start",
                            "submission": str(bound_workspace),
                            "game": bound_game,
                            "games_count": games_count,
                            "workers": workers,
                            "baselines": baselines_to_run,
                            "is_imperfect": is_imperfect,
                            "referee": referee_for(bound_game),
                            "stronger_public_baselines": stronger_public_baselines_enabled(
                                cfg
                            ),
                            "budget": read_budget_left(bound_workspace),
                        }
                    )
                    + "\n"
                )
                out_f.flush()

                results = []
                for bname in baselines_to_run:
                    out_f.write(
                        json.dumps(
                            {
                                "event": "baseline_start",
                                "baseline": bname,
                                "games_count": games_count,
                            }
                        )
                        + "\n"
                    )
                    out_f.flush()

                    spec_b = f"baseline:{bname}"
                    res = run_match(
                        game_name=bound_game,
                        spec_a=str(bound_workspace),
                        spec_b=spec_b,
                        games=games_count,
                        seed=seed,
                        workers=workers,
                        limits=limits,
                    )
                    summary = res.summary()
                    results.append((bname, summary))

                    out_f.write(
                        json.dumps(
                            {
                                "event": "baseline_done",
                                "baseline": bname,
                                "summary": summary,
                                "saturation_warning": saturation_warning(
                                    bname, summary
                                ),
                                "failure_examples": [
                                    {
                                        k: str(f.get(k, ""))[-2000:]
                                        for k in (
                                            "failure_type",
                                            "details",
                                            "traceback",
                                        )
                                    }
                                    for f in res.failures_a[:3]
                                ],
                            }
                        )
                        + "\n"
                    )
                    out_f.flush()

                warnings = [
                    w
                    for w in (saturation_warning(b, s) for b, s in results)
                    if w is not None
                ]
                out_f.write(
                    json.dumps(
                        {
                            "event": "done",
                            "status": "ok",
                            "results": results,
                            "warnings": warnings,
                            "budget": read_budget_left(bound_workspace),
                        }
                    )
                    + "\n"
                )
                out_f.flush()
            finally:
                eval_lock.release()

    except (BrokenPipeError, ConnectionResetError):
        pass
    finally:
        try:
            conn.close()
        except Exception:
            pass


def main():
    args = parse_args()
    sock_path = Path(args.socket).resolve()
    bound_workspace = Path(args.workspace).resolve()
    bound_game = args.game

    if sock_path.exists():
        try:
            sock_path.unlink()
        except OSError:
            pass

    sock_path.parent.mkdir(parents=True, exist_ok=True)

    server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    # AF_UNIX paths are limited to 103 bytes on macOS; long workspace paths (opencode agent names with long TAG game
    # names) exceeded it. Bind by name from inside the directory instead.
    _cwd = os.getcwd()
    try:
        os.chdir(sock_path.parent)
        server.bind(sock_path.name)
    finally:
        os.chdir(_cwd)
    server.listen(5)
    # Ensure client within workspace can read/write the socket
    sock_path.chmod(0o666)

    def signal_handler(signum, frame):
        try:
            server.close()
        except Exception:
            pass
        if sock_path.exists():
            try:
                sock_path.unlink()
            except OSError:
                pass
        sys.exit(0)

    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)

    # Signal readiness to parent process
    sys.stdout.write("SERVER_READY\n")
    sys.stdout.flush()

    try:
        while True:
            conn, _ = server.accept()
            # Handle sequentially or thread
            t = threading.Thread(
                target=handle_client,
                args=(
                    conn,
                    bound_workspace,
                    bound_game,
                    args.legacy_ladder,
                    args.move_time,
                ),
                daemon=True,
            )
            t.start()
    finally:
        try:
            server.close()
        except Exception:
            pass
        if sock_path.exists():
            try:
                sock_path.unlink()
            except OSError:
                pass


if __name__ == "__main__":
    main()
