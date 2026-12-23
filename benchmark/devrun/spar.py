#!/usr/bin/env python3
"""Play development matches or a round-robin league between bot directories in this workspace."""

import argparse
import glob
import json
import math
import os
import socket
import sys
from datetime import UTC, datetime
from pathlib import Path

FAILURE_TYPES = (
    "crash",
    "timeout",
    "illegal_action",
    "malformed_action_probs",
    "other",
)
Z95 = 1.959963984540054


def _send(req: dict) -> dict:
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
            # Use the relative path to fit the macOS Unix socket path limit.
            sock.connect(".eval.sock")
            with sock.makefile("rw", encoding="utf-8") as stream:
                stream.write(json.dumps(req) + "\n")
                stream.flush()
                return json.loads(stream.readline())
    except (OSError, ValueError) as e:
        print(
            f"Practice match unavailable. Run from the workspace root while your run is active. ({e})",
            file=sys.stderr,
        )
        return {"status": "error", "message": str(e)}


def match_main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        description="Play a development match between two bot directories."
    )
    parser.add_argument("a", help="First bot directory, relative to the workspace")
    parser.add_argument("b", help="Second bot directory, relative to the workspace")
    parser.add_argument(
        "--games",
        type=int,
        default=2,
        help="Games to play, alternating seats (default: 2)",
    )
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument(
        "--workers",
        type=int,
        default=1,
        help="Parallel workers, subject to the run cap",
    )
    parser.add_argument(
        "--json", action="store_true", help="Print machine-readable results"
    )
    args = parser.parse_args(argv)

    req = {
        "command": "spar",
        "a": args.a,
        "b": args.b,
        "games": args.games,
        "seed": args.seed,
        "workers": args.workers,
    }
    result = _send(req)

    if result["status"] != "ok":
        print(result["message"], file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(result))
        return 0

    summary = result["summary"]
    print(
        f"{summary['game']}: A ({args.a}) vs B ({args.b}), {summary['games']} games, seed {args.seed}"
    )
    print(
        f"Points: A {summary['wins_a']:g}, B {summary['wins_b']:g} ({summary['draws']:g} draws)"
    )
    print(f"Mean score margin for A: {summary['mean_score_margin_a']:+.2f}")
    for side in ("a", "b"):
        counts = summary[f"failures_{side}"]
        failures = ", ".join(
            f"{kind}: {count}" for kind, count in counts.items() if count
        )
        if failures:
            print(f"{side.upper()} forfeits: {failures}")
            for example in result["failure_examples"][side]:
                print(f"Game {example['game_idx'] + 1}: {example['details']}")
                if example["traceback"]:
                    print(example["traceback"])
    return 0


# --- league statistics (pure stdlib: spar.py also runs inside the run's sandbox) ---


def wilson(wins: float, n: int) -> tuple[float, float]:
    if n <= 0:
        return (0.0, 0.0)
    p = wins / n
    den = 1.0 + Z95 * Z95 / n
    centre = (p + Z95 * Z95 / (2.0 * n)) / den
    half = Z95 * math.sqrt((p * (1.0 - p) + Z95 * Z95 / (4.0 * n)) / n) / den
    return (max(0.0, centre - half), min(1.0, centre + half))


def _invert(matrix: list[list[float]]) -> list[list[float]] | None:
    n = len(matrix)
    m = [row[:] + [float(i == j) for j in range(n)] for i, row in enumerate(matrix)]
    for col in range(n):
        pivot = max(range(col, n), key=lambda r: abs(m[r][col]))
        if abs(m[pivot][col]) < 1e-12:
            return None
        m[col], m[pivot] = m[pivot], m[col]
        d = m[col][col]
        m[col] = [x / d for x in m[col]]
        for r in range(n):
            if r != col and m[r][col]:
                f = m[r][col]
                m[r] = [a - f * b for a, b in zip(m[r], m[col])]
    return [row[n:] for row in m]


def bradley_terry(
    wins: list[list[float]], games: list[list[int]]
) -> list[tuple[float, float, float]]:
    """(log ability, std error, rating) per bot. Adds one virtual half-win/half-loss
    per pair so undefeated bots still have a finite interval."""
    n = len(wins)
    w = [[wins[i][j] + 0.5 for j in range(n)] for i in range(n)]
    c = [[float(games[i][j]) + 1.0 for j in range(n)] for i in range(n)]
    beta = [0.0] * n
    for _ in range(1000):
        nxt = []
        for i in range(n):
            exp_i = math.exp(beta[i])
            num = sum(w[i][j] for j in range(n) if j != i)
            den = sum(c[i][j] / (exp_i + math.exp(beta[j])) for j in range(n) if j != i)
            nxt.append(math.log(num / den) if num > 0 and den > 0 else 0.0)
        mean = sum(nxt) / n
        nxt = [b - mean for b in nxt]
        delta = max(abs(nxt[i] - beta[i]) for i in range(n))
        beta = nxt
        if delta < 1e-11:
            break

    hessian = [[0.0] * n for _ in range(n)]
    for i in range(n):
        for j in range(i + 1, n):
            ei, ej = math.exp(beta[i]), math.exp(beta[j])
            p = ei / (ei + ej)
            v = c[i][j] * p * (1.0 - p)
            hessian[i][i] += v
            hessian[j][j] += v
            hessian[i][j] -= v
            hessian[j][i] -= v
    # H + 11'/n is invertible; its inverse is the pseudoinverse of H plus 11'/n.
    # Subtracting 1/n recovers the covariance under the sum(beta)=0 gauge.
    for i in range(n):
        for j in range(n):
            hessian[i][j] += 1.0 / n
    cov = _invert(hessian)
    out = []
    for i in range(n):
        var = max(0.0, cov[i][i] - 1.0 / n) if cov else 0.0
        se = math.sqrt(var)
        out.append((beta[i], se, math.exp(beta[i])))
    return out


def _norm_name(name: str) -> str:
    n = str(name).rstrip("/") or "."
    if n.startswith("./"):
        n = n[2:] or "."
    return n


def _expand_bots(patterns: list[str]) -> list[str]:
    names: list[str] = []
    for pattern in patterns:
        found = (
            sorted(glob.glob(pattern))
            if any(c in pattern for c in "*?[")
            else [pattern]
        )
        if not found:
            print(f"warning: no bot directory matches {pattern!r}", file=sys.stderr)
        for candidate in found:
            name = _norm_name(candidate)
            if not (Path(name) / "bot.py").is_file():
                print(f"warning: skipping {name!r} (no bot.py)", file=sys.stderr)
                continue
            if name not in names:
                names.append(name)
    return names


def build_report(result: dict, names: list[str], args: argparse.Namespace) -> dict:
    pairs = [
        p
        for p in result["pairs"]
        if p["a_index"] < len(names) and p["b_index"] < len(names)
    ]
    wins = [[0.0] * len(names) for _ in names]
    counts = [[0] * len(names) for _ in names]
    draws = [0] * len(names)
    failures = [{k: 0 for k in FAILURE_TYPES} for _ in names]
    pair_rows = []
    for p in pairs:
        i, j = p["a_index"], p["b_index"]
        s = p["summary"]
        g = int(s["games"])
        wa = float(s["wins_a"])
        wins[i][j] += wa
        wins[j][i] += g - wa
        counts[i][j] += g
        counts[j][i] += g
        draws[i] += int(s["draws"])
        draws[j] += int(s["draws"])
        for side, idx in (("a", i), ("b", j)):
            for kind, value in s[f"failures_{side}"].items():
                if kind in failures[idx]:
                    failures[idx][kind] += int(value)
        lo_a, hi_a = s.get("win_rate_a_wilson_95", wilson(wa, g))
        lo_b, hi_b = wilson(g - wa, g)
        pair_rows.append(
            {
                "a": p["a"],
                "b": p["b"],
                "seed": p["seed"],
                "games": g,
                "wins_a": wa,
                "wins_b": g - wa,
                "draws": int(s["draws"]),
                "win_rate_a": wa / g if g else 0.0,
                "win_rate_a_wilson_95": [lo_a, hi_a],
                "win_rate_b_wilson_95": [lo_b, hi_b],
                "mean_score_margin_a": float(s["mean_score_margin_a"]),
                "failures_a": s["failures_a"],
                "failures_b": s["failures_b"],
            }
        )

    bt = bradley_terry(wins, counts)
    ratings = []
    for i, name in enumerate(names):
        beta, se, rating = bt[i]
        played = sum(counts[i])
        ratings.append(
            {
                "bot": name,
                "rank": 0,
                "log_ability": beta,
                "std_error": se,
                "rating": rating,
                "rating_ci95": [math.exp(beta - Z95 * se), math.exp(beta + Z95 * se)],
                "games": played,
                "wins": sum(wins[i]),
                "losses": sum(wins[j][i] for j in range(len(names))),
                "draws": draws[i],
                "failures": failures[i],
            }
        )
    ratings.sort(key=lambda r: (-r["rating"], r["bot"]))
    for rank, row in enumerate(ratings, 1):
        row["rank"] = rank
    best = ratings[0]["bot"]
    command = (
        "already the submission root; nothing to copy"
        if best == "."
        else f"cp -R {best}/. ."
    )
    return {
        "tool": "spar league",
        "version": 1,
        "created_utc": datetime.now(UTC).isoformat(timespec="seconds"),
        "game": result["game"],
        "referee": result["referee"],
        "bots": names,
        "seed": result["seed"],
        "games_per_pair": result["games_per_pair"],
        "workers": result["workers"],
        "pairs_played": len(pairs),
        "pairs_total": len(names) * (len(names) - 1) // 2,
        "ratings": ratings,
        "pair_results": pair_rows,
        "skipped_pairs": result.get("skipped_pairs", []),
        "budget_exhausted": bool(result.get("budget_exhausted")),
        "budget": result.get("budget"),
        "cpu_core_seconds": result.get("cpu_core_seconds"),
        "wall_seconds": result.get("wall_seconds"),
        "best": {"bot": best, "command": command},
    }


def print_report(report: dict, keep_best: bool = False) -> None:
    print(
        f"League: {report['game']} | {len(report['bots'])} bots | {report['games_per_pair']} games/pair | "
        f"seed {report['seed']} | referee {report['referee']} | {report['workers']} workers"
    )
    print(
        f"Pairs played: {report['pairs_played']}/{report['pairs_total']} | "
        f"server CPU: {report['cpu_core_seconds']} core-s | wall: {report['wall_seconds']} s"
    )
    budget = report.get("budget") or {}
    if budget:
        print(
            f"Budget left: cpu {budget.get('cpu_core_seconds_left')} / {budget.get('cpu_core_seconds_cap')} s, "
            f"wall {budget.get('wall_seconds_left')} / {budget.get('wall_seconds_budget')} s"
        )
    if report["budget_exhausted"]:
        print(
            "NOTE: budget exhausted mid-league; remaining pairs were skipped (partial table)."
        )

    print("\nBradley-Terry ratings (95% CI, geometric mean = 1.00)")
    print(
        f"{'rank':<5}{'bot':<22}{'rating':<9}{'95% CI':<22}{'G':>4}{'W':>5}{'L':>5}{'D':>4}  failures"
    )
    for r in report["ratings"]:
        fails = ", ".join(f"{k}:{v}" for k, v in r["failures"].items() if v) or "-"
        ci = f"[{r['rating_ci95'][0]:.2f}, {r['rating_ci95'][1]:.2f}]"
        print(
            f"{r['rank']:<5}{r['bot']:<22}{r['rating']:<9.2f}{ci:<22}"
            f"{r['games']:>4}{r['wins']:>5g}{r['losses']:>5g}{r['draws']:>4}  {fails}"
        )

    if report["pair_results"]:
        print("\nPer-pair results (win rate with Wilson 95% CI; margin for A)")
        for p in report["pair_results"]:
            ci_a = p["win_rate_a_wilson_95"]
            ci_b = p["win_rate_b_wilson_95"]
            print(
                f"  {p['a']} vs {p['b']}: A {p['win_rate_a']:.2f} [{ci_a[0]:.2f},{ci_a[1]:.2f}] | "
                f"B {1 - p['win_rate_a']:.2f} [{ci_b[0]:.2f},{ci_b[1]:.2f}] | "
                f"draws {p['draws']} | margin {p['mean_score_margin_a']:+.2f}"
            )
    if report["skipped_pairs"]:
        print("\nSkipped pairs:")
        for s in report["skipped_pairs"]:
            print(f"  {s['a']} vs {s['b']}: {s['reason']}")
    partial = " (partial table)" if report["budget_exhausted"] else ""
    print(
        f"\nBest ranked bot{partial}: {report['best']['bot']} "
        f"(rating {report['ratings'][0]['rating']:.2f})"
    )
    if keep_best:
        print(
            f"--keep-best: copy it into the submission root with:\n  {report['best']['command']}"
        )


def league_main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="spar.py league",
        description="Round robin among bot directories in this workspace.",
    )
    parser.add_argument(
        "bots",
        nargs="+",
        help="Workspace bot directories (globs allowed; '.' is the submission)",
    )
    parser.add_argument(
        "--games-per-pair",
        "--games",
        dest="games",
        type=int,
        default=2,
        help="Games per pair, alternating seats (default: 2)",
    )
    parser.add_argument(
        "--seed", type=int, default=1, help="Base seed; pair k uses seed+k (default: 1)"
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=None,
        help="Parallel workers (capped by the run core limit)",
    )
    parser.add_argument("--out", default=None, help="JSON output path in the workspace")
    parser.add_argument(
        "--keep-best",
        action="store_true",
        help="Also print the winning directory and copy command",
    )
    parser.add_argument(
        "--json", action="store_true", help="Print the full result JSON to stdout"
    )
    args = parser.parse_args(argv)

    names = _expand_bots(args.bots)
    if len(names) < 2:
        print("Need at least two bot directories with bot.py.", file=sys.stderr)
        return 1
    core_cap = int(os.environ.get("BENCH_MAX_CORES") or 0)
    workers = args.workers if args.workers is not None else 1
    if core_cap > 0:
        workers = min(workers, max(1, core_cap))
    req = {
        "command": "spar_league",
        "bots": names,
        "games": args.games,
        "seed": args.seed,
        "workers": workers,
    }
    result = _send(req)
    if result["status"] != "ok":
        print(result["message"], file=sys.stderr)
        return 1

    report = build_report(result, names, args)
    out = (
        Path(args.out)
        if args.out
        else Path(".practice") / f"league_{datetime.now(UTC):%Y%m%dT%H%M%S}.json"
    )
    try:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    except OSError as e:
        print(f"Could not save league JSON to {out}: {e}", file=sys.stderr)
        return 1
    print_report(report, keep_best=args.keep_best)
    print(f"\nSaved results: {out}")
    if args.json:
        print(json.dumps(report))
    return 0


def main() -> int:
    if len(sys.argv) > 1 and sys.argv[1] == "league":
        return league_main(sys.argv[2:])
    return match_main(sys.argv[1:])


if __name__ == "__main__":
    sys.exit(main())
