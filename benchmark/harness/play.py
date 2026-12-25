#!/usr/bin/env python3
"""play.py: CLI for playing a match between two agents."""

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from harness.config import (
    GAME_INFO,
    get_game_limits,
    get_harness_config,
    load_config,
)
from harness.engine import run_match


def parse_args():
    parser = argparse.ArgumentParser(description="Play matches between two bots.")
    parser.add_argument(
        "--game", required=True, choices=list(GAME_INFO.keys()), help="Game name"
    )
    parser.add_argument(
        "--a", required=True, help="Agent A spec (baseline:<name> or directory)"
    )
    parser.add_argument(
        "--b", required=True, help="Agent B spec (baseline:<name> or directory)"
    )
    parser.add_argument(
        "--games", type=int, required=True, help="Number of games to play"
    )
    parser.add_argument("--seed", type=int, default=42, help="Base random seed")
    parser.add_argument("--out", type=str, default="", help="Output JSON results file")
    parser.add_argument(
        "--workers",
        type=int,
        default=0,
        help="Number of parallel workers (0 = use config)",
    )
    parser.add_argument(
        "--move-time",
        type=float,
        default=None,
        help="Override move_time_s limit in seconds (default: config.toml)",
    )
    return parser.parse_args()


def main():
    args = parse_args()
    cfg = load_config()
    limits = get_game_limits(args.game, cfg)
    if args.move_time is not None:
        if args.move_time <= 0:
            raise SystemExit("--move-time must be positive")
        limits["move_time_s"] = float(args.move_time)
    harness_cfg = get_harness_config(cfg)
    workers = args.workers if args.workers > 0 else harness_cfg.get("workers", 6)

    print(f"Starting match: {args.a} vs {args.b}")
    print(
        f"Game: {args.game}, Games: {args.games}, Seed: {args.seed}, Workers: {workers}"
    )

    res = run_match(
        game_name=args.game,
        spec_a=args.a,
        spec_b=args.b,
        games=args.games,
        seed=args.seed,
        workers=workers,
        limits=limits,
    )

    summary = res.summary()

    print("\n--- Match Results ---")
    print(f"Agent A: {args.a}")
    print(f"Agent B: {args.b}")
    print(f"Games:   {args.games}")
    w_rate = summary["win_rate_a"] * 100.0
    w_low, w_high = [x * 100.0 for x in summary["win_rate_a_wilson_95"]]
    print(
        f"Score A: {summary['wins_a']:.1f} / {args.games} ({w_rate:.1f}%, 95% Wilson: [{w_low:.1f}%, {w_high:.1f}%]); draws count 0.5"
    )
    print(f"Score B: {summary['wins_b']:.1f} | Draws: {summary['draws']:.1f}")
    if (table := summary.get("table_result")) is not None:
        print(
            f"Official table winners across {table['games_with_result']} terminal games "
            f"({table['games_without_result']} without a result): "
            f"A {table['wins_a']}, B {table['wins_b']}, built-in {table['built_in_winner_games']}, "
            f"{table['shared_winner_games']} games with shared winners"
        )
    mean, (lower, upper) = summary["mean_return_a"], summary["mean_return_a_95"]
    print(
        f"Mean return (A): {mean:+.4f} (95% CI: [{lower:+.4f}, {upper:+.4f}]) | mean score margin (A): {summary['mean_score_margin_a']:+.3f}"
    )

    if any(summary["failures_a"].values()):
        print(f"Failures (A): {summary['failures_a']}")
    if any(summary["failures_b"].values()):
        print(f"Failures (B): {summary['failures_b']}")

    if args.out:
        out_p = Path(args.out)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        with open(out_p, "w", encoding="utf-8") as f:
            json.dump(summary, f, indent=2)
        print(f"\nSaved results to {args.out}")


if __name__ == "__main__":
    main()
