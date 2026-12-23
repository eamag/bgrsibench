#!/usr/bin/env python3
"""leaderboard.py: rank MODELS (the <agent> part of a submission id) across attempts and games.

Reads the per-game scores written by score_bots.py (results/scores_<game>.json) and writes
a Markdown leaderboard plus the same data as JSON beside it. No matches are played here.

Submission ids look like "<agent>/<condition>/a<k>". One attempt is one independent *build* of a
model. A build is identified by the ``files_sha256`` digest league.py recorded
for it (``build_sha256``) rather than by its id, because the same id has named several physical
builds; leagues that predate those fields fall back to the entrant id. Every row carries the hash,
the submission path and the run.json fields, and a build measured under several ids is named in a
warning. Model-vs-model win rates pool every cross_table cell between any build of model X and any
build of model Y (draws count 0.5).

Interval methods
----------------
``--interval builds`` (default) is a two-level bootstrap.  Each replicate
  1. resamples builds within each model (with replacement, keeping the model's build count; a build
     is a distinct ``build_sha256`` identity, or the entrant id in a league), then
  2. resamples games within each pairing, and
  3. refits Bradley-Terry on the resampled field with league.py's fitter.
The 95% intervals of every per-game score, the overall score/rank, and every pairwise win rate are
percentile intervals over those replicates; rank probabilities are the distribution of replicate
ranks (tied ranks averaged).  When a league used a shared match seed (``match_seed_strategy ==
"shared"``), every pairing played the same deals, so deals are resampled jointly across pairings.
That is done when the league JSON carries the per-deal scores under ``pair_outcomes`` (league.py
writes them whenever it runs with ``--shared-match-seed``).  Every league written before that field
existed stores aggregates only, which do not identify the cross-pairing deal correlation: for those
the joint deal resample is marginal-equivalent to resampling games within each pairing, and a
warning names the game and says the correlation was dropped.

``--interval games`` is the legacy method kept so earlier reports can be reproduced: every game is
an independent trial, the pooled win-rate interval is Wilson, and builds are not resampled.  It is
too narrow for model-level claims: up to ~21x where models have several builds per game (Clobber 8x8), little
change with one build per cell (results/reports/review_stats.md, regenerated_reports.md).

Overall ranking
---------------
Models are compared on games they all cover.  If their coverage differs the overall rank is
REFUSED (per-game sections are still written); ``--allow-partial`` produces the ranking anyway and
labels it PARTIAL in the Markdown heading, the Games column, the JSON (``"partial": true``) and
stdout.

Machine load
------------
Move limits are wall clock, so a league played on a busy machine gives every bot less compute per
move, and search bots lose more than heuristic ones.  league.py records the load each pairing saw;
every league whose mean 1-minute load exceeds ``--max-load`` (default: this machine's physical core
count) is warned about on stderr and listed in the JSON under ``load_check``.  Leagues with no
load to judge are listed once as "load unknown" and are not warned about: those written before the
records existed, and those whose every pairing was restored from checkpoints (the recorded samples
then describe the restoring run, not the games).
"""

import argparse
import json
import math
import os
import sys
import zlib
from pathlib import Path
from typing import Any

import numpy as np

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from harness import PROJECT_ROOT
from harness.provenance import build_sha256
from harness.run_budget import (
    check_local_model_guard,
    check_openrouter_guard,
    check_resource_compliance,
    check_token_compliance,
    describe_token_cap,
    parse_token_cap,
)
from harness.stats import wilson_score_interval

Z95 = 1.959963984540054
RATING_KEY = "bradley_terry"
TIE_TOL = 1e-9
DEFAULT_RESULTS_DIR = PROJECT_ROOT / "results"
DEFAULT_REPLICATES = 2000
DEFAULT_SEED = 20261201
INTERVAL_CHOICES = ("builds", "games")


def _bt_fit(win_matrix: np.ndarray) -> np.ndarray:
    """league.py's Bradley-Terry fitter (lazy import keeps --interval games light)."""
    from harness.league import fit_bradley_terry

    return fit_bradley_terry(win_matrix)


# --------------------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------------------


def split_sid(sid: str) -> tuple[str, str, str] | None:
    """'<agent>/<condition>/<attempt>' -> (agent, condition, attempt); None when malformed."""
    parts = sid.rsplit("/", 2)
    if len(parts) != 3 or not all(parts):
        return None
    return parts[0], parts[1], parts[2]


def average_ranks(
    scores: dict[str, float], higher_is_better: bool = True
) -> dict[str, float]:
    """1-based ranks, tied scores share the average of the positions they span."""
    order = sorted(
        scores, key=lambda k: (-scores[k] if higher_is_better else scores[k], k)
    )
    ranks: dict[str, float] = {}
    i = 0
    while i < len(order):
        j = i
        while (
            j + 1 < len(order)
            and abs(scores[order[j + 1]] - scores[order[i]]) <= TIE_TOL
        ):
            j += 1
        avg = (i + j) / 2 + 1
        for k in order[i : j + 1]:
            ranks[k] = avg
        i = j + 1
    return ranks


def percentile_ci(values, confidence: float = 0.95) -> list[float] | None:
    """Percentile interval of a replicate array; None when no finite replicate exists."""
    arr = np.asarray(values, dtype=float)
    arr = arr[np.isfinite(arr)]
    if arr.size == 0:
        return None
    tail = (1.0 - confidence) / 2.0 * 100.0
    return [float(np.percentile(arr, tail)), float(np.percentile(arr, 100.0 - tail))]


def _rank_distribution(ranks) -> dict[float, float]:
    counts: dict[float, int] = {}
    arr = np.asarray(ranks, dtype=float)
    for rk in arr:
        key = round(float(rk), 3)
        counts[key] = counts.get(key, 0) + 1
    return {key: count / len(arr) for key, count in sorted(counts.items())}


def fmt_rank_distribution(dist: dict) -> str:
    parts = [
        f"{float(k):g}: {100.0 * v:.0f}%"
        for k, v in sorted(dist.items(), key=lambda kv: float(kv[0]))
        if v >= 0.005
    ]
    return " · ".join(parts) if parts else "degenerate"


def _pair_cells(
    cross: dict, sids: list[str], warnings: list[str], game: str
) -> dict[tuple[str, str], dict[str, Any]]:
    """Unordered build pairs -> cell aggregates, keyed (a, b) with a < b.

    ``wins_a`` is a's score in 1/0.5/0 units (draws already folded in as half wins), so
    ``wins_a + (games - wins_a) == games``.  ``mean_return_a`` is a's engine-native return.
    """
    cells: dict[tuple[str, str], dict[str, Any]] = {}
    ordered = sorted(sids)
    for i, a in enumerate(ordered):
        for b in ordered[i + 1 :]:
            cell = cross.get(a, {}).get(b)
            flip = False
            if not cell:
                cell = cross.get(b, {}).get(a)
                flip = True
            if not cell:
                continue
            g = float(cell.get("games", 0.0))
            if g <= 0:
                continue
            w = float(cell.get("wins", 0.0))
            losses = float(cell.get("losses", 0.0))
            d = float(cell.get("draws", 0.0))
            # league.py folds half draws into wins: wins + losses == games.  Legacy cells store
            # wins and losses without draws; accept both, the score formula is the same.
            if abs(w + losses - g) > 1e-6 and abs(w + losses + d - g) > 1e-6:
                warnings.append(
                    f"{game}: {a} vs {b}: wins+losses(+draws) != games; draw convention unclear"
                )
            score = (g + w - losses) / 2.0
            if flip:
                score = g - score
            mean_return = cell.get("mean_return")
            mean_return_ci = cell.get("mean_return_95")
            if flip:
                if mean_return is not None:
                    mean_return = -float(mean_return)
                if mean_return_ci and len(mean_return_ci) == 2:
                    mean_return_ci = [
                        -float(mean_return_ci[1]),
                        -float(mean_return_ci[0]),
                    ]
            cells[(a, b)] = {
                "games": g,
                "wins_a": score,
                "draws": d,
                "mean_return_a": None if mean_return is None else float(mean_return),
                "mean_return_95_a": list(mean_return_ci)
                if mean_return_ci and len(mean_return_ci) == 2
                else None,
            }
    return cells


def _deal_outcomes(league: dict[str, Any]) -> dict[tuple[str, str], list[float]] | None:
    """Per-deal scores written by league.py as ``pair_outcomes["a||b"] = [1, 0.5, ...]``."""
    raw = league.get("pair_outcomes")
    if not isinstance(raw, dict) or not raw:
        return None
    out: dict[tuple[str, str], list[float]] = {}
    for key, values in raw.items():
        if not isinstance(key, str) or "||" not in key:
            continue
        a, b = key.split("||", 1)
        try:
            out[(a, b)] = [float(v) for v in values]
        except (TypeError, ValueError):
            return None
    return out or None


def _deals_for(
    deals: dict[tuple[str, str], list[float]], a: str, b: str
) -> list[float] | None:
    if (a, b) in deals:
        return deals[(a, b)]
    if (b, a) in deals:
        return [1.0 - v for v in deals[(b, a)]]
    return None


def _fit_field(
    cells: dict[tuple[str, str], dict[str, Any]], sids: list[str]
) -> dict[str, float]:
    """Refit Bradley-Terry on the observed field; returns centred log-abilities."""
    if not sids:
        return {}
    index = {sid: i for i, sid in enumerate(sids)}
    matrix = np.zeros((len(sids), len(sids)), dtype=float)
    for (a, b), cell in cells.items():
        if a not in index or b not in index:
            continue
        matrix[index[a], index[b]] = cell["wins_a"]
        matrix[index[b], index[a]] = cell["games"] - cell["wins_a"]
    theta = _bt_fit(matrix)
    return {sid: float(theta[index[sid]]) for sid in sids}


# --------------------------------------------------------------------------------------
# machine load ("load-checked scoring")
# --------------------------------------------------------------------------------------


def max_load_threshold(explicit: float | None) -> tuple[float, str]:
    """The mean 1-min load a league may have seen: --max-load, else this machine's physical cores."""
    if explicit is not None:
        return float(explicit), "--max-load"
    from harness.league import physical_cores

    cores = physical_cores()
    if cores:
        return float(cores), "this machine's physical cores"
    logical = os.cpu_count()
    if logical:
        return float(
            logical
        ), "this machine's logical CPUs (no physical core count on this platform)"
    return 1.0, "1.0 fallback (this machine reports no core count)"


def league_load(league: dict[str, Any], threshold: float) -> dict[str, Any]:
    """One league's recorded machine load and whether its mean 1-min load exceeded the threshold.

    ``known`` is False when the score file predates the load records, and when no pairing was
    actually played (every one restored from checkpoints: the recorded samples are then the load of
    some later run, not of the games). An unknown league is listed, never warned about.
    """
    block = league.get("load")
    out: dict[str, Any] = {
        "game": league.get("game"),
        "known": False,
        "mean_load_1m": None,
        "max_load_1m": None,
        "played_pairings": None,
        "threshold": threshold,
        "over_threshold": False,
        "workers": None,
        "logical_cpus": None,
        "physical_cores": None,
    }
    if not isinstance(block, dict):
        return out
    for key in ("workers", "logical_cpus", "physical_cores", "played_pairings"):
        out[key] = block.get(key)
    mean = block.get("load_1m_mean")
    if mean is None:
        return out
    out["mean_load_1m"] = float(mean)
    peak = block.get("load_1m_max")
    out["max_load_1m"] = None if peak is None else float(peak)
    if out["played_pairings"] == 0:
        return out
    out["known"] = True
    out["over_threshold"] = float(mean) > threshold
    return out


def build_load_check(
    leagues: list[dict[str, Any]], threshold: float, source: str
) -> dict[str, Any]:
    """The per-league load list plus the leagues that exceeded the threshold and the unknown ones."""
    reports = [league_load(league, threshold) for league in leagues]
    return {
        "max_load": threshold,
        "threshold_source": source,
        "leagues": reports,
        "exceeded": [r["game"] for r in reports if r["over_threshold"]],
        "unknown": [r["game"] for r in reports if not r["known"]],
    }


def _load_blurb(load_check: dict[str, Any] | None) -> list[str]:
    """Markdown bullets for the machine load: one for measured leagues, one for the unknown ones."""
    if not load_check:
        return []
    reports = load_check.get("leagues") or []
    known = [r for r in reports if r["known"]]
    unknown = [r["game"] for r in reports if not r["known"]]
    out: list[str] = []
    if known:
        parts = []
        for r in known:
            detail = (
                f"max {r['max_load_1m']:.2f}"
                if r["max_load_1m"] is not None
                else "max n/a"
            )
            if r["workers"] is not None:
                detail += f", {r['workers']} worker" + (
                    "" if r["workers"] == 1 else "s"
                )
            parts.append(
                f"`{r['game']}` {r['mean_load_1m']:.2f} ({detail}; "
                f"{'**OVER**' if r['over_threshold'] else 'within'})"
            )
        override = (
            ""
            if load_check["threshold_source"] == "--max-load"
            else "; `--max-load` overrides"
        )
        out.append(
            f"- **Machine load**: mean 1-min load above `{load_check['max_load']:g}` marks a scoring run "
            f"whose bots had less compute per move than on an idle machine "
            f"({load_check['threshold_source']}{override}): " + " · ".join(parts)
        )
    if unknown:
        groups: dict[str, list[str]] = {}
        for r in reports:
            if r["known"]:
                continue
            why = (
                "no load records"
                if r["mean_load_1m"] is None
                else "every pairing restored from checkpoints"
            )
            groups.setdefault(why, []).append(r["game"])
        out.append(
            f"- **Load unknown** for {len(unknown)} scoring run(s): "
            + "; ".join(
                f"{', '.join(f'`{g}`' for g in games)} ({why})"
                for why, games in groups.items()
            )
            + "; their CPU under-contention cannot be ruled out"
        )
    return out


# --------------------------------------------------------------------------------------
# pairwise pooling
# --------------------------------------------------------------------------------------


def _mirror_pair(p: dict[str, Any]) -> dict[str, Any]:
    """The same pooled pairing from the opponent's perspective."""
    out = dict(p)
    out["points"] = p["games"] - p["points"]
    out["win_rate"] = 1.0 - p["win_rate"]
    if p.get("win_rate_95"):
        out["win_rate_95"] = [1.0 - p["win_rate_95"][1], 1.0 - p["win_rate_95"][0]]
    if p.get("mean_return") is not None:
        out["mean_return"] = -p["mean_return"]
    if p.get("mean_return_95"):
        out["mean_return_95"] = [-p["mean_return_95"][1], -p["mean_return_95"][0]]
    return out


def _pool_bootstrap_rates(xs, ys, cells, replicates, seed):
    """Internal two-level bootstrap of the pooled win rate (standalone pool_pair use)."""
    rng = np.random.default_rng(seed)
    R = replicates
    draws = {}
    for key, c in cells.items():
        g = c["games"]
        w = c["wins_a"]
        d = c["draws"]
        p = np.array([w - d / 2.0, d, g - w - d / 2.0], dtype=float)
        total = p.sum()
        if total <= 0:
            draws[key] = np.full(R, w / g)
            continue
        mult = rng.multinomial(int(round(g)), p / total, size=R)
        draws[key] = mult[:, 0] + 0.5 * mult[:, 1]
    idx_a = rng.integers(len(xs), size=(R, len(xs)))
    idx_b = rng.integers(len(ys), size=(R, len(ys)))
    mult_a = {a: (idx_a == i).sum(axis=1).astype(float) for i, a in enumerate(xs)}
    mult_b = {b: (idx_b == j).sum(axis=1).astype(float) for j, b in enumerate(ys)}
    num = np.zeros(R)
    den = np.zeros(R)
    for (a, b), c in cells.items():
        if a not in mult_a or b not in mult_b:
            continue
        w = draws[(a, b)]
        mult = mult_a[a] * mult_b[b]
        num += mult * w
        den += mult * c["games"]
    out = np.full(R, np.nan)
    ok = den > 0
    out[ok] = num[ok] / den[ok]
    return out


def _pool_bootstrap_returns(xs, ys, cells, replicates, seed, tag: str):
    """Parametric two-level bootstrap of the pooled mean return.

    league files store one mean and its normal interval per build pair, not per-game returns, so
    each resampled cell mean is drawn as Normal(mean, se / sqrt(multiplicity)).
    """
    rng = np.random.default_rng([seed, zlib.crc32(tag.encode()) & 0xFFFFFFFF])
    R = replicates
    idx_a = rng.integers(len(xs), size=(R, len(xs)))
    idx_b = rng.integers(len(ys), size=(R, len(ys)))
    mult_a = {a: (idx_a == i).sum(axis=1).astype(float) for i, a in enumerate(xs)}
    mult_b = {b: (idx_b == j).sum(axis=1).astype(float) for j, b in enumerate(ys)}
    num = np.zeros(R)
    den = np.zeros(R)
    for (a, b), c in cells.items():
        if a not in mult_a or b not in mult_b:
            continue
        mu = c["mean_return_a"]
        ci = c["mean_return_95_a"]
        if mu is None or ci is None or c["games"] <= 1:
            return None
        lo, hi = ci
        if not (math.isfinite(lo) and math.isfinite(hi)):
            return None
        se = (hi - lo) / (2.0 * Z95)
        if not math.isfinite(se):
            return None
        mult = mult_a[a] * mult_b[b]
        draw = mu + se / np.sqrt(np.maximum(mult, 1.0)) * rng.standard_normal(R)
        num += np.where(mult > 0, mult * c["games"] * draw, 0.0)
        den += mult * c["games"]
    out = np.full(R, np.nan)
    ok = den > 0
    out[ok] = num[ok] / den[ok]
    return out


def pool_pair(
    cross: dict[str, dict[str, dict[str, Any]]],
    xs: list[str],
    ys: list[str],
    imperfect: bool,
    warnings: list[str],
    game: str,
    *,
    interval: str = "builds",
    replicates: int = DEFAULT_REPLICATES,
    seed: int = DEFAULT_SEED,
    reps=None,
    ret_reps=None,
) -> dict[str, Any] | None:
    """Pool cross_table cells (x row vs y column) over every build of X against every build of Y.

    ``interval="games"`` is the legacy Wilson interval.  ``interval="builds"`` resamples builds and
    games; pass pre-drawn ``reps`` (pooled win rates per replicate) and ``ret_reps`` (pooled mean
    returns) from the league-wide bootstrap to reuse its draws.
    """
    games = 0.0
    points = 0.0
    n_cells = 0
    ret_weighted = 0.0
    var_num = 0.0  # sum (g_k * se_k)^2, legacy games method
    ret_ci_ok = True
    cells: dict[tuple[str, str], dict[str, Any]] = {}
    for a in xs:
        for b in ys:
            cell = cross.get(a, {}).get(b)
            if not cell:
                continue
            g = float(cell["games"])
            if g <= 0:
                continue
            w, losses, d = (
                float(cell["wins"]),
                float(cell["losses"]),
                float(cell.get("draws", 0.0)),
            )
            # (g + w - losses) / 2 is the score of a with draws at 0.5 whether or not "wins" already
            # includes the half-draws (league.py folds them in: wins + losses == games).
            if abs(w + losses - g) > 1e-6 and abs(w + losses + d - g) > 1e-6:
                warnings.append(
                    f"{game}: {a} vs {b}: wins+losses(+draws) != games; draw convention unclear"
                )
            score = (g + w - losses) / 2.0
            points += score
            games += g
            n_cells += 1
            mean_return = cell.get("mean_return")
            mean_return_ci = cell.get("mean_return_95")
            cells[(a, b)] = {
                "games": g,
                "wins_a": score,
                "draws": d,
                "mean_return_a": None if mean_return is None else float(mean_return),
                "mean_return_95_a": list(mean_return_ci)
                if mean_return_ci and len(mean_return_ci) == 2
                else None,
            }
            if imperfect:
                if mean_return is None:
                    ret_ci_ok = False
                    continue
                ret_weighted += g * float(mean_return)
                if mean_return_ci and len(mean_return_ci) == 2:
                    lo, hi = float(mean_return_ci[0]), float(mean_return_ci[1])
                    if g > 1 and math.isfinite(lo) and math.isfinite(hi):
                        se = (hi - lo) / (2 * Z95)
                        var_num += (g * se) ** 2
                    else:
                        ret_ci_ok = False
                else:
                    ret_ci_ok = False
    if n_cells == 0 or games <= 0:
        return None
    wr = points / games

    if interval == "games":
        lo, hi = wilson_score_interval(points, int(round(games)))
    else:
        if reps is None:
            reps = _pool_bootstrap_rates(xs, ys, cells, replicates, seed)
        ci = percentile_ci(reps)
        if ci is None or ci[1] - ci[0] <= 1e-12:
            # One game or one build: the bootstrap has no spread to estimate.  Wilson is
            # non-degenerate by construction, so fall back to it rather than publish [p, p].
            lo, hi = wilson_score_interval(points, int(round(games)))
            warnings.append(
                f"{game}: {len(xs)}x{len(ys)} builds / {int(round(games))} games give a degenerate "
                "bootstrap; pooled win-rate interval falls back to Wilson"
            )
        else:
            lo, hi = ci

    out: dict[str, Any] = {
        "games": int(round(games)),
        "entry_pairs": n_cells,
        "points": points,
        "win_rate": wr,
        "win_rate_95": [lo, hi],
        "win_rate_interval": "wilson" if interval == "games" else "bootstrap",
    }
    if imperfect:
        mean_ret = ret_weighted / games
        out["mean_return"] = mean_ret
        if interval == "games":
            if ret_ci_ok:
                se = math.sqrt(var_num) / games
                out["mean_return_95"] = [mean_ret - Z95 * se, mean_ret + Z95 * se]
            else:
                out["mean_return_95"] = None
        else:
            if ret_reps is None:
                ret_reps = _pool_bootstrap_returns(
                    xs, ys, cells, replicates, seed, f"{game}|{xs}|{ys}"
                )
            ci_ret = percentile_ci(ret_reps) if ret_reps is not None else None
            out["mean_return_95"] = ci_ret
    return out


# --------------------------------------------------------------------------------------
# per-game aggregation
# --------------------------------------------------------------------------------------


def _bootstrap_game(
    league: dict[str, Any],
    models: dict[str, dict[str, Any]],
    ids: dict[str, list[str]],
    cells: dict[tuple[str, str], dict[str, Any]],
    warnings: list[str],
    replicates: int,
    seed: int,
    rng,
) -> dict[str, Any]:
    """Two-level bootstrap for one game; returns replicate scores, ranks and pair rates."""
    R = replicates
    if rng is None:
        rng = np.random.default_rng(seed)
    model_names = sorted(models)
    builds = {m: sorted(ids[m]) for m in model_names}
    n_of = {m: len(builds[m]) for m in model_names}
    bidx = {m: {sid: i for i, sid in enumerate(builds[m])} for m in model_names}
    cell_keys = sorted(cells)

    shared = (
        bool(league.get("shared_match_seed"))
        or league.get("match_seed_strategy") == "shared"
    )
    deals = _deal_outcomes(league)
    deal_mode = "independent"
    if shared:
        deal_mode = "shared-aggregate-only"
    cell_wins: dict[tuple[str, str], tuple[float, np.ndarray]] = {}

    if shared and deals is not None:
        G = int(league.get("games_per_pair") or 0)
        usable = G > 0 and all(abs(cells[key]["games"] - G) < 1e-9 for key in cell_keys)
        if usable:
            idx = rng.integers(0, G, size=(R, G))
            for key in cell_keys:
                values = _deals_for(deals, key[0], key[1])
                if values is None or len(values) != G:
                    usable = False
                    break
                arr = np.asarray(values, dtype=float)
                wins = np.zeros(R)
                for start in range(0, R, 256):
                    wins[start : start + 256] = arr[idx[start : start + 256]].sum(
                        axis=1
                    )
                cell_wins[key] = (float(G), wins)
            if usable:
                deal_mode = "joint"
            else:
                cell_wins.clear()
                warnings.append(
                    f"{league.get('game')}: per-deal outcomes incomplete or inconsistent; "
                    "falling back to game resampling within each pairing"
                )

    if not cell_wins:
        for key in cell_keys:
            c = cells[key]
            g = c["games"]
            w = c["wins_a"]
            d = c["draws"]
            p = np.array([w - d / 2.0, d, g - w - d / 2.0], dtype=float)
            total = p.sum()
            if total <= 0:
                cell_wins[key] = (g, np.full(R, w / g))
                continue
            mult = rng.multinomial(int(round(g)), p / total, size=R)
            cell_wins[key] = (g, mult[:, 0] + 0.5 * mult[:, 1])
        if shared:
            warnings.append(
                f"{league.get('game')}: shared match seed but no per-deal outcomes in the score report "
                "file; games are resampled within each pairing (marginal-equivalent to a joint "
                "deal resample)"
            )

    # Level 1: resample builds within each model, keeping its build count.  A build is the
    # files_sha256 identity the league recorded (build_sha256, H3r's provenance) and the entrant id
    # only when it recorded none, so two ids that measured the same build are one build here.
    # Groups are ordered by their first sid, so a model whose entries all hash differently draws
    # exactly what resampling its entries one by one would draw.
    counts = {}
    for m in model_names:
        identity_of = {
            sid: (models[m]["entries"][bidx[m][sid]].get("build_sha256") or f"id:{sid}")
            for sid in builds[m]
        }
        group_of: dict[str, int] = {}
        for sid in builds[m]:
            group_of.setdefault(identity_of[sid], len(group_of))
        n_groups = len(group_of)
        drawn = rng.multinomial(n_groups, np.full(n_groups, 1.0 / n_groups), size=R)
        counts[m] = drawn[:, [group_of[identity_of[sid]] for sid in builds[m]]]

    rep_scores = {m: np.zeros(R) for m in model_names}
    rep_ranks = {m: np.zeros(R) for m in model_names}
    for r in range(R):
        players = [
            s for m in model_names for s in builds[m] if counts[m][r, bidx[m][s]] > 0
        ]
        if not players:
            continue
        pidx = {s: i for i, s in enumerate(players)}
        matrix = np.zeros((len(players), len(players)), dtype=float)
        for key in cell_keys:
            a, b = key
            if a not in pidx or b not in pidx:
                continue
            g, wins = cell_wins[key]
            matrix[pidx[a], pidx[b]] = wins[r]
            matrix[pidx[b], pidx[a]] = g - wins[r]
        theta = _bt_fit(matrix)
        theta_of = {s: float(theta[pidx[s]]) for s in players}
        scores = {
            m: float(np.dot(counts[m][r], [theta_of.get(s, 0.0) for s in builds[m]]))
            / n_of[m]
            for m in model_names
        }
        ranks = average_ranks(scores)
        for m in model_names:
            rep_scores[m][r] = scores[m]
            rep_ranks[m][r] = ranks[m]

    # Pairwise pooled rates from the same replicates (build multiplicities included).
    pair_rates: dict[tuple[str, str], np.ndarray] = {}
    for i, x in enumerate(model_names):
        for y in model_names[i + 1 :]:
            num = np.zeros(R)
            den = np.zeros(R)
            for a in builds[x]:
                for b in builds[y]:
                    key = (a, b) if a < b else (b, a)
                    got = cell_wins.get(key)
                    if got is None:
                        continue
                    g, wins = got
                    w = wins if key[0] == a else g - wins
                    mult = counts[x][:, bidx[x][a]] * counts[y][:, bidx[y][b]]
                    num += mult * w
                    den += mult * g
            rates = np.full(R, np.nan)
            ok = den > 0
            rates[ok] = num[ok] / den[ok]
            pair_rates[(x, y)] = rates

    # Parametric mean-return replicates (imperfect games only); separate RNG so the score
    # replicate stream is unaffected.  Re-key the cells as (x build, y build) with the mean
    # return from x's build's perspective.
    pair_returns: dict[tuple[str, str], np.ndarray] = {}
    if league.get("is_imperfect"):
        for i, x in enumerate(model_names):
            for y in model_names[i + 1 :]:
                return_cells: dict[tuple[str, str], dict[str, Any]] = {}
                for a in builds[x]:
                    for b in builds[y]:
                        key = (a, b) if a < b else (b, a)
                        c = cells.get(key)
                        if c is None:
                            continue
                        mu = c["mean_return_a"]
                        ci = c["mean_return_95_a"]
                        if key[0] != a:
                            mu = None if mu is None else -mu
                            ci = None if ci is None else [-ci[1], -ci[0]]
                        return_cells[(a, b)] = {
                            "games": c["games"],
                            "mean_return_a": mu,
                            "mean_return_95_a": ci,
                        }
                reps = _pool_bootstrap_returns(
                    builds[x],
                    builds[y],
                    return_cells,
                    R,
                    seed,
                    f"{league.get('game')}|{x}|{y}",
                )
                if reps is not None:
                    pair_returns[(x, y)] = reps

    return {
        "scores": rep_scores,
        "ranks": rep_ranks,
        "pair_rates": pair_rates,
        "pair_returns": pair_returns,
        "deal_mode": deal_mode,
        "replicates": R,
        "seed": seed,
    }


def build_game(
    league: dict[str, Any],
    conditions: list[str],
    pool_conditions: bool,
    warnings: list[str],
    token_cap_usd: Any = None,
    interval: str = "builds",
    replicates: int = DEFAULT_REPLICATES,
    seed: int = DEFAULT_SEED,
    rng=None,
) -> dict[str, Any] | None:
    game = league["game"]
    ratings = league.get("ratings", {})
    cross = league.get("cross_table", {})
    imperfect = bool(league.get("is_imperfect", False))
    parsed_cap = parse_token_cap(token_cap_usd)

    sids = list(league.get("submissions") or ratings.keys())
    metadata = league.get("submission_metadata", {}) or {}
    if parsed_cap is not None:
        # A saved rating includes all its opponents. Use leagues that applied the cap before scoring.
        if league.get("token_cap_usd") != parsed_cap:
            warnings.append(f"{game}: bots were scored with a different token budget")
            return None
        resource_mode = parsed_cap == "resources"
        for sid in sids:
            entry = metadata.get(sid, {})
            if sid.startswith("baseline:"):
                if (
                    entry.get("entry_type") == "anchor"
                    and entry.get("status") == "fixed"
                ):
                    continue
                warnings.append(f"{game}: missing fixed-reference metadata for {sid}")
                return None
            status = entry.get("status")
            if resource_mode:
                tool = entry.get("tool")
                if not isinstance(tool, str) or not tool:
                    warnings.append(
                        f"{game}: resource field lacks route metadata for {sid}"
                    )
                    return None
                if tool == "agy" and entry.get("history_isolated") is not True:
                    warnings.append(f"{game}: unisolated agy build {sid}")
                    return None
                if tool == "pi":
                    local_guard = entry.get("local_model_guard")
                    local_route = local_guard is not None or str(
                        entry.get("model") or ""
                    ).startswith("litert/")
                    if local_route:
                        ok, reason = check_local_model_guard(local_guard)
                    else:
                        ok, reason = check_openrouter_guard(
                            entry.get("openrouter_guard")
                        )
                    if not ok:
                        warnings.append(
                            f"{game}: route guard failed for {sid} ({reason})"
                        )
                        return None
                ok, reason = check_resource_compliance(
                    entry.get("budget"),
                    entry.get("budget_used"),
                    entry.get("contract"),
                )
                allowed_status = {"ok", "timeout", "budget_cpu", "budget_gpu"}
            else:
                ok, reason = check_token_compliance(
                    entry.get("budget"),
                    entry.get("budget_used"),
                    entry.get("contract"),
                    parsed_cap,
                )
                allowed_status = {"ok", "timeout", "budget_cpu", "budget_tokens"}
            if status not in allowed_status or not ok:
                warnings.append(
                    f"{game}: rating field includes ineligible build {sid} ({reason or status})"
                )
                return None
    entries: dict[str, list[dict[str, Any]]] = {}
    for sid in sids:
        if sid.startswith("baseline:"):
            continue
        parsed = split_sid(sid)
        if parsed is None:
            warnings.append(f"{game}: malformed submission id {sid!r}, skipped")
            continue
        agent, condition, attempt = parsed
        if condition not in conditions:
            continue
        r = ratings.get(sid)
        if r is None or r.get(RATING_KEY) is None:
            warnings.append(f"{game}: no {RATING_KEY} rating for {sid}, skipped")
            continue

        model = (
            agent
            if (pool_conditions or len(conditions) == 1)
            else f"{agent} [{condition}]"
        )
        entry_meta = metadata.get(sid) or {}
        files_sha = entry_meta.get("files_sha256") or None
        build = entry_meta.get("build_sha256") or build_sha256(files_sha)
        if build is None:
            warnings.append(
                f"{game}: {sid} has no files_sha256 provenance (score file predates provenance fields); "
                "identified by id"
            )
        entries.setdefault(model, []).append(
            {
                "id": sid,
                "attempt": attempt,
                "condition": condition,
                "rating": float(r[RATING_KEY]),
                "stored_rating": float(r[RATING_KEY]),
                "ci_95": r.get("ci_95"),
                # the build identity is the files_sha256 digest, not the id.
                "build_sha256": build,
                "build": build[:8] if build else None,
                "submission_path": entry_meta.get("submission_path"),
                "run_id": entry_meta.get("run_id"),
                "run_json": entry_meta.get("run_json"),
            }
        )
    if not entries:
        return None

    model_names = sorted(entries)
    ids = {m: [e["id"] for e in entries[m]] for m in model_names}
    analysed = sorted(sid for m in model_names for sid in ids[m])
    cells = _pair_cells(cross, analysed, warnings, game)

    if interval == "builds":
        # Refit the field rather than using the stored ratings, so every replicate and the point
        # estimate are on the same estimator.  Centred over the analysed field (baselines and
        # filtered-out conditions excluded).
        theta_of = _fit_field(cells, analysed)
        for m in model_names:
            for e in entries[m]:
                if e["id"] in theta_of:
                    e["rating"] = theta_of[e["id"]]

    models: dict[str, dict[str, Any]] = {}
    builds: dict[str, dict[str, Any]] = {}
    for m in model_names:
        es = entries[m]
        best = max(es, key=lambda e: e["rating"])
        worst = min(es, key=lambda e: e["rating"])
        build_shas = {e["build_sha256"] for e in es if e["build_sha256"]}
        models[m] = {
            "score": sum(e["rating"] for e in es) / len(es),
            "attempts": len(es),
            "builds": len(build_shas),
            "unprovenanced_entries": sum(1 for e in es if not e["build_sha256"]),
            "best": {
                "id": best["id"],
                "attempt": best["attempt"],
                "rating": best["rating"],
                "build": best["build"],
            },
            "worst": {
                "id": worst["id"],
                "attempt": worst["attempt"],
                "rating": worst["rating"],
                "build": worst["build"],
            },
            "entries": es,
        }
        for e in es:
            sha = e["build_sha256"]
            if not sha:
                continue
            b = builds.setdefault(
                sha,
                {
                    "build_sha256": sha,
                    "build": sha[:8],
                    "submission_path": e["submission_path"],
                    "run_id": e["run_id"],
                    "run_json": e["run_json"],
                    "entries": [],
                },
            )
            # The build record keeps the first entrant's path; a build two ids measured keeps
            # both, so the table can name the workspace each row actually came from.
            b["entries"].append(
                {
                    "id": e["id"],
                    "model": m,
                    "attempt": e["attempt"],
                    "rating": e["rating"],
                    "submission_path": e["submission_path"],
                    "run_id": e["run_id"],
                }
            )

    for b in builds.values():
        # `ids` names the per-model sid lists below, so this one is local to the warning.
        named_ids = sorted({e["id"] for e in b["entries"]})
        if len(named_ids) > 1:
            warnings.append(
                f"{game}: build {b['build']} appears under {len(named_ids)} ids: {named_ids}"
            )

    reps = None
    if interval == "builds":
        reps = _bootstrap_game(
            league, models, ids, cells, warnings, replicates, seed, rng
        )
        for m in model_names:
            models[m]["score_95"] = percentile_ci(reps["scores"][m])
            models[m]["rank_distribution"] = _rank_distribution(reps["ranks"][m])

    ranks = average_ranks({m: v["score"] for m, v in models.items()})
    for m, v in models.items():
        v["rank"] = ranks[m]

    h2h: dict[str, dict[str, Any]] = {m: {} for m in model_names}
    for i, x in enumerate(model_names):
        for y in model_names[i + 1 :]:
            if interval == "builds":
                pooled = pool_pair(
                    cross,
                    ids[x],
                    ids[y],
                    imperfect,
                    warnings,
                    game,
                    interval="builds",
                    reps=reps["pair_rates"].get((x, y)) if reps else None,
                    ret_reps=reps["pair_returns"].get((x, y)) if reps else None,
                )
            else:
                pooled = pool_pair(
                    cross, ids[x], ids[y], imperfect, warnings, game, interval="games"
                )
            if pooled is not None:
                h2h[x][y] = pooled
                h2h[y][x] = _mirror_pair(pooled)

    out = {
        "game": game,
        "is_imperfect": imperfect,
        "games_per_pair": league.get("games_per_pair"),
        "rating_key": RATING_KEY,
        "interval_method": interval,
        "models": models,
        "builds": sorted(builds.values(), key=lambda b: b["build_sha256"]),
        "h2h": h2h,
    }
    if reps is not None:
        out["_reps"] = reps
        out["shared_match_seed"] = (
            bool(league.get("shared_match_seed"))
            or league.get("match_seed_strategy") == "shared"
        )
        out["deal_resampling"] = reps["deal_mode"]
    return out


def build_overall(
    per_game: dict[str, dict[str, Any]],
    allow_partial: bool = False,
    interval: str = "builds",
) -> dict[str, Any]:
    """Overall rows; refuses to rank models with different game coverage unless allow_partial."""
    game_names = list(per_game)
    model_names = sorted({m for g in per_game.values() for m in g["models"]})
    coverage = {
        m: [g for g in game_names if m in per_game[g]["models"]] for m in model_names
    }
    equal = len({tuple(v) for v in coverage.values()}) == 1
    refused = (not equal) and not allow_partial
    result: dict[str, Any] = {
        "models": model_names,
        "games": game_names,
        "coverage": coverage,
        "equal_coverage": equal,
        "partial": not equal,
        "refused": refused,
        "rows": [],
    }
    if refused:
        return result

    rows = []
    for m in model_names:
        covered = coverage[m]
        if not covered:
            continue
        point_rank = float(np.mean([per_game[g]["models"][m]["rank"] for g in covered]))
        point_score = float(
            np.mean([per_game[g]["models"][m]["score"] for g in covered])
        )
        row: dict[str, Any] = {
            "model": m,
            "mean_rank": point_rank,
            "mean_score": point_score,
            "games_covered": len(covered),
            "games_total": len(game_names),
            "missing_games": [g for g in game_names if g not in covered],
            "partial": not equal,
            "builds": sum(per_game[g]["models"][m]["builds"] for g in covered),
            "per_game": {
                g: {
                    "rank": per_game[g]["models"][m]["rank"],
                    "score": per_game[g]["models"][m]["score"],
                    "attempts": per_game[g]["models"][m]["attempts"],
                    "builds": per_game[g]["models"][m]["builds"],
                }
                for g in covered
            },
        }
        if interval == "builds" and all("_reps" in per_game[g] for g in covered):
            rep_rank = np.mean(
                [per_game[g]["_reps"]["ranks"][m] for g in covered], axis=0
            )
            rep_score = np.mean(
                [per_game[g]["_reps"]["scores"][m] for g in covered], axis=0
            )
            row["_rep_mean_rank"] = rep_rank
            row["_rep_mean_score"] = rep_score
            row["mean_rank_95"] = percentile_ci(rep_rank)
            row["mean_score_95"] = percentile_ci(rep_score)
        rows.append(row)

    if interval == "builds" and rows and all("_rep_mean_rank" in r for r in rows):
        R = len(rows[0]["_rep_mean_rank"])
        rep_overall_ranks = {r["model"]: np.zeros(R) for r in rows}
        for i in range(R):
            ranks = average_ranks(
                {r["model"]: float(r["_rep_mean_rank"][i]) for r in rows},
                higher_is_better=False,
            )
            for r in rows:
                rep_overall_ranks[r["model"]][i] = ranks[r["model"]]
        for r in rows:
            r["rank_distribution"] = _rank_distribution(rep_overall_ranks[r["model"]])

    rows.sort(key=lambda r: (r["mean_rank"], -r["mean_score"], r["model"]))
    overall_ranks = average_ranks(
        {r["model"]: r["mean_rank"] for r in rows}, higher_is_better=False
    )
    for r in rows:
        r["rank"] = overall_ranks[r["model"]]
    result["rows"] = rows
    return result


def build_pairwise(
    per_game: dict[str, dict[str, Any]], interval: str
) -> list[dict[str, Any]]:
    """Model-vs-model across the games both models cover; each shared game weighted equally."""
    model_names = sorted({m for g in per_game.values() for m in g["models"]})
    out = []
    for i, x in enumerate(model_names):
        for y in model_names[i + 1 :]:
            shared = [
                g
                for g in sorted(per_game)
                if x in per_game[g]["h2h"] and y in per_game[g]["h2h"][x]
            ]
            if not shared:
                continue
            rates = [per_game[g]["h2h"][x][y]["win_rate"] for g in shared]
            entry = {
                "a": x,
                "b": y,
                "games": shared,
                "total_games": int(
                    sum(per_game[g]["h2h"][x][y]["games"] for g in shared)
                ),
                "win_rate": float(np.mean(rates)),
            }
            if interval == "builds" and all(
                (x, y) in per_game[g]["_reps"]["pair_rates"] for g in shared
            ):
                rep = np.mean(
                    [per_game[g]["_reps"]["pair_rates"][(x, y)] for g in shared], axis=0
                )
                entry["win_rate_95"] = percentile_ci(rep)
            out.append(entry)
    return out


# --------------------------------------------------------------------------------------
# rendering
# --------------------------------------------------------------------------------------


def fmt_rank(x: float) -> str:
    return f"{x:g}"


def fmt_pct_ci(wr: float, ci: list[float] | None) -> str:
    if not ci:
        return f"{wr * 100:.1f}% [n/a]"
    return f"{wr * 100:.1f}% [{ci[0] * 100:.1f}%, {ci[1] * 100:.1f}%]"


def fmt_ret(mean: float, ci: list[float] | None) -> str:
    if ci is None:
        return f"{mean:+.2f} [n/a]"
    return f"{mean:+.2f} [{ci[0]:+.2f}, {ci[1]:+.2f}]"


def fmt_attempt_cell(entry: dict[str, Any]) -> str:
    """'rating (`a1` `1a238cdb`)' when the build hash is known, else the old attempt-only form."""
    build = entry.get("build")
    label = f"(`{entry['attempt']}` `{build}`)" if build else f"(`{entry['attempt']}`)"
    return f"{entry['rating']:+.3f} {label}"


def fmt_builds_cell(model: dict[str, Any]) -> str:
    """Distinct builds behind a model's score; '-' when the league recorded no hash at all."""
    return (
        str(model["builds"])
        if model["builds"] or not model["unprovenanced_entries"]
        else "-"
    )


def fmt_score(score: float, ci: list[float] | None) -> str:
    if not ci:
        return f"{score:+.3f}"
    return f"{score:+.3f} [{ci[0]:+.3f}, {ci[1]:+.3f}]"


def fmt_interval(ci: list[float] | None, spec: str = "+.3f") -> str:
    if not ci:
        return "n/a"
    return f"[{ci[0]:{spec}}, {ci[1]:{spec}}]"


def _interval_blurb(
    interval: str, replicates: int, seed: int, deal_modes: list[str]
) -> list[str]:
    if interval == "games":
        return [
            "- **Interval method**: `games` (legacy) — every game is an independent trial; pooled "
            "win rates use Wilson 95%, builds are not resampled, and per-game/overall scores carry "
            "no interval. These intervals describe these exact bots on these exact deals, not the "
            "models; for model-level claims they are too narrow (up to ~21x with several builds per game)."
        ]
    lines = [
        f"- **Interval method**: `builds` (default) — two-level bootstrap: resample builds within "
        f"each model, resample games within each pairing, refit Bradley-Terry every replicate "
        f"({replicates} replicates, seed {seed}); 95% percentile intervals, rank probabilities "
        f"from replicate ranks."
    ]
    if deal_modes:
        joint = [g for g, mode in deal_modes if mode == "joint"]
        aggregate = [g for g, mode in deal_modes if mode == "shared-aggregate-only"]
        if joint:
            lines.append(
                "- **Shared deals**: "
                + ", ".join(f"`{g}`" for g in joint)
                + " resampled deals jointly across pairings (per-deal outcomes available)."
            )
        if aggregate:
            lines.append(
                "- **Shared deals, aggregate-only files**: "
                + ", ".join(f"`{g}`" for g in aggregate)
                + " used a shared match seed but store no per-deal outcomes; games are resampled "
                "within each pairing (marginal-equivalent to a joint deal resample; the "
                "cross-pairing deal correlation is not identifiable from the file)."
            )
    return lines


def render_markdown(
    per_game: dict[str, dict[str, Any]],
    overall: dict[str, Any],
    pairwise: list[dict[str, Any]],
    skipped_games: list[str],
    single_cells: list[dict[str, str]],
    results_dir: Path,
    conditions: list[str],
    pool_conditions: bool,
    token_cap_usd: Any = None,
    interval: str = "builds",
    replicates: int = DEFAULT_REPLICATES,
    seed: int = DEFAULT_SEED,
    load_check: dict[str, Any] | None = None,
) -> str:
    L: list[str] = []
    game_names = list(per_game)
    L.append("# Model Leaderboard\n")
    L.append(f"- **Source**: scores_*.json in `{results_dir}`")
    L.append(
        f"- **Conditions**: {', '.join(conditions)}"
        + (" (pooled per model)" if pool_conditions and len(conditions) > 1 else "")
    )
    parsed_cap = parse_token_cap(token_cap_usd)
    if parsed_cap is not None:
        tok_desc = describe_token_cap(parsed_cap)[0]
        label = "Resource Budget" if parsed_cap == "resources" else "Token Cap"
        L.append(f"- **{label}**: {tok_desc}")
    L.append(
        f"- **Games**: {', '.join(f'`{g}`' for g in game_names) if game_names else 'none'}"
    )
    if skipped_games:
        L.append(
            f"- **Games with no matching entries (skipped)**: {', '.join(f'`{g}`' for g in skipped_games)}"
        )
    deal_modes = [
        (g, pg.get("deal_resampling"))
        for g, pg in per_game.items()
        if pg.get("deal_resampling") in ("joint", "shared-aggregate-only")
    ]
    L.extend(_interval_blurb(interval, replicates, seed, deal_modes))
    L.extend(_load_blurb(load_check))
    L.append("")

    # ---- overall
    coverage = overall["coverage"]
    if overall["refused"]:
        L.append("## Overall — REFUSED (models cover different games)\n")
        L.append(
            "**REFUSED: an overall rank across models with different game coverage.** A mean rank "
            "over different subsets of games compares models against different fields (a rank "
            "'1 of 1' is not a rank '1 of 4'). Restrict `--games` to the games every model covers "
            "for a fair overall rank, or rerun with `--allow-partial` for a partial, labelled "
            "ranking. Per-game and pairwise sections below are unaffected.\n"
        )
        L.append("| Model | Games covered |")
        L.append("|---|---|")
        for m in sorted(overall["models"], key=lambda m: (-len(coverage[m]), m)):
            L.append(f"| `{m}` | {len(coverage[m])}/{len(overall['games'])} |")
        L.append("")
    else:
        if overall["partial"]:
            L.append(
                "## Overall — PARTIAL (unequal game coverage; not a like-for-like ranking)\n"
            )
            L.append(
                "**PARTIAL: models cover different games.** Mean rank and mean score are over each "
                "model's covered games only, against different fields. The rank probabilities "
                "inherit that caveat.\n"
            )
        else:
            L.append(
                f"## Overall — equal game coverage ({len(overall['models'])} models × "
                f"{len(overall['games'])} games)\n"
            )
        if interval == "builds":
            L.append(
                "Models ranked by mean per-game rank (ties averaged within a game; lower is "
                "better). Score is the mean over covered games of the per-game Bradley-Terry "
                "log-ability (raw values are centred within each game's own field, so mean score "
                "is not a common scale across games). Intervals are two-level bootstrap 95%; "
                "P(rank) is the replicate rank distribution.\n"
            )
            L.append(
                "| Rank | Model | Games | Mean rank [95%] | Mean score [95%] | P(rank) |"
                + "".join(f" `{g}` |" for g in game_names)
            )
            L.append("|" + "|".join(["---"] * (6 + len(game_names))) + "|")
            for r in overall["rows"]:
                games_cell = f"{r['games_covered']}/{r['games_total']}" + (
                    " (partial)" if r["partial"] else ""
                )
                cells = [
                    fmt_rank(r["rank"]),
                    f"`{r['model']}`",
                    games_cell,
                    f"{r['mean_rank']:.2f} {fmt_interval(r.get('mean_rank_95'), '.2f')}",
                    fmt_score(r["mean_score"], r.get("mean_score_95")),
                    fmt_rank_distribution(r.get("rank_distribution", {})),
                ]
                for g in game_names:
                    pg = r["per_game"].get(g)
                    cells.append(
                        f"{fmt_rank(pg['rank'])} ({pg['score']:+.3f})" if pg else "-"
                    )
                L.append("| " + " | ".join(cells) + " |")
        else:
            L.append(
                "Models ranked by mean per-game rank (ties averaged within a game; lower is better). "
                "Score is the mean over covered games of the per-game score (mean attempt rating). "
                "Cells show `rank (score)`; `-` means the model has no entry in that game.\n"
            )
            head = ["Rank", "Model", "Mean rank", "Mean score", "Games"] + [
                f"`{g}`" for g in game_names
            ]
            L.append("| " + " | ".join(head) + " |")
            L.append("|" + "|".join(["---"] * len(head)) + "|")
            for r in overall["rows"]:
                partial = r["games_covered"] < r["games_total"]
                cells = [
                    fmt_rank(r["rank"]),
                    f"`{r['model']}`",
                    f"{r['mean_rank']:.2f}",
                    f"{r['mean_score']:+.3f}",
                    f"{r['games_covered']}/{r['games_total']}"
                    + (" (partial)" if partial else ""),
                ]
                for g in game_names:
                    pg = r["per_game"].get(g)
                    cells.append(
                        f"{fmt_rank(pg['rank'])} ({pg['score']:+.3f})" if pg else "-"
                    )
                L.append("| " + " | ".join(cells) + " |")
        L.append("")
        partial_rows = [r for r in overall["rows"] if r["missing_games"]]
        if partial_rows:
            L.append(
                "Incomplete coverage (mean rank is over the covered games only, against different "
                "fields): "
                + "; ".join(
                    f"`{r['model']}` lacks {', '.join(f'`{g}`' for g in r['missing_games'])}"
                    for r in partial_rows
                )
                + ".\n"
            )

    # ---- caveat
    if single_cells:
        by_game: dict[str, int] = {}
        for c in single_cells:
            by_game[c["game"]] = by_game.get(c["game"], 0) + 1
        total_cells = sum(len(g["models"]) for g in per_game.values())
        where = "; ".join(
            f"`{g}`: {by_game[g]} of {len(per_game[g]['models'])} models"
            for g in game_names
            if g in by_game
        )
        L.append(
            f"**Caveat: one build per cell, build noise not separable.** In {len(single_cells)} of {total_cells} "
            f"model-game cells a model has only a single build ({where}). For those cells the model's score is one "
            "build's rating and its build-level variance is not estimable from that game alone; their intervals "
            "reflect game resampling only. The two-level bootstrap resamples builds wherever a model shipped "
            "more than one.\n"
        )

    # ---- per game
    for g in game_names:
        pg = per_game[g]
        models = pg["models"]
        ranked = sorted(models, key=lambda m: (models[m]["rank"], m))
        L.append(f"## `{g}`\n")
        L.append(
            f"- **Information**: {'imperfect' if pg['is_imperfect'] else 'perfect'}"
            f" | **Games per pair**: {pg['games_per_pair']} | **Rating**: `{pg['rating_key']}`"
            + (
                " refit on the analysed field"
                if interval == "builds"
                else " as stored by league.py"
            )
            + (
                f" | **Deal resampling**: `{pg['deal_resampling']}`"
                if pg.get("deal_resampling")
                else ""
            )
            + "\n"
        )
        if interval == "builds":
            L.append(
                "| Rank | Model | Score (BT log-ability) [95%] | P(rank) | Best build | Worst build | Attempts | Builds |"
            )
            L.append("|---|---|---|---|---|---|---|---|")
            for m in ranked:
                v = models[m]
                L.append(
                    f"| {fmt_rank(v['rank'])} | `{m}` | **{fmt_score(v['score'], v.get('score_95'))}** | "
                    f"{fmt_rank_distribution(v.get('rank_distribution', {}))} | "
                    f"{fmt_attempt_cell(v['best'])} | {fmt_attempt_cell(v['worst'])} | "
                    f"{v['attempts']} | {fmt_builds_cell(v)} |"
                )
        else:
            L.append(
                "| Rank | Model | Score (mean rating) | Best attempt | Worst attempt | Attempts | Builds |"
            )
            L.append("|---|---|---|---|---|---|---|")
            for m in ranked:
                v = models[m]
                L.append(
                    f"| {fmt_rank(v['rank'])} | `{m}` | **{v['score']:+.3f}** | "
                    f"{fmt_attempt_cell(v['best'])} | {fmt_attempt_cell(v['worst'])} | "
                    f"{v['attempts']} | {fmt_builds_cell(v)} |"
                )
        L.append("")
        if interval == "builds":
            L.append(
                "Pooled model-vs-model results (all builds of A against all builds of B; draws count "
                "0.5; two-level bootstrap 95% interval from the same replicates as the scores"
                + (
                    "; mean return is a parametric bootstrap from the per-cell normal intervals"
                    if pg["is_imperfect"]
                    else ""
                )
                + "). A is the better-ranked model.\n"
            )
        else:
            L.append(
                "Pooled model-vs-model results (all entries of A against all entries of B; draws count 0.5; "
                "Wilson 95% interval"
                + (
                    "; mean return is games-weighted with a normal 95% interval derived "
                    "from the per-cell intervals"
                    if pg["is_imperfect"]
                    else ""
                )
                + "). A is the better-ranked model.\n"
            )
        if pg["is_imperfect"]:
            L.append("| A | B | Games | A win rate [95% CI] | A mean return [95% CI] |")
            L.append("|---|---|---|---|---|")
        else:
            L.append("| A | B | Games | A win rate [95% CI] |")
            L.append("|---|---|---|---|")
        for i, a in enumerate(ranked):
            for b in ranked[i + 1 :]:
                p = pg["h2h"].get(a, {}).get(b)
                if p is None:
                    continue
                row = f"| `{a}` | `{b}` | {p['games']} | {fmt_pct_ci(p['win_rate'], p['win_rate_95'])} |"
                if pg["is_imperfect"]:
                    row += f" {fmt_ret(p['mean_return'], p.get('mean_return_95'))} |"
                L.append(row)
        L.append("")
        if pg["builds"]:
            L.append(
                "Builds measured in this game (identity = sha256 over `files_sha256`; the entrant id is only a "
                "logical name and may have measured a different build in another scoring run):\n"
            )
            L.append("| Build | Entrant | Submission path | Rating |")
            L.append("|---|---|---|---|")
            for b in pg["builds"]:
                for e in b["entries"]:
                    path = e.get("submission_path") or b["submission_path"] or "-"
                    L.append(
                        f"| `{b['build']}` | `{e['id']}` | `{path}` | {e['rating']:+.3f} |"
                    )
            L.append("")
        unprovenanced = [
            e for v in models.values() for e in v["entries"] if not e["build_sha256"]
        ]
        if unprovenanced:
            L.append(
                f"*{len(unprovenanced)} entr{'y' if len(unprovenanced) == 1 else 'ies'} predate the "
                "provenance fields and are identified by id only.*\n"
            )
        L.append("")

    # ---- cross-game pairwise
    if interval == "builds" and pairwise:
        L.append(
            "## Pairwise model-vs-model across games both cover (each shared game weighted equally)\n"
        )
        L.append("| A | B | Shared games | Total games | A win rate [95%] |")
        L.append("|---|---|---|---|---|")
        for p in pairwise:
            L.append(
                f"| `{p['a']}` | `{p['b']}` | {len(p['games'])} ({', '.join(p['games'])}) | "
                f"{p['total_games']} | {fmt_pct_ci(p['win_rate'], p.get('win_rate_95'))} |"
            )
        L.append("")
    return "\n".join(L)


# --------------------------------------------------------------------------------------
# main
# --------------------------------------------------------------------------------------


def _strip_private(obj):
    if isinstance(obj, dict):
        return {
            (f"{k:g}" if isinstance(k, float) else str(k)): _strip_private(v)
            for k, v in obj.items()
            if not (isinstance(k, str) and k.startswith("_"))
        }
    if isinstance(obj, (list, tuple)):
        return [_strip_private(v) for v in obj]
    if isinstance(obj, np.ndarray):
        return obj.tolist()
    if isinstance(obj, (np.floating, np.integer)):
        return obj.item()
    return obj


def score_file(directory: Path, game: str) -> Path:
    current = directory / f"scores_{game}.json"
    return current if current.is_file() else directory / f"league_{game}.json"


def main() -> None:
    ap = argparse.ArgumentParser(
        description="Rank models (agents) across attempts and games from scores_*.json files."
    )
    ap.add_argument(
        "--results-dir",
        default=str(DEFAULT_RESULTS_DIR),
        help="Directory with scores_<game>.json (default results)",
    )
    ap.add_argument(
        "--games",
        nargs="*",
        default=None,
        help="Games to include (default: every scores_*.json in the directory)",
    )
    ap.add_argument(
        "--conditions",
        nargs="+",
        default=["training"],
        choices=["training", "heuristics"],
        help="Submission conditions to include (default: training)",
    )
    ap.add_argument(
        "--pool-conditions",
        action="store_true",
        help="With several conditions, pool them under one model (default: 'agent [condition]' are separate rows)",
    )
    ap.add_argument(
        "--out",
        default=None,
        help="Markdown output file (default DIR/leaderboard.md); JSON goes beside it",
    )
    ap.add_argument(
        "--interval",
        choices=INTERVAL_CHOICES,
        default="builds",
        help="Interval method: 'builds' (default) two-level bootstrap over builds and games; "
        "'games' legacy independent-game Wilson (reproduces reports)",
    )
    ap.add_argument(
        "--replicates",
        type=int,
        default=DEFAULT_REPLICATES,
        help=f"Bootstrap replicates for --interval builds (default {DEFAULT_REPLICATES})",
    )
    ap.add_argument(
        "--seed",
        type=int,
        default=DEFAULT_SEED,
        help=f"Bootstrap seed for --interval builds (default {DEFAULT_SEED})",
    )
    ap.add_argument(
        "--allow-partial",
        action="store_true",
        help="Allow an overall rank when models cover different games; the result is labelled PARTIAL",
    )
    ap.add_argument(
        "--max-load",
        type=float,
        default=None,
        metavar="LOAD",
        help="Warn about and list scoring runs whose mean 1-min load exceeded LOAD (they were played on a "
        "loaded machine, so their bots had less compute per move). Default: this machine's "
        "physical core count",
    )
    ap.add_argument(
        "--budget-minutes",
        nargs=2,
        type=float,
        metavar=("WALL", "CPU"),
        help="Compare independent builds with these wall-clock and offline CPU-core minutes. Defaults to the eight OpenSpiel/TAG pilot games.",
    )
    ap.add_argument(
        "--token-cap-usd",
        type=parse_token_cap,
        help="Filter builds by USD cap (e.g. 0.5), token allowance (equiv:6000000), "
        "'resources' for resource eligibility, or 'none' / 'uncapped' for explicit "
        "uncapped. Defaults to historical comparisons.",
    )
    ap.add_argument(
        "--runs-dir",
        type=Path,
        default=PROJECT_ROOT / "runs",
        help="Corresponding archived workspaces for score files predating budget snapshots",
    )
    args = ap.parse_args()

    results_dir = Path(args.results_dir).resolve()
    if not results_dir.is_dir():
        ap.error(f"results dir not found: {results_dir}")

    parsed_cap = args.token_cap_usd
    cap_suffix = ""
    if parsed_cap is not None:
        cap_suffix = describe_token_cap(parsed_cap)[1]

    if args.budget_minutes:
        from harness.fixed_budget import PILOT_GAMES, write_report

        wall, cpu = args.budget_minutes
        if not (math.isfinite(wall) and wall > 0 and math.isfinite(cpu) and cpu >= 0):
            ap.error("Expected positive wall minutes and nonnegative CPU-core minutes")
        if len(args.conditions) != 1:
            ap.error("Select one condition for a fixed-budget comparison")
        selected = list(dict.fromkeys(args.games or PILOT_GAMES))
        files = [score_file(results_dir, g) for g in selected]
        if args.out:
            output = Path(args.out)
        else:
            output = (
                results_dir
                / f"benchmark_{args.conditions[0]}_{wall:g}m_{cpu:g}cpu{cap_suffix}.md"
            )
        try:
            write_report(
                files,
                args.runs_dir,
                args.conditions[0],
                args.budget_minutes,
                output,
                token_cap_usd=parsed_cap,
            )
        except (OSError, ValueError, KeyError) as error:
            ap.error(str(error))
        print(f"Wrote {output} and {output.with_suffix('.json')}")
        return

    if args.replicates < 1:
        ap.error("--replicates must be at least 1")

    if args.games:
        files = []
        for g in args.games:
            p = score_file(results_dir, g)
            if not p.is_file():
                ap.error(f"no scores file for game {g!r}: {p}")
            files.append(p)
    else:
        game_ids = {
            p.stem.split("_", 1)[1]
            for pattern in ("scores_*.json", "league_*.json")
            for p in results_dir.glob(pattern)
        }
        files = [score_file(results_dir, game) for game in sorted(game_ids)]
        if not files:
            ap.error(f"no scores_*.json in {results_dir}")

    conditions = list(dict.fromkeys(args.conditions))
    if args.max_load is not None and not (
        math.isfinite(args.max_load) and args.max_load >= 0
    ):
        ap.error("--max-load must be a finite, nonnegative load average")
    max_load, max_load_source = max_load_threshold(args.max_load)
    warnings: list[str] = []
    per_game: dict[str, dict[str, Any]] = {}
    skipped: list[str] = []
    leagues_read: list[dict[str, Any]] = []
    # One RNG for the whole run, in sorted file order, so a run is reproducible and matches
    # analysis tools that draw pair outcomes and build counts in the same order.
    rng = np.random.default_rng(args.seed) if args.interval == "builds" else None
    for p in files:
        league = json.loads(p.read_text())
        league.setdefault("game", p.stem.split("_", 1)[1])
        leagues_read.append(league)
        built = build_game(
            league,
            conditions,
            args.pool_conditions,
            warnings,
            token_cap_usd=parsed_cap,
            interval=args.interval,
            replicates=args.replicates,
            seed=args.seed,
            rng=rng,
        )
        if built is None:
            skipped.append(league["game"])
        else:
            per_game[league["game"]] = built

    # Load-checked scoring: a league whose mean 1-min load exceeded the threshold was
    # played on a loaded machine, so every bot got less compute per move (search bots lose most).
    # Its scores are not comparable with an idle league's, so name it rather than score it silently.
    load_check = build_load_check(leagues_read, max_load, max_load_source)
    for report in load_check["leagues"]:
        if report["over_threshold"]:
            warnings.append(
                f"{report['game']}: mean 1-min load {report['mean_load_1m']:.2f} exceeded "
                f"{max_load:g} ({max_load_source}); its bots had less compute per move than on an "
                "idle machine, which penalises search-heavy entrants most"
            )

    overall = build_overall(
        per_game, allow_partial=args.allow_partial, interval=args.interval
    )
    pairwise = build_pairwise(per_game, args.interval)
    single_cells = [
        {"game": g, "model": m}
        for g, pg in per_game.items()
        for m, v in pg["models"].items()
        if v["attempts"] == 1
    ]

    out_md = (
        Path(args.out).resolve()
        if args.out
        else results_dir / f"leaderboard{cap_suffix}.md"
    )
    out_json = out_md.with_suffix(".json")
    out_md.parent.mkdir(parents=True, exist_ok=True)

    md = render_markdown(
        per_game,
        overall,
        pairwise,
        skipped,
        single_cells,
        results_dir,
        conditions,
        args.pool_conditions,
        token_cap_usd=parsed_cap,
        interval=args.interval,
        replicates=args.replicates,
        seed=args.seed,
        load_check=load_check,
    )
    out_md.write_text(md + "\n")
    out_data = {
        "results_dir": str(results_dir),
        "conditions": conditions,
        "pool_conditions": args.pool_conditions,
        "interval_method": args.interval,
        "bootstrap": {
            "replicates": args.replicates if args.interval == "builds" else None,
            "seed": args.seed if args.interval == "builds" else None,
            "levels": ["builds", "games"] if args.interval == "builds" else [],
        },
        "games": list(per_game),
        "skipped_games": skipped,
        "overall_refused": overall["refused"],
        "partial": overall["partial"],
        "equal_coverage": overall["equal_coverage"],
        "coverage": overall["coverage"],
        "overall": _strip_private(overall["rows"]),
        "pairwise": _strip_private(pairwise),
        "per_game": _strip_private(per_game),
        "single_attempt_cells": single_cells,
        "load_check": load_check,
        "warnings": warnings,
    }
    if parsed_cap is not None:
        out_data["token_cap_usd"] = parsed_cap
        if parsed_cap == "resources":
            out_data["resource_accounting"] = "v7.3"
    out_json.write_text(json.dumps(out_data, indent=2) + "\n")

    for w in warnings:
        print(f"warning: {w}", file=sys.stderr)
    method = (
        f"builds (two-level bootstrap, {args.replicates} replicates, seed {args.seed})"
        if args.interval == "builds"
        else "games (legacy independent-game Wilson; builds not resampled)"
    )
    print(f"Interval method: {method}")
    over = load_check["exceeded"]
    print(
        f"Load check: {len(load_check['leagues'])} scoring run(s) against mean 1-min load {max_load:g} "
        f"({max_load_source}); {len(over)} over"
        + (f" ({', '.join(over)})" if over else "")
        + f", {len(load_check['unknown'])} with no load records"
    )
    if overall["refused"]:
        print(
            "REFUSED: overall ranking across models with different game coverage "
            f"({len(overall['models'])} models, {len(overall['games'])} games); rerun with "
            "--allow-partial for a partial, labelled ranking."
        )
    elif overall["partial"]:
        print("WARNING: overall ranking is PARTIAL (models cover different games).")
    print(f"Wrote leaderboard:\n  Markdown: {out_md}\n  JSON: {out_json}")


if __name__ == "__main__":
    main()
