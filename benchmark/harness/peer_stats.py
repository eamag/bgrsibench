"""Point-share uncertainty for the published archive, without fitting new game ratings."""

from __future__ import annotations

from itertools import combinations

import numpy as np

from harness.leaderboard import DEFAULT_REPLICATES, DEFAULT_SEED
from harness.provenance import build_sha256
from harness.stats import wilson_score_interval


def interval(samples, points, games, method):
    values = np.asarray(samples, dtype=float)
    values = values[np.isfinite(values)]
    if values.size:
        lo, hi = np.percentile(values, (2.5, 97.5))
    if not values.size or hi - lo <= 1e-12:
        lo, hi = wilson_score_interval(points, games)
        method = "Wilson"
    return [round(100 * lo, 5), round(100 * hi, 5), method]


def peer_stats(league, entrants, replicates=DEFAULT_REPLICATES):
    """Resample builds within setup, then games within pair, keeping shared deals together.

    Only the cross-table cells between two eligible setups enter either the
    point estimates or resamples. Identical build hashes draw together. Older
    leagues without outcome vectors have only win/draw/loss counts per pair.
    """
    if len(entrants) < 2:
        return {}
    rng = np.random.default_rng(DEFAULT_SEED)
    shared = league.get("shared_match_seed") and league.get("pair_outcomes")
    method = "Joint deals" if shared else "Pair totals"
    if shared:
        games = league["games_per_pair"]
        draws = rng.multinomial(games, np.full(games, 1 / games), size=replicates)
    weights = {}
    stats = {}
    meta = league.get("submission_metadata", {})
    for agent, builds in sorted(entrants.items()):
        groups = {}
        for sid in sorted(builds):
            identity = build_sha256(meta.get(sid, {}).get("files_sha256")) or sid
            groups.setdefault(identity, []).append(sid)
        n = len(groups)
        counts = rng.multinomial(n, np.full(n, 1 / n), size=replicates)
        for i, members in enumerate(groups.values()):
            for sid in members:
                weights[sid] = counts[:, i]
        stats[agent] = {
            "games": 0,
            "points": 0,
            "opponents": {},
            "num": np.zeros(replicates),
            "den": np.zeros(replicates),
        }

    for left, right in combinations(sorted(entrants), 2):
        focus = league.get("focus_agent")
        if focus and focus not in (left, right):
            continue
        total, points = 0, 0
        num, den = np.zeros(replicates), np.zeros(replicates)
        for a in sorted(entrants[left]):
            for b in sorted(entrants[right]):
                result = league["cross_table"][a][b]
                n = result["games"]
                score = result.get("points", result["wins"])
                reverse = league["cross_table"][b][a]
                if (
                    n <= 0
                    or reverse["games"] != n
                    or score + reverse.get("points", reverse["wins"]) != n
                ):
                    raise ValueError(f"Inconsistent match totals for {a} vs {b}")
                if shared:
                    if a + "||" + b in shared:
                        values = np.asarray(shared[a + "||" + b])
                    else:
                        values = 1 - np.asarray(shared[b + "||" + a])
                    if (
                        n != games
                        or values.size != n
                        or values.sum() != score
                        or not np.isin(values, [0, 0.5, 1]).all()
                    ):
                        raise ValueError(f"Inconsistent shared deals for {a} vs {b}")
                    sampled = draws @ values
                else:
                    tied = result["draws"]
                    probs = np.array([score - tied / 2, tied, n - score - tied / 2]) / n
                    cells = rng.multinomial(n, probs, size=replicates)
                    sampled = cells[:, 0] + 0.5 * cells[:, 1]
                weight = weights[a] * weights[b]
                num += weight * sampled
                den += weight * n
                total += n
                points += score
        for agent, other, observed, samples in (
            (left, right, points, num),
            (right, left, total - points, den - num),
        ):
            entry = stats[agent]
            entry["games"] += total
            entry["points"] += observed
            entry["num"] += samples
            entry["den"] += den
            entry["opponents"][other] = {
                "games": total,
                "points": observed,
                "interval": interval(samples / den, observed, total, method),
            }
    for entry in stats.values():
        entry["interval"] = interval(
            entry.pop("num") / entry.pop("den"), entry["points"], entry["games"], method
        )
    return stats


def main():
    """Report the same peer points and intervals used by the site for a local league."""
    import argparse
    import json
    from collections import defaultdict
    from pathlib import Path

    parser = argparse.ArgumentParser(description=main.__doc__)
    parser.add_argument(
        "scores", type=Path, help="scores_<game>.json from harness.score_bots"
    )
    args = parser.parse_args()
    league = json.loads(args.scores.read_text())
    entrants = defaultdict(list)
    for sid in league["submissions"]:
        entrants[sid.split("/", 1)[0]].append(sid)
    if len(entrants) < 2:
        parser.error("Peer points require at least two distinct agents")
    print(json.dumps(peer_stats(league, entrants), indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
