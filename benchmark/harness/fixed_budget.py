"""Compare archived players at matched development budgets. Games and builds are separate units."""

import hashlib
import json
import math
from collections import defaultdict
from itertools import combinations, product
from statistics import mean

import numpy as np

from harness.run_budget import (
    archived_run,
    check_token_compliance,
    describe_token_cap,
    parse_token_cap,
    read_run_budget,
)

PILOT_GAMES = [
    "havannah6",
    "amazons8",
    "backgammon",
    "gin_rummy",
    "tag_sushigo",
    "tag_loveletter",
    "tag_cantstop",
    "tag_dominion",
]
BUILD_COUNTS = (1, 3, 5)
MAX_EXACT_PANELS = 50_000
SAMPLED_PANELS = 10_000


def matchup_scores(cross, first, second):
    """Rows are independent builds of A, columns are independent builds of B."""
    matrix = []
    total_games = 0
    for a in first:
        row = []
        for b in second:
            cell = cross[a][b]
            games = cell["games"]
            wins, losses, draws = (cell["wins"], cell["losses"], cell.get("draws", 0))
            # Historical cross tables store half-draws either in wins/losses or separately.
            if games <= 0 or min(wins, losses, draws) < 0:
                raise ValueError(f"Invalid matchup counts for {a} against {b}")
            if not (
                math.isclose(wins + losses, games)
                or math.isclose(wins + losses + draws, games)
            ):
                raise ValueError(f"Inconsistent matchup counts for {a} against {b}")
            row.append((games + wins - losses) / (2 * games))
            total_games += games
        matrix.append(row)
    return np.array(matrix), total_games


def build_count_sensitivity(matrix, score):
    """Rank subsets against the direction for all observed builds, holding match scores fixed."""
    rows, cols = matrix.shape
    results = {}
    # Averages of exactly balanced scores can round to either side of 0.5.
    epsilon = 8 * np.finfo(float).eps
    full_tie = abs(score - 0.5) <= epsilon
    for size in BUILD_COUNTS:
        possible = math.comb(rows, size) * math.comb(cols, size)
        record = {
            "possible_panels": possible,
            "evaluated_panels": 0,
            "method": "unavailable",
            "opposite_to_full_panel": None,
            "reversal_fraction": None,
        }
        results[str(size)] = record
        if possible == 0:
            continue
        if size == 1:
            scores = matrix.ravel()
            method = "exact"
        else:
            if possible <= MAX_EXACT_PANELS:
                selections = product(
                    combinations(range(rows), size), combinations(range(cols), size)
                )
                method = "exact"
                count = possible
            else:
                rng = np.random.default_rng(42)
                selections = (
                    (
                        rng.choice(rows, size, replace=False),
                        rng.choice(cols, size, replace=False),
                    )
                    for _ in range(SAMPLED_PANELS)
                )
                method = "monte_carlo"
                count = SAMPLED_PANELS
                record["seed"] = 42
            scores = np.fromiter(
                (matrix[np.ix_(a, b)].mean() for a, b in selections), float, count=count
            )
        ahead = int((scores > 0.5 + epsilon).sum())
        behind = int((scores < 0.5 - epsilon).sum())
        total = int(scores.size)
        opposite = None if full_tie else (behind if score > 0.5 else ahead)
        record.update(
            method=method,
            evaluated_panels=total,
            a_ahead=ahead,
            tied=total - ahead - behind,
            b_ahead=behind,
            opposite_to_full_panel=opposite,
            reversal_fraction=None if full_tie else opposite / total,
        )
    return results


def summarize_pair(matrix, total_games):
    score = float(matrix.mean())
    sensitivity = build_count_sensitivity(matrix, score)
    one = sensitivity["1"]
    result = {
        "builds": list(matrix.shape),
        "games": total_games,
        "mean_score": score,
        "one_build_each": {
            "won": one["a_ahead"],
            "tied": one["tied"],
            "lost": one["b_ahead"],
            "opposite_to_mean": one["opposite_to_full_panel"],
            "minimum": float(matrix.min()),
            "maximum": float(matrix.max()),
        },
        "build_count_sensitivity": sensitivity,
    }
    if min(matrix.shape) >= 2:
        # Resample rows and columns independently. Pairings that share a bot are dependent.
        rng = np.random.default_rng(42)
        a, b = matrix.shape
        rows = rng.integers(a, size=(2000, a))
        cols = rng.integers(b, size=(2000, b))
        means = [matrix[np.ix_(r, c)].mean() for r, c in zip(rows, cols)]
        result["build_bootstrap_95"] = np.quantile(means, [0.025, 0.975]).tolist()
    return result


def analyze_game(path, runs_dir, condition, wall, cpu, token_cap_usd=None):
    raw = path.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    league = json.loads(raw)
    game = league["game"]
    metadata = league.get("submission_metadata")
    prior_evidence = {}
    evidence_file = path.with_name("legacy_budget_evidence.json")
    if metadata is None and evidence_file.is_file():
        snapshot = json.loads(evidence_file.read_text())["leagues"].get(path.name, {})
        if snapshot.get("sha256") == digest:
            prior_evidence = snapshot["builds"]
    builds = defaultdict(list)
    excluded = {}
    recovered = []
    parsed_cap = parse_token_cap(token_cap_usd)
    for sid in league["submissions"]:
        if sid.startswith("baseline:"):
            continue
        model, entry_condition, attempt = sid.split("/")
        if condition != entry_condition:
            continue
        if metadata is None:
            workspace = (
                (runs_dir / model / game / condition / attempt) if runs_dir else None
            )
            run = archived_run(workspace, path.stat().st_mtime) if workspace else {}
            status = run.get("status")
            budget = (
                read_run_budget(workspace, run, condition)
                if run and workspace
                else None
            )
            contract = run.get("contract")
            budget_used = run.get("budget_used")
            if not run and sid in prior_evidence:
                budget = prior_evidence[sid]["budget"]
                status = prior_evidence[sid]["status"]
                recovered.append(sid)
        else:
            entry = metadata.get(sid, {})
            budget, status = entry.get("budget"), entry.get("status")
            contract = entry.get("contract")
            budget_used = entry.get("budget_used")

        if status not in {"ok", "timeout", "budget_cpu", "budget_tokens"}:
            excluded[sid] = f"run status {status or 'unverified'}"
        elif not budget:
            excluded[sid] = "unknown budget"
        elif (budget["wall_seconds"], budget["cpu_core_seconds"]) != (wall, cpu):
            excluded[sid] = "different budget"
        elif budget_used and budget_used.get("over_cpu_cap") is True:
            excluded[sid] = "over cpu cap"
        else:
            ok, reason = check_token_compliance(
                budget, budget_used, contract, parsed_cap
            )
            if not ok:
                excluded[sid] = reason
            else:
                builds[model].append(sid)

    diagnostics = league.get("match_diagnostics")
    failed = {}
    if diagnostics is not None:
        failed = {
            (p["a"], p["b"]): len(p["failures_a"]) + len(p["failures_b"])
            for p in diagnostics
        }
    pairs = []
    for a, b in combinations(sorted(builds), 2):
        cells, games = matchup_scores(league["cross_table"], builds[a], builds[b])
        record = summarize_pair(cells, games)
        forfeits = None
        if diagnostics is not None:
            counts = [
                failed.get((x, y), failed.get((y, x)))
                for x, y in product(builds[a], builds[b])
            ]
            if None in counts:
                raise ValueError(f"{game}: incomplete matchup diagnostics")
            forfeits = sum(counts)
        pairs.append({"a": a, "b": b, **record, "forfeits": forfeits})
    game_dict = {
        "game": game,
        "league_sha256": digest,
        "budget_evidence": "league snapshot"
        if metadata is not None
        else "archived workspace",
        "included": dict(builds),
        "excluded": excluded,
        "pairs": pairs,
    }
    if recovered:
        game_dict["budget_evidence"] = "archived workspace and prior reports"
        game_dict["recovered_budget_ids"] = recovered
    if parsed_cap is not None:
        game_dict["token_cap_usd"] = parsed_cap
    return game_dict


def format_reversals(record):
    method = record["method"]
    if method == "unavailable":
        return "—"
    if record["opposite_to_full_panel"] is None:
        return "panel tied"
    if record["possible_panels"] == 1:
        return "full panel"
    observed = f"{record['opposite_to_full_panel']}/{record['evaluated_panels']}"
    if record["tied"]:
        observed += f" ({record['tied']} tied)"
    return observed + (" sampled" if method == "monte_carlo" else "")


def write_report(files, runs_dir, condition, minutes, out, token_cap_usd=None):
    wall, cpu = minutes
    parsed_cap = parse_token_cap(token_cap_usd)
    if parsed_cap == "resources":
        raise ValueError(
            "Fixed-budget token reports are historical; use leaderboard.py without "
            "--budget-minutes for resource-only leagues"
        )
    per_game = [
        analyze_game(
            path, runs_dir, condition, wall * 60, cpu * 60, token_cap_usd=parsed_cap
        )
        for path in files
    ]
    comparisons = defaultdict(dict)
    for game in per_game:
        for pair in game["pairs"]:
            comparisons[pair["a"], pair["b"]][game["game"]] = pair["mean_score"]
    if not comparisons:
        raise ValueError(
            "No model pair has verified, matching budgets on the selected games"
        )
    suite = []
    for (a, b), scores in comparisons.items():
        missing = [game["game"] for game in per_game if game["game"] not in scores]
        suite.append(
            {
                "a": a,
                "b": b,
                "games_with_both": len(scores),
                "missing": missing,
                "suite_mean_score": None if missing else mean(scores.values()),
            }
        )

    models = sorted({m for g in per_game for m in g["included"]})
    labels = {
        m: m.split("_", 1)[-1].removesuffix("_high").replace("opencode_", "")
        for m in models
    }

    if parsed_cap is not None:
        label = describe_token_cap(parsed_cap)[0]
        # Keep the wording for USD and uncapped reports so regenerated reports stay byte-identical.
        tok_desc = (
            f", {label} token cap"
            if isinstance(parsed_cap, (int, float))
            else ", uncapped tokens "
            if parsed_cap == "uncapped"
            else f", token cap of {label}"
        )
    else:
        tok_desc = ""

    cpu_desc = (
        "of offline compute" if parsed_cap is None else "including local evaluation"
    )
    lines = [
        "# Fixed-budget benchmark",
        "",
        f"{wall:g} minutes to build a player, {cpu:g} CPU-core-minutes {cpu_desc}{tok_desc}, "
        f"condition `{condition}`. Scores cover builds admitted to the league. Each build pairing carries equal weight within its game. Draws score half.",
        "",
        "| Game | System A | System B | Builds A × B | Matches | Score for A | Build pairs W/T/L | Score range | Bot forfeits | Reversals (1 · 3 · 5 builds each) |",
        "|---|---|---|---:|---:|---:|---:|---:|---:|---|",
    ]
    for game in per_game:
        for p in game["pairs"]:
            seen = p["one_build_each"]
            count = "/".join(str(seen[k]) for k in ("won", "tied", "lost"))
            sensitivity = p["build_count_sensitivity"]
            reversals = " · ".join(
                format_reversals(sensitivity[str(k)]) for k in BUILD_COUNTS
            )
            lines.append(
                f"| {game['game']} | {labels[p['a']]} | {labels[p['b']]} | "
                f"{p['builds'][0]} × {p['builds'][1]} | {p['games']} | {p['mean_score']:.1%} | "
                f"{count} | {seen['minimum']:.1%}–{seen['maximum']:.1%} | "
                f"{p['forfeits'] if p['forfeits'] is not None else 'unrecorded'} | {reversals} |"
            )
    lines += [
        "",
        "W/T/L counts how many observed build pairings put A ahead, tied, or behind. "
        "The range covers these pairings. One build per system gives no measure of build variability.",
        "",
        "Reversals count build selections that favor the other system compared with the full observed panel. "
        "The denominator includes every evaluated selection, including ties. Each selection uses distinct "
        "builds from each system. A dash means too few builds. “Full panel” means only one selection exists. "
        "“Panel tied” means the reference ranking has no winner. Entries marked “sampled” use 10,000 uniform "
        "draws from the possible selections. These fractions describe the archived builds.",
        "",
        "## Across the selected games",
        "",
    ]
    for row in suite:
        label = f"{labels[row['a']]} vs {labels[row['b']]}"
        score = row["suite_mean_score"]
        line = (
            f"{score:.1%} for the first system, weighting each game equally."
            if score is not None
            else f"covered {row['games_with_both']} of {len(per_game)} games. No full-suite score."
        )
        lines.append(f"- {label} — {line}")
    lines += [
        "",
        "## Evidence",
        "",
        "The JSON lists included and excluded build IDs, league file hashes, and the source of each game's "
        "budget information. Legacy leagues use the corresponding saved workspaces, which lack immutable build hashes. "
        "They did not record bot forfeits.",
        "",
        "For pairs with repeated builds on both sides, the JSON also gives a descriptive 95% bootstrap "
        "range. It resamples whole builds within each system, holding the games and observed matchup "
        "scores fixed. With only two builds it describes sensitivity to the observed builds.",
        "",
    ]
    if any(game.get("recovered_budget_ids") for game in per_game):
        lines += [
            "Historical scores remain in the original league files. For missing Terra workspaces, "
            "the JSON identifies builds whose budget evidence comes from the archived fixed-budget reports "
            "and run-budget CSV.",
            "",
        ]
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines))
    json_data = {
        "wall_minutes": wall,
        "cpu_core_minutes": cpu,
        "condition": condition,
        "games": per_game,
        "suite": suite,
    }
    if parsed_cap is not None:
        json_data["token_cap_usd"] = parsed_cap
    out.with_suffix(".json").write_text(
        json.dumps(json_data, indent=2, allow_nan=False) + "\n"
    )
