#!/usr/bin/env python3
"""score.py: Score a submission in a runs/... workspace against all baselines."""

import argparse
import json
import os
import sys
import time
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import pyspiel
from open_spiel.python import policy
from open_spiel.python.algorithms import exploitability

from common import isolation
from harness import PROJECT_ROOT, isolation_record
from harness.audit import audit_workspace
from harness.baselines import HELDOUT_BASELINES, PUBLIC_BASELINES
from harness.client import BotProcessClient
from harness.config import (
    GAME_INFO,
    get_game_limits,
    get_game_string,
    get_harness_config,
    load_config,
)
from harness.engine import run_match, seed_key_fingerprint
from harness.feedback import smoke_games_count
from harness.provenance import build_provenance


class OverwriteRefused(RuntimeError):
    """An existing score file records a different build and --overwrite was not given."""


def check_overwrite(
    out_file: Path,
    provenance: dict[str, Any],
    overwrite: bool,
    isolation: dict[str, Any] | None = None,
) -> None:
    """Refuse to replace a score file that measured a different build .

    A score file whose recorded files_sha256 matches the new submission is the same build and may be
    rescored in place. A file whose hash differs, or a file with no hash at all, is only
    replaced with --overwrite; both submission paths are printed either way so the overwritten
    measurement is never silent. A sandboxed score and an unsandboxed one never replace each other
    without --overwrite, whatever the build (a file without "isolation" is a sandboxed one).
    """
    if not out_file.is_file():
        return
    try:
        existing = json.loads(out_file.read_text(encoding="utf-8"))
        if not isinstance(existing, dict):
            existing = None
    except (OSError, ValueError):
        existing = None

    old_sha = (existing or {}).get("files_sha256")
    old_path = (existing or {}).get("submission_path") or "(not recorded)"
    new_sha = provenance["files_sha256"]
    new_path = provenance["submission_path"]

    unsafe = isolation_record.is_unsafe(isolation)
    mixes = isolation_record.is_unsafe((existing or {}).get("isolation")) != unsafe

    if old_sha and old_sha == new_sha and not mixes:
        print(f"Existing score file records the same build; replacing it: {out_file}")
        print(f"  existing submission: {old_path}")
        print(f"  new submission:      {new_path}")
        return

    if mixes:
        reason = (
            "the existing score file is sandboxed and this run is UNSANDBOXED"
            if unsafe
            else "the existing score file is UNSANDBOXED and this run is sandboxed"
        )
    elif old_sha is None:
        reason = "the existing score file records no files_sha256 (score file)"
    else:
        reason = "the existing score file records a different build"

    if not overwrite:
        print(f"\nRefusing to overwrite {out_file}: {reason}.", file=sys.stderr)
        print(f"  existing submission: {old_path}", file=sys.stderr)
        print(f"  new submission:      {new_path}", file=sys.stderr)
        print("  Re-run with --overwrite to replace it.", file=sys.stderr)
        raise OverwriteRefused(str(out_file))

    print(f"\nOverwriting {out_file} ({reason}).")
    print(f"  existing submission: {old_path}")
    print(f"  new submission:      {new_path}")


def run_smoke_game(
    ws_path: Path,
    game: str,
    limits: dict,
    seed: int,
    workers: int = 1,
    cfg: dict | None = None,
) -> dict[str, Any]:
    """Admission smoke game: a few games of the submission vs baseline:random before any scoring match.

    A submission that crashes, times out or returns an illegal action here is still admitted - crashes lose
    games, they do not disqualify (contract) - but the failure type and traceback are recorded in the score
    report and its aggregated failure counts, so a bot that was never run once is visible before league
    play instead of after thousands of league games. The game's normal init/move limits are kept: cheaper
    move times would falsely flag legitimate budget-saturating bots; the cheapness is the 2-game count.
    Never raises: a smoke match that cannot run is reported, not fatal to scoring."""
    n = smoke_games_count(cfg)
    if n <= 0:
        return {"games": 0, "skipped": "smoke_games is 0"}
    try:
        res = run_match(
            game_name=game,
            spec_a=str(ws_path),
            spec_b="baseline:random",
            games=n,
            seed=seed,
            workers=workers,
            limits=dict(limits),
            early_stop=False,
        )
    except Exception as e:  # a smoke failure must never block scoring
        return {
            "games": 0,
            "error": f"{type(e).__name__}: {e}",
            "failures": {},
            "failure_examples": [],
        }
    s = res.summary()
    examples = [
        {k: str(f.get(k, "")) for k in ("failure_type", "details", "traceback")}
        for f in res.failures_a[:2]
    ]
    return {
        "spec_b": "baseline:random",
        "games": s["games"],
        "wins": s["wins_a"],
        "losses": s["wins_b"],
        "draws": s["draws"],
        "win_rate": s["win_rate_a"],
        "failures": s["failures_a"],
        "failure_examples": examples,
    }


def parse_args():
    parser = argparse.ArgumentParser(description="Score a submission workspace.")
    parser.add_argument(
        "--run",
        required=True,
        help="Path to workspace directory (runs/<agent>/<game>/<condition>/<attempt>)",
    )
    parser.add_argument(
        "--quick",
        action="store_true",
        help="Use local_eval game counts instead of final counts",
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=0,
        help="Number of parallel workers (0 = use config)",
    )
    parser.add_argument("--seed", type=int, default=42, help="Base random seed")
    parser.add_argument(
        "--output-dir",
        "--out-dir",
        default=None,
        help="Override the results directory (default: results/<agent>/<game>/<condition>)",
    )
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Replace an existing score file that records a different build (or predates the provenance fields)",
    )
    parser.add_argument(
        "--isolation",
        choices=list(isolation.BACKEND_NAMES),
        default=None,
        help="Process-isolation backend for bots and referee (default: $BENCH_ISOLATION or auto)",
    )
    parser.add_argument(
        "--unsafe-no-sandbox",
        action="store_true",
        help="Permit unsandboxed bots when no sandbox is available (recorded as isolation.unsafe)",
    )
    return parser.parse_args()


def infer_metadata(workspace_path: Path) -> tuple[str, str, str, str]:
    """Infer (agent, game, condition, attempt) from path and run.json."""
    ws = workspace_path.resolve()

    # Workspace directory name is always the attempt (e.g. 'a1')
    attempt = ws.name
    condition = ws.parent.name
    game = ws.parent.parent.name
    agent = ws.parent.parent.parent.name

    run_json = ws / "run.json"
    if run_json.is_file():
        try:
            with open(run_json) as f:
                rdata = json.load(f)
            agent = rdata.get("agent", agent)
            game = rdata.get("game", game)
            condition = rdata.get("condition", condition)
            # Ensure attempt matches directory name format (e.g. 'a1')
            att_val = rdata.get("attempt")
            if att_val is not None and not str(att_val).startswith("a"):
                attempt = f"a{att_val}"
            elif att_val is not None:
                attempt = str(att_val)
        except Exception:
            pass

    return (agent, game, condition, attempt)


def evaluate_imperfect_exploitability_and_purity(
    submission_dir: Path, game_name: str
) -> tuple[float | None, bool, str, str | None]:
    """Enumerate information states, verify purity with 2 calls, and compute exact exploitability if feasible."""
    if GAME_INFO.get(game_name, {}).get("engine") in ("rust", "dune"):
        return (None, True, "", "Rust game: exploitability not applicable")
    if game_name in (
        "liars_dice2",
        "nv_bidding_m",
        "nv_bidding_l",
        "gin_rummy",
        "dark_hex4",
        "dark_hex5",
        "go_fish",
    ) or game_name.startswith("tag_"):
        return (
            None,
            True,
            "",
            "TAG game: exploitability not applicable"
            if game_name.startswith("tag_")
            else "Game tree too large: computation exceeds 10 minute limit",
        )

    game_str = get_game_string(game_name)
    game = pyspiel.load_game(game_str)
    client0 = BotProcessClient(str(submission_dir))
    client0.init_bot(game_name, player_id=0, seed=42, timeout_s=5.0)
    client1 = BotProcessClient(str(submission_dir))
    client1.init_bot(game_name, player_id=1, seed=43, timeout_s=5.0)
    clients = {0: client0, 1: client1}

    purity_ok = True
    purity_error = ""

    def policy_fn(state):
        nonlocal purity_ok, purity_error
        p = state.current_player()
        legal = state.legal_actions()
        obs = {
            "player_id": p,
            "game_string": game_str,
            "legal_actions": legal,
            "info_state": state.information_state_string(p),
            "move_time_s": 0.02,
        }
        # First query
        probs1 = clients[p].action_probs(obs, 0.02)
        # Second query for purity check
        probs2 = clients[p].action_probs(obs, 0.02)
        for a in legal:
            diff = abs(probs1.get(a, 0.0) - probs2.get(a, 0.0))
            if diff > 1e-6:
                purity_ok = False
                purity_error = (
                    f"Purity violation at {obs['info_state']}: {probs1} != {probs2}"
                )
        return probs1

    try:
        tab_policy = policy.tabular_policy_from_callable(game, policy_fn)
        exp = float(exploitability.exploitability(game, tab_policy))
        return (exp, purity_ok, purity_error, None)
    finally:
        client0.close()
        client1.close()


def score_submission(
    run_dir: Path | str,
    quick: bool = False,
    workers: int = 0,
    seed: int = 42,
    output_dir: Path | str | None = None,
    overwrite: bool = False,
) -> dict[str, Any]:
    # Keep the path the caller used (symlinks included) for the provenance record, but score the
    # resolved workspace. The record must say which workspace was measured, not just its id.
    raw_ws_path = Path(os.path.abspath(os.fspath(run_dir)))
    ws_path = raw_ws_path.resolve()
    agent, game, condition, attempt = infer_metadata(ws_path)

    cfg = load_config()
    limits = get_game_limits(game, cfg)
    harness_cfg = get_harness_config(cfg)
    num_workers = workers if workers > 0 else harness_cfg.get("workers", 6)

    games_count = int(limits["games_local"]) if quick else int(limits["games_final"])
    is_imperfect = GAME_INFO.get(game, {}).get("information") == "imperfect"

    print(f"Scoring submission: {ws_path}")
    print(
        f"Inferred: agent={agent}, game={game}, condition={condition}, attempt={attempt}"
    )
    print(
        f"Mode: {'QUICK' if quick else 'FINAL'} | Games per baseline: {games_count} | Workers: {num_workers}"
    )

    # 1. Audit workspace
    audit_res = audit_workspace(ws_path, condition)

    # 1b. Provenance : record which physical build this score measures, and refuse to
    # replace a score file that measured a different one. Checked before the matches so a conflicting
    # rerun costs an audit, not a full scoring run.
    prov = build_provenance(
        raw_ws_path, audit_res["file_list"], audit_res.get("run_data")
    )
    if output_dir is None:
        results_dir = PROJECT_ROOT / "results" / agent / game / condition
    else:
        results_dir = Path(output_dir) / agent / game / condition
    results_dir.mkdir(parents=True, exist_ok=True)
    out_file = results_dir / f"{attempt}.json"
    run_isolation = isolation_record.current()
    check_overwrite(out_file, prov, overwrite, run_isolation)

    # 2. Admission smoke game: a few games vs the random baseline, before the exploitability step and
    # every scoring match. Visibility, not rejection: failures here also land in the aggregated failure counts.
    smoke_data = run_smoke_game(ws_path, game, limits, seed, num_workers, cfg)
    n_smoke_fails = sum(smoke_data.get("failures", {}).values())
    if smoke_data.get("games"):
        if n_smoke_fails:
            print(
                f"\nSMOKE GAME (admission check, vs baseline:random): "
                f"{n_smoke_fails} of {smoke_data['games']} games failed - the submission is still "
                f"admitted (crashes lose games, no disqualification), but fix this before league play:"
            )
            for ex in smoke_data.get("failure_examples", []):
                print(f"  - {ex.get('failure_type')}: {ex.get('details')}")
                tb = (ex.get("traceback") or "").strip()
                if tb:
                    print("    " + tb.replace("\n", "\n    ")[:1500])
        elif "error" in smoke_data:
            print(
                f"\nSMOKE GAME (admission check): could not run: {smoke_data['error']}"
            )
        else:
            print(
                f"Smoke game (admission check): {smoke_data['games']} games vs baseline:random, "
                f"no failures."
            )

    # 3. Exploitability & purity check for imperfect-information games
    exact_exploitability = None
    exploitability_reason = None
    if is_imperfect:
        try:
            exp, p_ok, p_err, reason = evaluate_imperfect_exploitability_and_purity(
                ws_path, game
            )
            exact_exploitability = exp
            exploitability_reason = reason
            if not p_ok:
                audit_res["valid"] = False
                audit_res["validation_errors"].append(p_err)
        except Exception as e:
            audit_res["valid"] = False
            audit_res["validation_errors"].append(
                f"Exploitability evaluation failed: {e}"
            )

    # 4. Match against all baselines (public + held-out)
    all_baselines = PUBLIC_BASELINES[game] + HELDOUT_BASELINES[game]
    baseline_results: dict[str, Any] = {}
    aggregated_failures = {
        "timeout": 0,
        "crash": 0,
        "illegal_action": 0,
        "malformed_action_probs": 0,
    }

    t0_scoring = time.time()
    for bname in all_baselines:
        spec_b = f"baseline:{bname}"
        print(f"Playing vs baseline:{bname} ({games_count} games)...")
        match_res = run_match(
            game_name=game,
            spec_a=str(ws_path),
            spec_b=spec_b,
            games=games_count,
            seed=seed,
            workers=num_workers,
            limits=limits,
        )
        s = match_res.summary()
        b_entry: dict[str, Any] = {
            "games": s["games"],
            "failures": s["failures_a"],
        }
        # one score for every game (win 1, draw 0.5, loss 0); returns and margins are secondary.
        b_entry["wins"] = s["wins_a"]
        b_entry["losses"] = s["wins_b"]
        b_entry["draws"] = s["draws"]
        b_entry["win_rate"] = s["win_rate_a"]
        b_entry["win_rate_wilson_95"] = s["win_rate_a_wilson_95"]
        b_entry["mean_utility"] = s["mean_return_a"]
        b_entry["mean_utility_95"] = s["mean_return_a_95"]
        b_entry["mean_score_margin"] = s["mean_score_margin_a"]
        if (table := s.get("table_result")) is not None:
            b_entry["table_result"] = table
            print(
                f"Official table winners across {table['games_with_result']} terminal games "
                f"({table['games_without_result']} without a result): "
                f"submission {table['wins_a']}, baseline {table['wins_b']}, "
                f"built-in {table['built_in_winner_games']}, "
                f"{table['shared_winner_games']} games with shared winners"
            )

        baseline_results[bname] = b_entry
        for k in aggregated_failures:
            aggregated_failures[k] += s["failures_a"].get(k, 0)

    # The admission smoke game's failures count toward the same aggregate: a bot that fails every
    # smoke game is visible in the headline failure counts even before the per-baseline tables.
    for k in aggregated_failures:
        aggregated_failures[k] += smoke_data.get("failures", {}).get(k, 0)

    total_time = time.time() - t0_scoring

    score_data: dict[str, Any] = {
        "agent": agent,
        "game": game,
        "condition": condition,
        "attempt": attempt,
        # Provenance: the physical build this score measures. build_sha256 (a digest of
        # files_sha256) is the build identity; the id above is only a logical name and has named
        # several different builds in different runs* directories.
        "submission_path": prov["submission_path"],
        "run_id": prov["run_id"],
        "run_json": prov["run_json"],
        "files_sha256": prov["files_sha256"],
        "build_sha256": prov["build_sha256"],
        "isolation": run_isolation,
        "quick": quick,
        "seed": seed,
        "seed_key_fingerprint": seed_key_fingerprint(),
        "valid": audit_res["valid"],
        "validation_errors": audit_res["validation_errors"],
        "baselines": baseline_results,
        "failures": aggregated_failures,
        "smoke": smoke_data,
        "scoring_duration_seconds": total_time,
        "audit": {
            "submission_size_bytes": audit_res["submission_bytes"],
            "file_list": audit_res["file_list"],
            "data_files_present": audit_res["data_files_present"],
            "forbidden_imports_found": audit_res["forbidden_imports_found"],
            "heldout_leaks_found": audit_res["heldout_leaks_found"],
            "denied_reads": audit_res.get("denied_reads", []),
            "metered_cpu_seconds": audit_res["metered_cpu_seconds"],
            "wall_clock_seconds": audit_res["wall_clock_seconds"],
            "run_json_present": audit_res["run_json_present"],
            "meter_jsonl_present": audit_res["meter_jsonl_present"],
        },
    }

    if is_imperfect:
        score_data["exact_exploitability"] = exact_exploitability
        if exploitability_reason is not None:
            score_data["exploitability_reason"] = exploitability_reason

    # 4. Write score file to results/<agent>/<game>/<condition>/<attempt>.json (path and overwrite
    # check already resolved in step 1b).
    with open(out_file, "w", encoding="utf-8") as f:
        json.dump(score_data, f, indent=2)

    print(f"\nWrote score file to: {out_file}")
    print(f"Submission valid: {score_data['valid']}")
    if not score_data["valid"]:
        print(f"Validation errors: {score_data['validation_errors']}")

    return score_data


def main():
    args = parse_args()
    if args.isolation is not None:
        os.environ[isolation.ENV_ISOLATION] = args.isolation
    if args.unsafe_no_sandbox:
        os.environ[isolation.ENV_UNSAFE] = "1"
    try:
        score_submission(
            run_dir=args.run,
            quick=args.quick,
            workers=args.workers,
            seed=args.seed,
            output_dir=args.output_dir,
            overwrite=args.overwrite,
        )
    except OverwriteRefused:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
