#!/usr/bin/env python3
"""local_eval.py: Evaluate a submission against public baselines."""

import argparse
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from harness.baselines import PUBLIC_BASELINES, stronger_public_baselines_enabled
from harness.config import (
    GAME_INFO,
    get_game_limits,
    get_harness_config,
    load_config,
)
from harness.engine import run_match
from harness.feedback import saturation_warning


def parse_args():
    parser = argparse.ArgumentParser(
        description="Evaluate a submission against public baselines."
    )
    parser.add_argument(
        "--game", required=True, choices=list(GAME_INFO.keys()), help="Game name"
    )
    parser.add_argument(
        "--submission",
        required=True,
        help="Path to submission directory containing bot.py",
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=0,
        help="Number of parallel workers (0 = use config)",
    )
    parser.add_argument("--seed", type=int, default=42, help="Base random seed")
    return parser.parse_args()


def print_summary_table(
    results: list, is_imperfect: bool, submission_dir: str, game_name: str
):
    """One table for every game : win 1, draw 0.5, loss 0; mean return and margin are secondary."""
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
    # Saturation warnings (appended after the unchanged table): at >= 90% the win rate is capped and
    # barely separates strong bots; the margin keeps resolving them (rho 0.928 vs 0.449, see feedback.py).
    for bname, s in results:
        warn = saturation_warning(bname, s)
        if warn is not None:
            print(warn)
    if any(saturation_warning(b, s) for b, s in results):
        print(
            "Keep improving against the strongest rung (mcts_high), and judge progress by margins, not by "
            "win rates that are already >= 90%."
        )
        print("")


def main():
    args = parse_args()
    cfg = load_config()
    limits = get_game_limits(args.game, cfg)
    harness_cfg = get_harness_config(cfg)
    workers = args.workers if args.workers > 0 else harness_cfg.get("workers", 6)
    games_count = int(limits["games_local"])
    is_imperfect = GAME_INFO.get(args.game, {}).get("information") == "imperfect"

    baselines = PUBLIC_BASELINES[args.game]
    print("============================================================")
    print(f"Local Evaluation: {args.submission}")
    print(f"Game: {args.game} | Games per baseline: {games_count} | Workers: {workers}")
    print(f"Public baselines: {', '.join(baselines)}")
    if stronger_public_baselines_enabled(cfg):
        print(
            "Stronger public baselines: ON ([harness] stronger_public_baselines; greedy / mcts_high rungs)."
        )
        print(
            "COMPARABILITY: these results are NOT comparable with local-eval tables from before 2026-11-27 -"
        )
        print(
            "the baseline ladder gained rungs, so per-run aggregates average over more opponents."
        )
    print("============================================================\n")

    results = []

    for bname in baselines:
        spec_b = f"baseline:{bname}"
        print(f"Playing vs {bname} ({games_count} games)...")
        res = run_match(
            game_name=args.game,
            spec_a=args.submission,
            spec_b=spec_b,
            games=games_count,
            seed=args.seed,
            workers=workers,
            limits=limits,
        )
        results.append((bname, res.summary()))

    print_summary_table(results, is_imperfect, args.submission, args.game)


if __name__ == "__main__":
    main()
