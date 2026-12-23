#!/usr/bin/env python3
"""Historical client for operator reproductions with eval_server.py --legacy-ladder.

Connects to the evaluation server running outside the sandbox via a Unix domain
socket in the workspace. Formats and prints the evaluation results identically to
local_eval.py.

DOES NOT import anything from devrun or harness.
"""

from __future__ import annotations

import argparse
import json
import os
import socket
import sys
from pathlib import Path


def parse_args():
    parser = argparse.ArgumentParser(
        description="Evaluate a submission against public baselines."
    )
    parser.add_argument("--game", required=True, help="Game name")
    parser.add_argument(
        "--submission",
        default=".",
        help="Path to submission directory (default: current directory)",
    )
    parser.add_argument(
        "--socket",
        default=None,
        help="Path to evaluation server Unix domain socket (default: <submission>/.eval.sock)",
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=0,
        help="Number of parallel workers (0 = use server default)",
    )
    parser.add_argument("--seed", type=int, default=42, help="Base random seed")
    parser.add_argument(
        "--games",
        type=int,
        default=None,
        help="Games per baseline (default and maximum: the configured local count); use a small number for a quick check",
    )
    return parser.parse_args()


def print_summary_table(
    results: list, is_imperfect: bool, submission_dir: str, game_name: str
):
    """One table for every game (one scoring rule): win 1, draw 0.5, loss 0; mean return and margin are secondary."""
    print("\n" + "=" * 96)
    print(f"EVALUATION RESULTS FOR {submission_dir} ({game_name})")
    print("=" * 96)
    header = (
        f"{'Baseline':<12} | {'Games':<6} | {'W':<6} | {'L':<6} | {'D':<5} | {'Score rate (95% Wilson)':<24} | "
        f"{'Mean return':<11} | {'Margin':<8} | {'Failures':<8}"
    )
    print(header)
    print("-" * len(header))
    for bname, s in results:
        w_pct = s["win_rate_a"] * 100.0
        low_w, high_w = [x * 100.0 for x in s["win_rate_a_wilson_95"]]
        ci_str = f"{w_pct:5.1f}% [{low_w:4.1f}%, {high_w:4.1f}%]"
        n_fails = sum(s["failures_a"].values())
        draws = s.get("draws", 0.0)
        wins = s["wins_a"] - 0.5 * draws
        losses = s["games"] - wins - draws
        print(
            f"{bname:<12} | {s['games']:<6} | {wins:<6.0f} | {losses:<6.0f} | {draws:<5.0f} | {ci_str:<24} | "
            f"{s.get('mean_return_a', 0.0):<+11.3f} | {s.get('mean_score_margin_a', 0.0):<+8.2f} | {n_fails:<8}"
        )
    print("=" * 96 + "\n")


def main():
    args = parse_args()
    sub_path = Path(args.submission).resolve()

    if args.socket is not None:
        sock_path = Path(args.socket).resolve()
    else:
        sock_path = sub_path / ".eval.sock"
        if not sock_path.exists():
            # Check cwd
            cwd_sock = Path.cwd() / ".eval.sock"
            if cwd_sock.exists():
                sock_path = cwd_sock

    if not sock_path.exists():
        sys.stderr.write(f"Error: Evaluation socket not found at {sock_path}.\n")
        sys.stderr.write("Is the runner eval_server running for this workspace?\n")
        return 1

    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        # Connect by name from the socket's directory: AF_UNIX paths are limited to 103 bytes on macOS.
        _cwd = os.getcwd()
        try:
            os.chdir(sock_path.parent)
            sock.connect(sock_path.name)
        finally:
            os.chdir(_cwd)
    except Exception as e:
        sys.stderr.write(
            f"Error: Cannot connect to evaluation server at {sock_path}: {e}\n"
        )
        return 1

    try:
        req = {
            "command": "eval",
            "submission": str(sub_path),
            "game": args.game,
            "workers": args.workers,
            "seed": args.seed,
        }
        if args.games is not None:
            req["games"] = args.games
        sock_file = sock.makefile("rw", encoding="utf-8")
        sock_file.write(json.dumps(req) + "\n")
        sock_file.flush()

        results = []
        failure_examples = []
        saturation_warnings = []
        is_imperfect = False

        for line in sock_file:
            line = line.strip()
            if not line:
                continue

            try:
                msg = json.loads(line)
            except Exception as e:
                sys.stderr.write(f"Error decoding server response: {e}\n")
                return 1

            if msg.get("status") in ("error", "busy"):
                sys.stderr.write(f"Error: {msg.get('message')}\n")
                return 1

            event = msg.get("event")
            if event == "start":
                is_imperfect = msg.get("is_imperfect", False)
                baselines = msg.get("baselines", [])
                games_count = msg.get("games_count", 0)
                workers = msg.get("workers", 0)
                print("============================================================")
                print(f"Local Evaluation: {msg.get('submission')}")
                print(
                    f"Game: {msg.get('game')} | Games per baseline: {games_count} | Workers: {workers}"
                )
                print(f"Public baselines: {', '.join(baselines)}")
                budget = msg.get("budget")
                if budget:
                    parts = []
                    if budget.get("wall_seconds_left") is not None:
                        parts.append(f"wall {budget['wall_seconds_left']:.0f} s left")
                    if budget.get("cpu_core_seconds_left") is not None:
                        parts.append(
                            f"CPU {budget['cpu_core_seconds_left']:.0f} core-seconds left"
                        )
                    if parts:
                        print("Run budget left: " + " | ".join(parts))
                print("============================================================\n")

            elif event == "baseline_start":
                bname = msg.get("baseline")
                gcount = msg.get("games_count")
                print(f"Playing vs {bname} ({gcount} games)...")

            elif event == "baseline_done":
                results.append((msg.get("baseline"), msg.get("summary")))
                if msg.get("saturation_warning"):
                    saturation_warnings.append(msg["saturation_warning"])
                for f in msg.get("failure_examples", []):
                    failure_examples.append((msg.get("baseline"), f))

            elif event == "done":
                print_summary_table(results, is_imperfect, str(sub_path), args.game)
                if saturation_warnings:
                    print()
                    for w in saturation_warnings:
                        print(w)
                    print(
                        "Keep improving against the strongest rung (mcts_high), and judge progress by "
                        "margins, not by win rates that are already >= 90%."
                    )
                    print()
                budget = msg.get("budget")
                if budget and budget.get("wall_seconds_left") is not None:
                    print(
                        f"Run budget left: wall {budget['wall_seconds_left']:.0f} s"
                        + (
                            f" | CPU {budget['cpu_core_seconds_left']:.0f} core-seconds left"
                            if budget.get("cpu_core_seconds_left") is not None
                            else ""
                        )
                    )
                    print()
                if failure_examples:
                    print(
                        "FAILURES OF YOUR BOT (each one loses that game); first examples:"
                    )
                    for bname, f in failure_examples[:4]:
                        print(
                            f"- vs {bname}: {f.get('failure_type')}: {f.get('details')}"
                        )
                        if f.get("traceback"):
                            print(f.get("traceback"))
                return 0

        return 0
    finally:
        try:
            sock.close()
        except Exception:
            pass


if __name__ == "__main__":
    sys.exit(main())
