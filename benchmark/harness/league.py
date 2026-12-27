#!/usr/bin/env python3
"""Score submitted bots against each other."""

import argparse
import copy
import hashlib
import json
import math
import os
import subprocess
import sys
import time
import tomllib
from pathlib import Path
from typing import Any

import numpy as np

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

try:
    import novel_games
except ImportError:
    pass

from arena import wasm_path
from harness import PROJECT_ROOT, isolation_record
from harness.audit import audit_workspace
from harness.baselines import HELDOUT_BASELINES, PUBLIC_BASELINES
from harness.config import (
    GAME_INFO,
    get_game_limits,
    get_harness_config,
    load_config,
)
from harness.engine import deal_seeds, run_match, seed_key_fingerprint
from harness.games import engine_of, get_adapter
from harness.games.tag_adapter import use_tag_bot_process
from harness.league_checkpoints import LeagueCheckpoints
from harness.provenance import (
    build_provenance,
    build_sha256,
    entrant_identity,
)
from harness.run_budget import (
    check_local_model_guard,
    check_openrouter_guard,
    check_resource_compliance,
    check_token_compliance,
    describe_token_cap,
    parse_token_cap,
)
from harness.stats import mean_confidence_interval, wilson_score_interval


class ProvenanceConflict(ValueError):
    """Two entrants cannot be told apart by build, or one build is entered under two ids ."""


def load_averages() -> list[float] | None:
    """os.getloadavg() as [1-min, 5-min, 15-min]; None where the OS has no load average (Windows)."""
    try:
        return [round(float(value), 3) for value in os.getloadavg()]
    except (OSError, AttributeError):
        return None


def physical_cores() -> int | None:
    """Physical (not logical) core count: `sysctl -n hw.physicalcpu` on macOS, None elsewhere."""
    if sys.platform != "darwin":
        return None
    try:
        proc = subprocess.run(
            ["sysctl", "-n", "hw.physicalcpu"],
            capture_output=True,
            text=True,
            timeout=10,
        )
        cores = int(proc.stdout.strip())
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    return cores if cores > 0 else None


def fit_bradley_terry(
    win_matrix: np.ndarray,
    max_iter: int = 500,
    tol: float = 1e-7,
    prior_weight: float = 0.5,
) -> np.ndarray:
    """Fit Bradley-Terry model using MM algorithm with Dirichlet smoothing.

    win_matrix[i][j]: wins of player i against player j (+ 0.5 * draws).
    Returns centered log-ability ratings theta.
    """
    K = len(win_matrix)
    if K == 0:
        return np.array([])
    if K == 1:
        return np.array([0.0])

    N = win_matrix + win_matrix.T
    W = np.sum(win_matrix, axis=1) + prior_weight

    p = np.ones(K, dtype=float) / K
    for _ in range(max_iter):
        p_old = p.copy()
        for i in range(K):
            denom = 0.0
            for j in range(K):
                if i != j:
                    denom += (N[i, j] + 2.0 * prior_weight / K) / (p_old[i] + p_old[j])
            p[i] = W[i] / denom if denom > 0 else p_old[i]
        p = p / np.sum(p)
        if np.max(np.abs(p - p_old)) < tol:
            break

    theta = np.log(np.maximum(p, 1e-12))
    theta = theta - np.mean(theta)
    return theta


def bootstrap_bradley_terry(
    pair_outcomes: dict[tuple[int, int], list[float]],
    K: int,
    num_bootstraps: int = 500,
    seed: int = 42,
) -> tuple[np.ndarray, np.ndarray]:
    """Compute 95% bootstrap confidence intervals for Bradley-Terry ratings."""
    if K <= 1:
        return np.zeros(K), np.zeros(K)

    rng = np.random.default_rng(seed)
    boot_thetas = []

    for _ in range(num_bootstraps):
        boot_matrix = np.zeros((K, K), dtype=float)
        for (i, j), outcomes in pair_outcomes.items():
            if not outcomes:
                continue
            sampled = rng.choice(outcomes, size=len(outcomes), replace=True)
            w_i = float(np.sum(sampled > 0) + 0.5 * np.sum(sampled == 0))
            boot_matrix[i, j] = w_i
            boot_matrix[j, i] = float(len(sampled) - w_i)
        th = fit_bradley_terry(boot_matrix)
        boot_thetas.append(th)

    boot_thetas = np.array(boot_thetas)
    ci_lower = np.percentile(boot_thetas, 2.5, axis=0)
    ci_upper = np.percentile(boot_thetas, 97.5, axis=0)
    return ci_lower, ci_upper


HF_MANIFEST_KEYS = (
    "hf_repo",
    "hf_rev",
    "hf_path",
    "requires_gpu",
    "base_model",
    "weights_bytes",
)


def _parse_league_token_cap(val: Any) -> float | str | None:
    """Parse --token-cap-usd for league.py, treating 'none' and 'off' as unfiltered (None)."""
    if val is None:
        return None
    if isinstance(val, str) and val.strip().lower() in ("none", "off"):
        return None
    return parse_token_cap(val)


def _read_hf_manifest(att_dir: Path) -> dict[str, Any] | None:
    """Read optional HF provenance metadata from manifest.json beside bot.py."""
    manifest_path = att_dir / "manifest.json"
    if not manifest_path.is_file():
        return None
    try:
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        print(
            f"warning: ignoring unreadable manifest {manifest_path}: {exc}",
            file=sys.stderr,
        )
        return None
    if not isinstance(data, dict):
        print(
            f"warning: ignoring non-object manifest {manifest_path}",
            file=sys.stderr,
        )
        return None
    hf = {
        key: data[key]
        for key in HF_MANIFEST_KEYS
        if key in data and data[key] is not None
    }
    return hf or None


def _infer_extra_condition(att_dir: Path) -> str:
    """Condition for flat <dir>/<agent>/<attempt>/bot.py layouts."""
    run_json_path = att_dir / "run.json"
    if run_json_path.is_file():
        try:
            data = json.loads(run_json_path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and data.get("condition") in (
                "heuristics",
                "training",
            ):
                return str(data["condition"])
        except (OSError, ValueError):
            pass
    return "training"


def _evaluate_attempt(
    att_dir: Path,
    agent_dir_name: str,
    condition: str,
    attempt: str,
    parsed_cap: float | str | None,
    *,
    expected_game: str | None = None,
) -> dict[str, Any] | None:
    """Audit and filter one attempt directory into a league entrant record."""
    bot_path = att_dir / "bot.py"
    if not bot_path.is_file():
        return None

    # Audit submission
    audit_res = audit_workspace(att_dir, condition)
    if (att_dir / "TASK.md").is_file() and not audit_res["run_json_present"]:
        return None  # A developer may still be writing this submission.
    if not audit_res.get("valid", False):
        return None

    run_data = audit_res.get("run_data", {})
    if expected_game is not None and run_data.get("game") not in (
        None,
        "",
        expected_game,
    ):
        return None
    status = run_data.get("status")
    contract = audit_res.get("contract") or run_data.get("contract")
    budget_used = audit_res.get("budget_used") or run_data.get("budget_used")
    budget = audit_res.get("budget")

    # An explicit filter always fails closed. None remains the historical unfiltered scan;
    # "resources" is the new wall/CPU/memory/GPU mode, not an alias for that bypass.
    if parsed_cap is not None:
        resource_mode = parsed_cap == "resources"
        allowed_status = (
            {"ok", "timeout", "budget_cpu", "budget_gpu"}
            if resource_mode
            else {"ok", "timeout", "budget_cpu", "budget_tokens"}
        )
        if status not in allowed_status:
            return None
        if (
            run_data.get("tool") == "agy"
            and run_data.get("history_isolated") is not True
        ):
            return None
        if run_data.get("tool") == "pi":
            local_guard = run_data.get("local_model_guard")
            local_route = local_guard is not None or str(
                run_data.get("model") or ""
            ).startswith("litert/")
            if local_route:
                if not resource_mode:
                    return None
                ok, _ = check_local_model_guard(local_guard)
            else:
                ok, _ = check_openrouter_guard(run_data.get("openrouter_guard"))
            if not ok:
                return None
        if resource_mode:
            ok, _ = check_resource_compliance(budget, budget_used, contract)
        else:
            ok, _ = check_token_compliance(
                budget,
                budget_used,
                contract,
                parsed_cap,
                usage_at_end=run_data.get("tool") == "muse",
            )
        if not ok:
            return None
    else:
        # In normal mode, if status is budget_cpu or budget_tokens, verify measurements meet limits
        if status in {"budget_cpu", "budget_tokens"} and budget_used:
            if (
                budget_used.get("over_cpu_cap") is True
                or budget_used.get("over_token_cap") is True
            ):
                return None

    # the id is the logical run (run.json wins over the directory name) and
    # the build is identified by files_sha256, never by the id alone.
    agent_id, condition_id, attempt_id = entrant_identity(
        att_dir, run_data, agent_dir_name, condition, attempt
    )
    sub_id = f"{agent_id}/{condition_id}/{attempt_id}"
    prov = build_provenance(att_dir, audit_res["file_list"], run_data)
    sub_dict: dict[str, Any] = {
        "id": sub_id,
        "agent": agent_id,
        "condition": condition_id,
        "attempt": attempt_id,
        "attempt_dir": attempt,
        "path": str(att_dir.resolve()),
        "submission_path": prov["submission_path"],
        "run_id": prov["run_id"],
        "run_json": prov["run_json"],
        "build_sha256": prov["build_sha256"],
        "budget": budget,
        "status": status,
        "files_sha256": prov["files_sha256"],
    }
    if run_data.get("deliverable") == "wasm":
        # Only the module plays. bot.py is practice material and never runs in a league.
        game = str(run_data.get("game"))
        module = att_dir / "wasm" / "agent" / game / "bot" / "dist" / "bot.wasm"
        if not module.is_file():
            print(f"warning: {sub_id} has no WASM bot: {module}", file=sys.stderr)
            return None
        files = {
            str(module.relative_to(att_dir)): hashlib.sha256(
                module.read_bytes()
            ).hexdigest()
        }
        sub_dict.update(
            path=str(module.resolve()),
            files_sha256=files,
            build_sha256=build_sha256(files),
            deliverable="wasm",
        )
    hf_meta = _read_hf_manifest(att_dir)
    if hf_meta is not None:
        sub_dict["hf"] = hf_meta
    if contract is not None:
        sub_dict["contract"] = contract
    if parsed_cap == "resources":
        for key in (
            "tool",
            "model",
            "history_isolated",
            "openrouter_guard",
            "local_model_guard",
        ):
            if run_data.get(key) is not None:
                sub_dict[key] = run_data[key]
    for key in ("protocol", "isolation"):
        if run_data.get(key) is not None:
            sub_dict[key] = run_data[key]
    if isinstance(budget_used, dict):
        budget_keys = [
            "cpu_s",
            "gpu_s",
            "cost_usd_list",
            "token_cap_enforced_live",
            "over_cpu_cap",
            "over_token_cap",
        ]
        if parsed_cap == "resources":
            budget_keys += [
                "wall_s",
                "wall_cap_s",
                "wall_enforced_live",
                "over_wall_cap",
                "gpu",
                "gpu_cap_s",
                "over_gpu_cap",
                "max_cores",
                "resource_caps_enforced_live",
                "peak_cores_2s",
                "mem_cap_gb",
                "peak_mem_gb",
                "mem_kills",
                "over_mem_cap",
            ]
        sub_dict["budget_used"] = {
            key: budget_used[key] for key in budget_keys if key in budget_used
        }
        tokens = budget_used.get("tokens")
        if isinstance(tokens, dict):
            sub_dict["budget_used"]["tokens"] = {
                key: tokens[key]
                for key in (
                    "source",
                    "mode",
                    "is_live",
                    "events_count",
                    "price_evidence",
                )
                if key in tokens
            }
    return sub_dict


def find_valid_submissions(
    game_name: str,
    runs_dir: Path,
    agent_filter: list[str] | None = None,
    token_cap_usd: Any = None,
) -> list[dict[str, Any]]:
    """Scan runs_dir for valid submissions for game_name."""
    submissions = []
    if not runs_dir.is_dir():
        return []

    parsed_cap = _parse_league_token_cap(token_cap_usd)

    # Format: runs_dir / <agent> / <game> / <condition> / <attempt>
    # Ignore folders starting with '_' unless runs_dir itself starts with '_'
    for agent_dir in sorted(runs_dir.iterdir()):
        if not agent_dir.is_dir():
            continue
        if agent_dir.name.startswith("_") and not runs_dir.name.startswith("_"):
            continue
        if ".quota" in agent_dir.name:
            continue
        if agent_filter and agent_dir.name not in agent_filter:
            continue

        game_dir = agent_dir / game_name
        if not game_dir.is_dir():
            continue

        for cond_dir in sorted(game_dir.iterdir()):
            if not cond_dir.is_dir():
                continue
            if cond_dir.name.startswith("_") or ".quota" in cond_dir.name:
                continue
            condition = cond_dir.name
            if condition not in ("heuristics", "training"):
                continue

            for att_dir in sorted(cond_dir.iterdir()):
                if not att_dir.is_dir():
                    continue
                if att_dir.name.startswith("_") or ".quota" in att_dir.name:
                    continue
                sub_dict = _evaluate_attempt(
                    att_dir, agent_dir.name, condition, att_dir.name, parsed_cap
                )
                if sub_dict is not None:
                    submissions.append(sub_dict)

    return submissions


def find_extra_submissions(
    game_name: str,
    extra_dir: Path,
    agent_filter: list[str] | None = None,
    token_cap_usd: Any = None,
) -> list[dict[str, Any]]:
    """Scan an extra bot directory for valid peer/reference submissions.

    Supports both:
    - <extra_dir>/<agent>/<attempt>/bot.py (flat per-game layout, e.g. HF cache)
    - <extra_dir>/<agent>/<game>/<condition>/<attempt>/bot.py (standard runs-dir layout)
    """
    if not extra_dir.is_dir():
        print(
            f"warning: extra bots directory does not exist: {extra_dir}",
            file=sys.stderr,
        )
        return []

    parsed_cap = _parse_league_token_cap(token_cap_usd)
    submissions: list[dict[str, Any]] = []

    for agent_dir in sorted(extra_dir.iterdir()):
        if not agent_dir.is_dir():
            continue
        if agent_dir.name.startswith("_") and not extra_dir.name.startswith("_"):
            continue
        if ".quota" in agent_dir.name:
            continue
        if agent_filter and agent_dir.name not in agent_filter:
            continue

        for child in sorted(agent_dir.iterdir()):
            if not child.is_dir():
                continue
            if child.name.startswith("_") or ".quota" in child.name:
                continue
            if (child / "bot.py").is_file():
                condition = _infer_extra_condition(child)
                sub_dict = _evaluate_attempt(
                    child,
                    agent_dir.name,
                    condition,
                    child.name,
                    parsed_cap,
                    expected_game=game_name,
                )
                if sub_dict is not None:
                    submissions.append(sub_dict)
            elif child.name == game_name:
                for cond_dir in sorted(child.iterdir()):
                    if not cond_dir.is_dir():
                        continue
                    if cond_dir.name.startswith("_") or ".quota" in cond_dir.name:
                        continue
                    condition = cond_dir.name
                    if condition not in ("heuristics", "training"):
                        continue
                    for att_dir in sorted(cond_dir.iterdir()):
                        if not att_dir.is_dir():
                            continue
                        if att_dir.name.startswith("_") or ".quota" in att_dir.name:
                            continue
                        sub_dict = _evaluate_attempt(
                            att_dir,
                            agent_dir.name,
                            condition,
                            att_dir.name,
                            parsed_cap,
                        )
                        if sub_dict is not None:
                            submissions.append(sub_dict)

    return submissions


def community_submission(directory: Path | str, game_name: str) -> dict[str, Any]:
    """The entrant record of a built WASM submission (arena/build_submission.sh). Its identity is the module
    that runs; the handle and name come from the path <handle>/<game>/<name>, not from the manifest."""
    path = Path(os.path.abspath(os.fspath(directory)))
    module = wasm_path(str(path))
    if module is None:
        raise ValueError(
            f"not a community submission (needs manifest.toml and Cargo.toml): {path}"
        )
    if not module.is_file():
        raise ValueError(
            f"not built: {module} is missing (run arena/build_submission.sh)"
        )
    manifest = tomllib.loads((path / "manifest.toml").read_text(encoding="utf-8"))
    if manifest.get("game") != game_name:
        raise ValueError(
            f"{path} is a bot for {manifest.get('game')!r}, not {game_name!r}"
        )
    handle, name = path.parent.parent.name, path.name
    files = {f"dist/{module.name}": hashlib.sha256(module.read_bytes()).hexdigest()}
    return {
        "id": f"community/{handle}/{name}",
        "agent": f"community_{handle}_{name}",
        "condition": "community",
        "path": str(path),
        "submission_path": str(path),
        "entry_type": "community",
        "files_sha256": files,
        "build_sha256": build_sha256(files),
        "status": "built",
    }


def _load_reuse_index(
    reuse_leagues: list[Path],
    game_name: str,
    n_games: int,
    unsafe: bool = False,
) -> dict[tuple[str, str], list[dict[str, Any]]]:
    """Index complete, crash-free pairings from prior league.json files by sorted (sha_a, sha_b)."""
    index: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for league_path in reuse_leagues:
        if not league_path.is_file():
            raise FileNotFoundError(f"Previous score file not found: {league_path}")
        try:
            data = json.loads(league_path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise ValueError(
                f"Failed to read previous scores {league_path}: {exc}"
            ) from exc
        if not isinstance(data, dict):
            raise ValueError(f"Previous scores file must be an object: {league_path}")
        if data.get("game") != game_name:
            print(
                f"warning: skipping previous scores {league_path} "
                f"(game {data.get('game')!r} != {game_name!r})",
                file=sys.stderr,
            )
            continue
        if isolation_record.is_unsafe(data.get("isolation")) != unsafe:
            print(
                f"warning: skipping previous scores {league_path}: it was played "
                f"{'sandboxed' if unsafe else 'UNSANDBOXED'} and this run is "
                f"{'UNSANDBOXED' if unsafe else 'sandboxed'}",
                file=sys.stderr,
            )
            continue

        meta = data.get("submission_metadata")
        outcomes_map = data.get("pair_outcomes")
        cross_table = data.get("cross_table")
        diagnostics = data.get("match_diagnostics")
        if not (
            isinstance(meta, dict)
            and isinstance(outcomes_map, dict)
            and isinstance(cross_table, dict)
            and isinstance(diagnostics, list)
        ):
            continue

        for diag in diagnostics:
            if not isinstance(diag, dict):
                continue
            if diag.get("worker_restarts", 0):
                continue
            if diag.get("error") or diag.get("crash"):
                continue
            id_a = diag.get("a")
            id_b = diag.get("b")
            if not isinstance(id_a, str) or not isinstance(id_b, str) or id_a == id_b:
                continue
            meta_a = meta.get(id_a)
            meta_b = meta.get(id_b)
            if not isinstance(meta_a, dict) or not isinstance(meta_b, dict):
                continue
            sha_a = entrant_build_sha(meta_a)
            sha_b = entrant_build_sha(meta_b)
            if not sha_a or not sha_b:
                continue

            raw_outcomes = outcomes_map.get(f"{id_a}||{id_b}")
            flipped_outcomes = False
            if raw_outcomes is None:
                raw_outcomes = outcomes_map.get(f"{id_b}||{id_a}")
                flipped_outcomes = raw_outcomes is not None
            if not isinstance(raw_outcomes, list) or len(raw_outcomes) != n_games:
                continue
            try:
                scores_a = [
                    1.0 - float(v) if flipped_outcomes else float(v)
                    for v in raw_outcomes
                ]
            except (TypeError, ValueError):
                continue
            if not all(math.isfinite(s) and s in (0.0, 0.5, 1.0) for s in scores_a):
                continue

            cross_ab = (
                cross_table.get(id_a, {}).get(id_b)
                if isinstance(cross_table.get(id_a), dict)
                else None
            )
            cross_ba = (
                cross_table.get(id_b, {}).get(id_a)
                if isinstance(cross_table.get(id_b), dict)
                else None
            )
            if not isinstance(cross_ab, dict) or not isinstance(cross_ba, dict):
                continue
            if cross_ab.get("games") != n_games or cross_ba.get("games") != n_games:
                continue
            wins_a = sum(scores_a)
            pts_ab = cross_ab.get("points", cross_ab.get("wins"))
            pts_ba = cross_ba.get("points", cross_ba.get("wins"))
            if (
                not isinstance(pts_ab, (int, float))
                or not isinstance(pts_ba, (int, float))
                or abs(float(pts_ab) - wins_a) > 1e-6
                or abs(float(pts_ba) - (n_games - wins_a)) > 1e-6
            ):
                continue

            failures_a = diag.get("failures_a")
            failures_b = diag.get("failures_b")
            if failures_a is None:
                failures_a = []
            if failures_b is None:
                failures_b = []
            if not isinstance(failures_a, list) or not isinstance(failures_b, list):
                continue

            key = (sha_a, sha_b) if sha_a <= sha_b else (sha_b, sha_a)
            entry = {
                "source": str(league_path),
                "id_a": id_a,
                "id_b": id_b,
                "sha_a": sha_a,
                "sha_b": sha_b,
                "scores_a": scores_a,
                "failures_a": failures_a,
                "failures_b": failures_b,
                "cross_ab": cross_ab,
                "cross_ba": cross_ba,
                "seed": diag.get("seed"),
                "deal": diag.get("deal"),
                "mean_decisions": diag.get("mean_decisions", 0.0),
                "mean_init_s": diag.get("mean_init_s"),
                "cpu_per_move_s": diag.get("cpu_per_move_s"),
                "has_failures": bool(failures_a or failures_b),
            }
            index.setdefault(key, []).append(entry)
    return index


def _lookup_reused_pair(
    reuse_index: dict[tuple[str, str], list[dict[str, Any]]],
    id_i: str,
    id_j: str,
    sha_i: str | None,
    sha_j: str | None,
) -> tuple[dict[str, Any], bool] | None:
    """Find a reusable prior pairing for (id_i, id_j) / (sha_i, sha_j).

    Returns (entry, reversed) where reversed=True means the stored orientation is (j, i).
    Prefers failure-free entries when multiple matches exist.
    """
    if not sha_i or not sha_j:
        return None
    key = (sha_i, sha_j) if sha_i <= sha_j else (sha_j, sha_i)
    candidates = reuse_index.get(key)
    if not candidates:
        return None

    matched: list[tuple[dict[str, Any], bool]] = []
    for entry in candidates:
        if sha_i != sha_j:
            matched.append((entry, entry["sha_a"] != sha_i))
        else:
            if entry["id_a"] == id_i and entry["id_b"] == id_j:
                matched.append((entry, False))
            elif entry["id_a"] == id_j and entry["id_b"] == id_i:
                matched.append((entry, True))

    if not matched:
        return None
    for pair in matched:
        if not pair[0]["has_failures"]:
            return pair
    return matched[0]


def submission_digest(sub: dict[str, Any]) -> str:
    """A submission's content identity: the hashes of its audited files, else its spec (a fixed baseline)."""
    files = sub.get("files_sha256")
    if files:
        return hashlib.sha256(json.dumps(sorted(files.items())).encode()).hexdigest()
    return hashlib.sha256(str(sub["path"]).encode()).hexdigest()


def pairing_deal(
    game_name: str,
    sub_i: dict[str, Any],
    sub_j: dict[str, Any],
    *,
    shared_match_seed: bool,
    seed: int,
) -> str:
    """The deal id of one pairing : its seeds depend on the seed key, the game index and this id only.

    With --shared-match-seed every pairing plays the same deals on purpose, so the id names the shared set; otherwise
    it is the pair of the two submissions' content hashes, which is stable when another entrant joins the league (an
    added submission renumbers every pair_idx, and must not resample already-published pairings).
    """
    if shared_match_seed:
        return f"shared:{game_name}:{int(seed)}"
    a, b = sorted((submission_digest(sub_i), submission_digest(sub_j)))
    return (
        "pair:"
        + hashlib.sha256(json.dumps([game_name, a, b]).encode()).hexdigest()[:32]
    )


def entrant_build_sha(sub: dict[str, Any]) -> str | None:
    """The build identity of a league entrant (files_sha256 digest, not the id)."""
    return sub.get("build_sha256") or build_sha256(sub.get("files_sha256"))


def dedupe_entrants(subs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Drop exact duplicate entries (same id *and* same build); keep the first and say so."""
    seen: set[tuple[str, str | None]] = set()
    kept: list[dict[str, Any]] = []
    for sub in subs:
        key = (sub["id"], entrant_build_sha(sub))
        if key in seen:
            print(
                f"warning: duplicate entrant {sub['id']!r} with the same build "
                f"({(entrant_build_sha(sub) or '')[:8]}); keeping one",
                file=sys.stderr,
            )
            continue
        seen.add(key)
        kept.append(sub)
    return kept


def make_ids_unique(subs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Append the first 8 hex of each build's files_sha256 digest to its entrant id.

    Use when two physical builds legitimately share the logical <agent>/<condition>/a<k> id (for
    example a canonical run and its .overcap retry): the ids stay readable but name one build each.
    """
    for sub in subs:
        if sub.get("entry_type") == "anchor" or str(sub.get("id", "")).startswith(
            "baseline:"
        ):
            continue
        sha = entrant_build_sha(sub)
        if sha:
            sub["logical_id"] = sub["id"]
            sub["id"] = f"{sub['id']}-{sha[:8]}"
    return subs


def entrant_provenance_errors(subs: list[dict[str, Any]]) -> list[str]:
    """Refuse a league whose ids cannot say which build they measured .

    Two conflicts are fatal:
    - one id names two different builds (same logical run, different files_sha256);
    - one build appears under two ids (the same files_sha256 entered twice).
    Both messages carry the submission paths so the conflicting workspaces can be inspected.
    """
    errors: list[str] = []
    by_id: dict[str, tuple[str, str]] = {}
    by_build: dict[str, tuple[str, str]] = {}
    for sub in subs:
        sid = str(sub.get("id", ""))
        if sub.get("entry_type") == "anchor" or sid.startswith("baseline:"):
            continue
        sha = entrant_build_sha(sub)
        path = sub.get("submission_path") or sub.get("path") or "(unknown path)"
        if not sha:
            errors.append(
                f"id {sid!r}: no files_sha256 recorded, cannot identify the build ({path})"
            )
            continue
        prev_id = by_id.get(sid)
        if prev_id is not None and prev_id[0] != sha:
            errors.append(
                f"id {sid!r} names two different builds: {prev_id[1]} ({prev_id[0][:8]}) "
                f"and {path} ({sha[:8]})"
            )
        elif prev_id is None:
            by_id[sid] = (sha, path)
        prev_build = by_build.get(sha)
        if prev_build is not None and prev_build[0] != sid:
            errors.append(
                f"build {sha[:8]} appears under two ids: {prev_build[0]!r} ({prev_build[1]}) "
                f"and {sid!r} ({path})"
            )
        elif prev_build is None:
            by_build[sha] = (sid, path)
    return errors


def get_default_games_per_pair(game_name: str) -> int:
    """Return default games per pair (games_final from config)."""
    try:
        cfg = load_config()
        limits = get_game_limits(game_name, cfg)
        return int(limits.get("games_final", 200))
    except Exception:
        return 200


def run_league(
    game_name: str,
    games_per_pair: int | None = None,
    agent_filter: list[str] | None = None,
    runs_dir: Path | str | None = None,
    output_dir: Path | str | None = None,
    workers: int = 4,
    seed: int = 42,
    tag_fresh_bots_per_game: bool = False,
    shared_match_seed: bool = False,
    reuse_bots: bool = False,
    token_cap_usd: Any = None,
    anchors: list[str] | None = None,
    checkpoint_dir: Path | str | None = None,
    unique_ids: bool = False,
    extra_bot_dirs: list[Path | str] | None = None,
    reuse_leagues: list[Path | str] | None = None,
    report_prefix: str = "league",
    focus_agent: str | None = None,
    submission_dirs: list[Path | str] | None = None,
    move_time_s: float | None = None,
) -> dict[str, Any]:
    """Execute round-robin league and produce JSON and Markdown outputs.

    every engine goes through the same referee; a fresh Bot is built for every game unless
    reuse_bots (legacy behaviour, one Bot per seat per worker). tag_fresh_bots_per_game is the legacy flag, now the
    default for every game, and is accepted for old scripts."""
    if reuse_bots and tag_fresh_bots_per_game:
        raise ValueError("--reuse-bots contradicts --tag-fresh-bots-per-game")

    cfg = load_config()
    limits = dict(get_game_limits(game_name, cfg))
    if move_time_s is not None:
        if move_time_s <= 0:
            raise ValueError("--move-time must be positive")
        limits["move_time_s"] = float(move_time_s)
    limits["reuse_bots"] = bool(reuse_bots)
    engine = engine_of(game_name)
    seat_view = bool(get_adapter(game_name).seat_view_supported)
    # which path this league's TAG games ran on - each bot in its own sandboxed process
    # with its own JVM, or the in-process referee (excluded games, or BENCH_TAG_BOT_PROCESS not 1).
    tag_bot_process = engine == "tag" and use_tag_bot_process(game_name)

    harness_cfg = get_harness_config(cfg)
    num_workers = workers if workers > 0 else harness_cfg.get("workers", 4)

    init_time_cap = limits.get("init_time_s")
    move_time_cap = limits.get("move_time_s")
    match_seed_strategy = "shared" if shared_match_seed else "pair_indexed"
    bot_lifecycle = "reused_per_worker" if reuse_bots else "fresh_per_game"

    if games_per_pair is None or games_per_pair <= 0:
        n_games = get_default_games_per_pair(game_name)
    else:
        n_games = int(games_per_pair)

    if runs_dir is None:
        runs_path = PROJECT_ROOT / "runs"
    else:
        # Keep the path the caller used (symlinks included) so provenance says which workspace was
        # scanned, not where a link happened to resolve.
        runs_path = Path(os.path.abspath(os.fspath(runs_dir)))

    parsed_cap = _parse_league_token_cap(token_cap_usd)
    subs = find_valid_submissions(
        game_name, runs_path, agent_filter, token_cap_usd=parsed_cap
    )
    extra_paths = [Path(os.path.abspath(os.fspath(d))) for d in (extra_bot_dirs or [])]
    for extra_path in extra_paths:
        subs.extend(
            find_extra_submissions(
                game_name, extra_path, agent_filter, token_cap_usd=parsed_cap
            )
        )
    subs.extend(community_submission(d, game_name) for d in submission_dirs or [])
    reuse_paths = [Path(os.path.abspath(os.fspath(p))) for p in (reuse_leagues or [])]
    run_isolation = isolation_record.current()
    reuse_index = (
        _load_reuse_index(
            reuse_paths,
            game_name,
            n_games,
            unsafe=isolation_record.is_unsafe(run_isolation),
        )
        if reuse_paths
        else {}
    )
    anchor_names = list(anchors or [])
    allowed_baselines = PUBLIC_BASELINES.get(game_name, []) + HELDOUT_BASELINES.get(
        game_name, []
    )
    if len(anchor_names) != len(set(anchor_names)) or any(
        name not in allowed_baselines for name in anchor_names
    ):
        raise ValueError(
            f"Expected distinct registered anchors for {game_name}, from {allowed_baselines}"
        )
    for name in anchor_names:
        subs.append(
            {
                "id": f"baseline:{name}",
                "agent": f"baseline_{name}",
                "condition": "anchor",
                "path": f"baseline:{name}",
                "entry_type": "anchor",
                "status": "fixed",
            }
        )

    # every entrant must say exactly which physical build it is. Refuse ambiguous
    # leagues before any match is played; --unique-ids resolves the shared-id case by appending
    # the first 8 hex of each build's files_sha256.
    subs = dedupe_entrants(subs)
    if unique_ids:
        subs = make_ids_unique(subs)
    provenance_errors = entrant_provenance_errors(subs)
    if provenance_errors:
        print(
            f"\nRefusing to score bots for {game_name}: entrant provenance conflicts:",
            file=sys.stderr,
        )
        for error in provenance_errors:
            print(f"  - {error}", file=sys.stderr)
        print(
            "  Re-run with --unique-ids to append the first 8 hex of files_sha256 to each id "
            "(this fixes shared ids, not one build entered under two ids).",
            file=sys.stderr,
        )
        raise ProvenanceConflict(
            f"{len(provenance_errors)} entrant provenance conflict(s) for {game_name}"
        )

    K = len(subs)
    checkpoints = (
        LeagueCheckpoints(
            checkpoint_dir, game_name, limits, num_workers, bool(anchor_names)
        )
        if checkpoint_dir is not None and K >= 2
        else None
    )

    print("============================================================")
    print(f"Scoring bots for {game_name}")
    print(f"Runs directory: {runs_path}")
    if extra_paths:
        print(f"Extra bot directories: {', '.join(str(p) for p in extra_paths)}")
    if reuse_paths:
        print(f"Reuse leagues: {', '.join(str(p) for p in reuse_paths)}")
    print(f"Found {K} valid submissions.")
    print(
        f"Games per pair: {n_games} | Workers: {num_workers} (requested: {workers}) | Seed: {seed} ({match_seed_strategy})"
    )
    print(
        f"Engine: {engine} | Bot lifecycle: {bot_lifecycle}"
        + (
            f" | TAG bots: {'own processes' if tag_bot_process else 'in-process'}"
            if engine == "tag"
            else ""
        )
    )
    print("============================================================")

    sub_ids = [s["id"] for s in subs]
    is_imperfect = GAME_INFO.get(game_name, {}).get("information") == "imperfect"

    # Pair outcomes: (i, j) -> list of returns of i vs j
    pair_outcomes: dict[
        tuple[int, int], list[float]
    ] = {}  # per game: score - 0.5 (>0 win, 0 draw)
    pair_returns: dict[
        tuple[int, int], list[float]
    ] = {}  # per game: engine-native return of i
    pair_results: dict[str, dict[str, dict[str, Any]]] = {sid: {} for sid in sub_ids}

    win_matrix = np.zeros((K, K), dtype=float)

    diagnostics = []
    # Load-checked scoring: the move limit is wall clock, so a league played on a busy
    # machine hands every bot less compute per move (search bots lose more than heuristic ones).
    # Record the load this league actually saw, per pairing and for the league as a whole.
    logical_cpus = os.cpu_count()
    cores = physical_cores()
    league_load_before = load_averages()
    distinct_game_seeds: set[int] = (
        set()
    )  # the true-game seeds of the whole schedule (reported for evidence)
    pair_idx = 0
    reused_pairs = 0
    played_pairs = 0
    targets = {i for i, sub in enumerate(subs) if sub["agent"] == focus_agent}
    if focus_agent and not 0 < len(targets) < K:
        raise ValueError("Scoring requires both the target and opponents")
    total_pairs = len(targets) * (K - len(targets)) if focus_agent else K * (K - 1) // 2
    for i in range(K):
        for j in range(i + 1, K):
            if focus_agent and ((i in targets) == (j in targets)):
                continue
            pair_idx += 1
            sub_i = subs[i]
            sub_j = subs[j]
            id_i = sub_i["id"]
            id_j = sub_j["id"]

            # a pairing's seeds depend on the key, the game index and this deal id -- never on
            # pair_idx, so adding an entrant renumbers nothing that was already played.
            deal = pairing_deal(
                game_name, sub_i, sub_j, shared_match_seed=shared_match_seed, seed=seed
            )
            m_seed = seed
            checkpoint = (
                checkpoints.path(sub_i, sub_j, n_games, m_seed, deal)
                if checkpoints
                else None
            )
            res = (
                checkpoints.load(
                    checkpoint, game_name, sub_i["path"], sub_j["path"], n_games, m_seed
                )
                if checkpoint is not None
                else None
            )
            reused_hit = (
                None
                if res is not None or not reuse_index
                else _lookup_reused_pair(
                    reuse_index,
                    id_i,
                    id_j,
                    entrant_build_sha(sub_i),
                    entrant_build_sha(sub_j),
                )
            )
            if reused_hit is not None:
                entry, reversed_pair = reused_hit
                reused_pairs += 1
                print(
                    f"[{pair_idx}/{total_pairs}] Reused {id_i} vs {id_j} ({n_games} games) from {entry['source']}",
                    flush=True,
                )
                scores_i = (
                    [1.0 - s for s in entry["scores_a"]]
                    if reversed_pair
                    else list(entry["scores_a"])
                )
                failures_i = copy.deepcopy(
                    entry["failures_b"] if reversed_pair else entry["failures_a"]
                )
                failures_j = copy.deepcopy(
                    entry["failures_a"] if reversed_pair else entry["failures_b"]
                )
                mean_init = entry["mean_init_s"]
                if (
                    reversed_pair
                    and isinstance(mean_init, list)
                    and len(mean_init) == 2
                ):
                    mean_init = [mean_init[1], mean_init[0]]
                cpu_pm = entry["cpu_per_move_s"]
                if reversed_pair and isinstance(cpu_pm, list) and len(cpu_pm) == 2:
                    cpu_pm = [cpu_pm[1], cpu_pm[0]]
                pair_deal = entry["deal"] or deal
                pair_seed = entry["seed"] if entry["seed"] is not None else m_seed
                deal_seed_rows = deal_seeds(game_name, pair_deal, range(n_games))
                distinct_game_seeds.update(row[0] for row in deal_seed_rows.values())
                diagnostics.append(
                    {
                        "a": id_i,
                        "b": id_j,
                        "seed": pair_seed,
                        "deal": pair_deal,
                        "checkpoint_reused": True,
                        "reused_from": entry["source"],
                        "match_wall_s": None,
                        "load_before": None,
                        "load_after": None,
                        "failures_a": failures_i,
                        "failures_b": failures_j,
                        "worker_restarts": 0,
                        "mean_decisions": entry["mean_decisions"],
                        "mean_init_s": copy.deepcopy(mean_init),
                        "cpu_per_move_s": copy.deepcopy(cpu_pm),
                    }
                )
                pair_outcomes[(i, j)] = [s - 0.5 for s in scores_i]
                w_i = float(sum(scores_i))
                w_j = float(n_games - w_i)
                d = float(sum(1 for s in scores_i if s == 0.5))
                win_matrix[i, j] = w_i
                win_matrix[j, i] = w_j
                cross_ij = copy.deepcopy(
                    entry["cross_ba"] if reversed_pair else entry["cross_ab"]
                )
                cross_ji = copy.deepcopy(
                    entry["cross_ab"] if reversed_pair else entry["cross_ba"]
                )
                cross_ij.setdefault("points", w_i)
                cross_ij.setdefault("opponent_points", w_j)
                cross_ij.setdefault("draws", d)
                cross_ij.setdefault(
                    "score_rate",
                    cross_ij.get("win_rate", w_i / n_games if n_games > 0 else 0.0),
                )
                cross_ji.setdefault("points", w_j)
                cross_ji.setdefault("opponent_points", w_i)
                cross_ji.setdefault("draws", d)
                cross_ji.setdefault(
                    "score_rate",
                    cross_ji.get("win_rate", w_j / n_games if n_games > 0 else 0.0),
                )
                pair_results[id_i][id_j] = cross_ij
                pair_results[id_j][id_i] = cross_ji
                continue

            reused = res is not None
            if reused:
                reused_pairs += 1
                print(
                    f"[{pair_idx}/{total_pairs}] Restored {id_i} vs {id_j} ({n_games} games)",
                    flush=True,
                )
                match_wall_s = None
                load_before = load_after = None
            else:
                played_pairs += 1
                print(
                    f"[{pair_idx}/{total_pairs}] Playing {id_i} vs {id_j} ({n_games} games)...",
                    flush=True,
                )
                load_before = load_averages()
                started = time.monotonic()
                res = run_match(
                    game_name=game_name,
                    spec_a=sub_i["path"],
                    spec_b=sub_j["path"],
                    games=n_games,
                    seed=m_seed,
                    workers=num_workers,
                    limits=limits,
                    early_stop=False,
                    deal=deal,
                )
                match_wall_s = round(time.monotonic() - started, 3)
                load_after = load_averages()
                if len(res.returns_a) != n_games or len(res.returns_b) != n_games:
                    raise RuntimeError(f"Incomplete matchup: {id_i} vs {id_j}")
                if checkpoint is not None:
                    checkpoints.save(checkpoint, res)
                print(
                    f"[{pair_idx}/{total_pairs}] Finished in {match_wall_s:.1f}s",
                    flush=True,
                )
            deal_seed_rows = deal_seeds(game_name, deal, range(n_games))
            distinct_game_seeds.update(row[0] for row in deal_seed_rows.values())
            diagnostics.append(
                {
                    "a": id_i,
                    "b": id_j,
                    "seed": m_seed,
                    "deal": deal,
                    "checkpoint_reused": reused,
                    "match_wall_s": match_wall_s,
                    # [1-min, 5-min, 15-min] around the pairing; None when a checkpoint was restored
                    # (nothing was played, so the load of some other run says nothing about these games).
                    "load_before": load_before,
                    "load_after": load_after,
                    "failures_a": res.failures_a,
                    "failures_b": res.failures_b,
                    "worker_restarts": res.worker_restarts,
                    "mean_decisions": round(float(np.mean(res.decisions)), 2)
                    if res.decisions
                    else 0.0,
                    "mean_init_s": [
                        round(float(np.mean([x[k] for x in res.init_s])), 4)
                        for k in (0, 1)
                    ]
                    if res.init_s
                    else None,
                    # Referee-measured CPU seconds per move, per role: [mean of the games' means, max of their maxima].
                    "cpu_per_move_s": [
                        [
                            round(float(np.mean([g[k][0] for g in res.cpu_s])), 5),
                            round(float(max(g[k][1] for g in res.cpu_s)), 5),
                        ]
                        for k in (0, 1)
                    ]
                    if res.cpu_s
                    else None,
                }
            )

            # Outcomes from perspective of i
            ret_i = res.returns_a
            pair_outcomes[(i, j)] = [s - 0.5 for s in res.scores_a]
            pair_returns[(i, j)] = ret_i

            w_i = res.wins_a
            w_j = res.wins_b
            d = res.draws
            # engine.py already counts a draw as 0.5 in wins_a / wins_b
            win_matrix[i, j] = w_i
            win_matrix[j, i] = w_j

            mean_i, low_i, up_i = mean_confidence_interval(ret_i)
            # Perspective of j
            ret_j = list(res.returns_b)
            mean_j, low_j, up_j = mean_confidence_interval(ret_j)

            wr_i = w_i / n_games if n_games > 0 else 0.0
            wr_j = w_j / n_games if n_games > 0 else 0.0

            pair_results[id_i][id_j] = {
                "games": n_games,
                "wins": w_i,
                "losses": w_j,
                "draws": d,
                "points": w_i,
                "opponent_points": w_j,
                "win_rate": round(wr_i, 4),
                "score_rate": round(wr_i, 4),
                "mean_return": round(mean_i, 4),
                "mean_return_95": [round(low_i, 4), round(up_i, 4)],
            }
            pair_results[id_j][id_i] = {
                "games": n_games,
                "wins": w_j,
                "losses": w_i,
                "draws": d,
                "points": w_j,
                "opponent_points": w_i,
                "win_rate": round(wr_j, 4),
                "score_rate": round(wr_j, 4),
                "mean_return": round(mean_j, 4),
                "mean_return_95": [round(low_j, 4), round(up_j, 4)],
            }

            if res.margins_a:
                mean_margin_i = float(np.mean(res.margins_a))
                pair_results[id_i][id_j]["mean_score_margin"] = round(mean_margin_i, 4)
                pair_results[id_j][id_i]["mean_score_margin"] = round(-mean_margin_i, 4)
            if (table := res.table_summary()) is not None:
                pair_results[id_i][id_j]["table_result"] = table
                pair_results[id_j][id_i]["table_result"] = res.table_summary(
                    reverse=True
                )

    # League-level machine load: every 1-min sample taken around a played pairing, plus the two
    # ends of the league. leaderboard.py compares the mean against a threshold (default: the
    # physical core count), because a loaded machine silently starves the search bots.
    league_load_after = load_averages()
    load_samples = [
        sample[0] for sample in (league_load_before, league_load_after) if sample
    ]
    for diag in diagnostics:
        load_samples.extend(
            sample[0] for sample in (diag["load_before"], diag["load_after"]) if sample
        )
    load_summary = {
        "logical_cpus": logical_cpus,
        "physical_cores": cores,
        "workers": num_workers,
        "requested_workers": workers,
        "load_before": league_load_before,
        "load_after": league_load_after,
        "load_samples": len(load_samples),
        "played_pairings": sum(
            1 for diag in diagnostics if not diag["checkpoint_reused"]
        ),
        "load_1m_mean": round(float(np.mean(load_samples)), 3)
        if load_samples
        else None,
        "load_1m_max": round(float(max(load_samples)), 3) if load_samples else None,
    }

    # Bradley-Terry ratings
    thetas = fit_bradley_terry(win_matrix)
    ci_low, ci_high = bootstrap_bradley_terry(
        pair_outcomes, K, num_bootstraps=500, seed=seed
    )

    ratings_dict: dict[str, dict[str, Any]] = {}
    for idx, sid in enumerate(sub_ids):
        tot_w = sum(pair_results[sid][other]["wins"] for other in pair_results[sid])
        tot_l = sum(pair_results[sid][other]["losses"] for other in pair_results[sid])
        tot_d = sum(pair_results[sid][other]["draws"] for other in pair_results[sid])
        tot_g = sum(pair_results[sid][other]["games"] for other in pair_results[sid])
        wr = tot_w / tot_g if tot_g > 0 else 0.0

        r_entry: dict[str, Any] = {
            "bradley_terry": round(float(thetas[idx]), 4) if len(thetas) > idx else 0.0,
            "ci_95": [
                round(float(ci_low[idx]), 4) if len(ci_low) > idx else 0.0,
                round(float(ci_high[idx]), 4) if len(ci_high) > idx else 0.0,
            ],
            "win_rate": round(wr, 4),
            "points": round(tot_w, 1),
            "draws": round(tot_d, 1),
        }
        margins = [
            pair_results[sid][other]["mean_score_margin"]
            for other in pair_results[sid]
            if "mean_score_margin" in pair_results[sid][other]
        ]
        if margins:
            r_entry["mean_score_margin"] = round(float(np.mean(margins)), 4)
        ratings_dict[sid] = r_entry

    # Agent condition comparison: training vs heuristics
    agent_map: dict[str, dict[str, list[str]]] = {}
    for s in subs:
        agent_map.setdefault(s["agent"], {"training": [], "heuristics": []})
        agent_map[s["agent"]].setdefault(s["condition"], []).append(s["id"])

    agent_h2h: dict[str, Any] = {}
    for agent, conds in sorted(agent_map.items()):
        tr_subs = conds["training"]
        he_subs = conds["heuristics"]
        if not tr_subs or not he_subs:
            continue

        all_tr_returns: list[float] = []
        tr_wins = 0.0
        he_wins = 0.0
        h2h_draws = 0.0

        for tr_id in tr_subs:
            for he_id in he_subs:
                match_data = pair_results.get(tr_id, {}).get(he_id)
                if match_data:
                    tr_wins += match_data["wins"]
                    he_wins += match_data["losses"]
                    h2h_draws += match_data["draws"]
                    idx_tr = sub_ids.index(tr_id)
                    idx_he = sub_ids.index(he_id)
                    if (idx_tr, idx_he) in pair_returns:
                        all_tr_returns.extend(pair_returns[(idx_tr, idx_he)])
                    elif (idx_he, idx_tr) in pair_returns:
                        all_tr_returns.extend(
                            [-r for r in pair_returns[(idx_he, idx_tr)]]
                        )

        total_h2h_games = len(all_tr_returns)
        if total_h2h_games > 0:
            tr_wr = tr_wins / total_h2h_games
            wr_low, wr_high = wilson_score_interval(tr_wins, total_h2h_games)
            mean_ret, ret_low, ret_up = mean_confidence_interval(all_tr_returns)

            agent_h2h[agent] = {
                "training_submissions": sorted(tr_subs),
                "heuristics_submissions": sorted(he_subs),
                "games": total_h2h_games,
                "training_wins": tr_wins,
                "heuristics_wins": he_wins,
                "training_points": tr_wins,
                "heuristics_points": he_wins,
                "draws": h2h_draws,
                "win_rate": round(tr_wr, 4),
                "win_rate_95": [round(wr_low, 4), round(wr_high, 4)],
                "mean_return": round(mean_ret, 4),
                "mean_return_95": [round(ret_low, 4), round(ret_up, 4)],
            }

    # Prepare structured JSON output
    league_json_data = {
        "game": game_name,
        "is_imperfect": is_imperfect,
        "games_per_pair": n_games,
        "submissions": sub_ids,
        **({"focus_agent": focus_agent} if focus_agent else {}),
        "seed": seed,
        "requested_workers": workers,
        "used_workers": num_workers,
        "workers": num_workers,
        "worker_settings": {
            "requested": workers,
            "used": num_workers,
        },
        "init_time_s": init_time_cap,
        "move_time_s": move_time_cap,
        "init_move_caps": {
            "init_time_s": init_time_cap,
            "move_time_s": move_time_cap,
        },
        "limits": {
            "init_time_s": init_time_cap,
            "move_time_s": move_time_cap,
        },
        "match_seed_strategy": match_seed_strategy,
        "shared_match_seed": bool(shared_match_seed),
        "seed_key_fingerprint": seed_key_fingerprint(),
        "distinct_game_seeds": len(distinct_game_seeds),
        "contract": "v6",
        "provenance_schema": "v7",
        "engine": engine,
        "isolation": run_isolation,
        "seat_view": seat_view,
        "tag_bot_process": tag_bot_process,
        "score": "win 1, draw 0.5, loss 0; Bradley-Terry on scores; mean_return and mean_score_margin secondary",
        "bot_lifecycle": bot_lifecycle,
        "tag_lifecycle": bot_lifecycle,
        "tag_fresh_bots_per_game": not reuse_bots,
        "submission_metadata": {
            s["id"]: {
                key: s[key]
                for key in (
                    "entry_type",
                    "budget",
                    "status",
                    "files_sha256",
                    "build_sha256",
                    "submission_path",
                    "run_id",
                    "run_json",
                    "attempt_dir",
                    "logical_id",
                    "contract",
                    "tool",
                    "model",
                    "history_isolated",
                    "openrouter_guard",
                    "local_model_guard",
                    "protocol",
                    "isolation",
                    "budget_used",
                    "hf",
                )
                if key in s and s[key] is not None
            }
            for s in subs
        },
        "reused_pairs": reused_pairs,
        "played_pairs": played_pairs,
        "match_diagnostics": diagnostics,
        "load": load_summary,
        "ratings": ratings_dict,
        "cross_table": pair_results,
        "agent_h2h": agent_h2h,
    }

    if extra_paths:
        league_json_data["extra_bot_dirs"] = [str(p) for p in extra_paths]
    if reuse_paths:
        league_json_data["reuse_leagues"] = [str(p) for p in reuse_paths]
    if parsed_cap is not None:
        league_json_data["token_cap_usd"] = parsed_cap
        if parsed_cap == "resources":
            league_json_data["resource_accounting"] = "v7.3"
        if any(s.get("contract") == "v6.1" for s in subs):
            league_json_data["contract"] = "v6.1"
    if engine == "rust":
        league_json_data["engine_contract"] = "v6.2"
    # Always record per-deal scores ("id_i||id_j" -> [1, 0.5, 0] in i's perspective) so
    # --reuse-league can reuse complete pairings without replaying (and joint resampling works
    # when shared_match_seed is true).
    league_json_data["pair_outcomes"] = {
        f"{sub_ids[i]}||{sub_ids[j]}": [v + 0.5 for v in outcomes]
        for (i, j), outcomes in pair_outcomes.items()
    }

    # Prepare Markdown report
    md_lines = []
    md_lines.append(f"# Bot scores for `{game_name}`\n")
    md_lines.append(f"- **Game ID**: `{game_name}`")
    md_lines.append(f"- **Submissions Evaluated**: {K}")
    md_lines.append(f"- **Games per Matchup**: {n_games}")
    md_lines.append(
        f"- **Information Type**: {'Imperfect' if is_imperfect else 'Perfect'}"
    )
    if parsed_cap is not None:
        label = "Resource Budget" if parsed_cap == "resources" else "Token Cap"
        md_lines.append(f"- **{label}**: {describe_token_cap(parsed_cap)[0]}")
    md_lines.append("")

    md_lines.append("## Benchmark Configuration & Diagnostics\n")
    md_lines.append(f"- **Workers**: requested {workers}, used {num_workers}")
    md_lines.append(
        f"- **Limits**: move_time_s={move_time_cap}, init_time_s={init_time_cap}"
    )
    md_lines.append(
        f"- **Match-Seed Strategy**: `{match_seed_strategy}` (base seed: {seed})"
    )
    md_lines.append(
        f"- **Seed key**: `{seed_key_fingerprint()}` (fingerprint only; the key file is never recorded)"
    )
    md_lines.append(
        f"- **Distinct game seeds**: {len(distinct_game_seeds)} for {n_games * total_pairs} games"
    )
    md_lines.append(
        f"- **Engine**: `{engine}` (seat view {'yes' if seat_view else 'no'})"
    )
    if anchor_names:
        md_lines.append(f"- **Fixed reference opponents**: {', '.join(anchor_names)}")
    md_lines.append(f"- **Bot Lifecycle**: `{bot_lifecycle}`\n")

    forfeits = sum(
        len(pair["failures_a"]) + len(pair["failures_b"]) for pair in diagnostics
    )
    md_lines.append(
        f"- **Games forfeited due to bot errors**: {forfeits} of {n_games * total_pairs}. "
        "The JSON records the game index, seat and cause for each failure.\n"
    )
    md_lines.append("## 1. Bradley–Terry Leaderboard\n")
    ranked_indices = sorted(
        range(K),
        key=lambda idx: thetas[idx] if len(thetas) > idx else -999,
        reverse=True,
    )
    md_lines.append(
        "| Rank | Submission | Condition | Bradley–Terry Rating (95% CI) | Score Rate | Mean Margin | Total Points (Draw=0.5) | Opponent Points | Draws |"
    )
    md_lines.append("|---|---|---|---|---|---|---|---|---|")
    for rank, idx in enumerate(ranked_indices, start=1):
        sid = sub_ids[idx]
        sub_info = subs[idx]
        bt_val = ratings_dict[sid]["bradley_terry"]
        ci_str = f"[{ratings_dict[sid]['ci_95'][0]:+.3f}, {ratings_dict[sid]['ci_95'][1]:+.3f}]"
        tot_w = sum(pair_results[sid][other]["wins"] for other in pair_results[sid])
        tot_l = sum(pair_results[sid][other]["losses"] for other in pair_results[sid])
        tot_d = sum(pair_results[sid][other]["draws"] for other in pair_results[sid])
        wr_val = ratings_dict[sid].get("win_rate", 0.0)
        margin_val = ratings_dict[sid].get("mean_score_margin", 0.0)
        md_lines.append(
            f"| {rank} | `{sid}` | {sub_info['condition']} | **{bt_val:+.3f}** {ci_str} | {wr_val * 100:.1f}% | {margin_val:+.2f} | {tot_w:.1f} | {tot_l:.1f} | {tot_d:.1f} |"
        )

    md_lines.append(
        "\n*Draws are counted as half points (0.5). Points totals represent wins + 0.5 * draws rather than outright wins.*"
    )

    md_lines.append("\n## 2. Cross-Table Matrix\n")
    metric_label = "Score Rate"
    md_lines.append(
        f"*Values indicate row performance against column ({metric_label}). Draws count as 0.5 points.*\n"
    )

    header = ["Submission"] + [f"`{s['id']}`" for s in subs]
    md_lines.append("| " + " | ".join(header) + " |")
    md_lines.append("| " + " | ".join(["---"] * len(header)) + " |")

    for i in range(K):
        row_id = sub_ids[i]
        row_cells = [f"`{row_id}`"]
        for j in range(K):
            if sub_ids[j] not in pair_results[row_id]:
                row_cells.append("-")
            else:
                col_id = sub_ids[j]
                m = pair_results[row_id][col_id]
                row_cells.append(f"{m['win_rate'] * 100:.1f}%")
        md_lines.append("| " + " | ".join(row_cells) + " |")

    if any(
        "table_result" in pair_results[a][b] for a in sub_ids for b in pair_results[a]
    ):
        md_lines.append("\n### Official table winners\n")
        md_lines.append(
            "Wins count engine-declared winners among games with a terminal result. "
            "Shared winners can contribute to multiple columns.\n"
        )
        md_lines.append(
            "| Submission A | Submission B | Games with result | Games without result | A wins | B wins | Built-in winner games | Shared winner games |"
        )
        md_lines.append("|---|---|---:|---:|---:|---:|---:|---:|")
        for i, a in enumerate(sub_ids):
            for b in sub_ids[i + 1 :]:
                if (
                    table := pair_results[a].get(b, {}).get("table_result")
                ) is not None:
                    md_lines.append(
                        f"| `{a}` | `{b}` | {table['games_with_result']} | "
                        f"{table['games_without_result']} | {table['wins_a']} | {table['wins_b']} | "
                        f"{table['built_in_winner_games']} | {table['shared_winner_games']} |"
                    )

    md_lines.append("\n## 3. Agent Head-to-Head: Training vs Heuristics\n")
    if agent_h2h:
        md_lines.append(
            "| Agent | Games | Training Win Rate (95% CI) | Mean Return (95% CI) |"
        )
        md_lines.append("|---|---|---|---|")
        for ag, h_data in sorted(agent_h2h.items()):
            wr_pct = f"{h_data['win_rate'] * 100:.1f}% [{h_data['win_rate_95'][0] * 100:.1f}%, {h_data['win_rate_95'][1] * 100:.1f}%]"
            ret_str = f"{h_data['mean_return']:+.3f} [{h_data['mean_return_95'][0]:+.3f}, {h_data['mean_return_95'][1]:+.3f}]"
            md_lines.append(f"| `{ag}` | {h_data['games']} | {wr_pct} | {ret_str} |")
    else:
        md_lines.append(
            "*No agents with both training and heuristics submissions for this game.*"
        )

    md_lines.append("\n## 4. Match Diagnostics & Integrity\n")
    md_lines.append(f"- **Total Matchups**: {total_pairs}")
    md_lines.append(f"- **Total Games**: {n_games * total_pairs}")
    md_lines.append(
        f"- **Match-Seed Strategy**: `{match_seed_strategy}` (base seed: `{seed}`)"
    )
    md_lines.append(
        f"- **Worker Configuration**: requested `{workers}`, used `{num_workers}`"
    )
    md_lines.append(
        f"- **Time Limits**: init cap `{init_time_cap}s`, move cap `{move_time_cap}s`"
    )
    if load_summary["load_1m_mean"] is not None:
        md_lines.append(
            f"- **Machine load**: 1-min mean `{load_summary['load_1m_mean']:.2f}`, "
            f"max `{load_summary['load_1m_max']:.2f}` over {load_summary['load_samples']} samples; "
            f"workers `{num_workers}`, logical CPUs `{logical_cpus}`, physical cores "
            f"`{cores if cores is not None else 'unknown'}` (compare against the physical core count)"
        )
    md_lines.append(f"- **Bot Lifecycle**: `{bot_lifecycle}`")
    md_lines.append(
        f"- **Bot Forfeits / Failures**: {forfeits} of {n_games * total_pairs} games\n"
    )

    if diagnostics:
        md_lines.append("| Matchup | Deal | Failures A | Failures B |")
        md_lines.append("|---|---|---|---|")
        for diag in diagnostics:
            md_lines.append(
                f"| `{diag['a']}` vs `{diag['b']}` | `{diag['deal']}` | {len(diag.get('failures_a', []))} | {len(diag.get('failures_b', []))} |"
            )
        md_lines.append("")

    if forfeits > 0:
        md_lines.append("### Forfeit Details\n")
        md_lines.append("| Matchup | Deal | Seat | Failure Type | Details |")
        md_lines.append("|---|---|---|---|---|")
        for diag in diagnostics:
            pair_label = f"`{diag['a']}` vs `{diag['b']}`"
            s = diag["deal"]
            for fa in diag.get("failures_a", []):
                md_lines.append(
                    f"| {pair_label} | {s} | Seat 0 (`{diag['a']}`) | {fa.get('failure_type', 'unknown')} | {fa.get('details', '')} |"
                )
            for fb in diag.get("failures_b", []):
                md_lines.append(
                    f"| {pair_label} | {s} | Seat 1 (`{diag['b']}`) | {fb.get('failure_type', 'unknown')} | {fb.get('details', '')} |"
                )
        md_lines.append("")
    else:
        md_lines.append(
            "*No bot execution failures or forfeits were recorded across any matchup.*\n"
        )

    md_lines.append("\n## 5. Build Provenance \n")
    md_lines.append(
        "A build is identified by `build_sha256`, the digest of its `files_sha256` mapping, not by "
        "the submission id: the same id has named different physical builds in different `runs*` "
        "directories. The JSON `submission_metadata` records every entrant's `submission_path`, "
        "`run_id`, `run_json` fields and per-file `files_sha256`.\n"
    )
    md_lines.append("| Entrant | Build sha256 | Submission path | Run id | run.json |")
    md_lines.append("|---|---|---|---|---|")
    for s in subs:
        if s.get("entry_type") == "anchor" or str(s.get("id", "")).startswith(
            "baseline:"
        ):
            continue
        fields = s.get("run_json") or {}
        field_str = ", ".join(f"{key}={value}" for key, value in fields.items()) or "-"
        build = s.get("build_sha256") or ""
        md_lines.append(
            f"| `{s['id']}` | `{build[:16]}` | `{s.get('submission_path', '-')}` | "
            f"`{s.get('run_id', '-')}` | {field_str} |"
        )
    md_lines.append("")

    # Write output files
    if output_dir is None:
        results_dir = PROJECT_ROOT / "results"
    else:
        results_dir = Path(output_dir).resolve()
    results_dir.mkdir(parents=True, exist_ok=True)
    out_json = results_dir / f"{report_prefix}_{game_name}.json"
    out_md = results_dir / f"{report_prefix}_{game_name}.md"

    # Deterministic JSON serialization
    with open(out_json, "w") as f:
        json.dump(league_json_data, f, indent=2, sort_keys=True)
    out_md.write_text("\n".join(md_lines))

    print(
        f"\nPairs: {played_pairs} played, {reused_pairs} reused (total {total_pairs})"
    )
    print("Saved bot scores:")
    print(f"  JSON: {out_json}")
    print(f"  Markdown: {out_md}")

    return league_json_data


def main(report_prefix="league"):
    parser = argparse.ArgumentParser(description="Score bots against each other.")
    parser.add_argument(
        "--game", required=True, help="Game ID (e.g. backgammon, harmonies)"
    )
    parser.add_argument(
        "--games-per-pair", type=int, default=0, help="Games per pair (0 = use default)"
    )
    parser.add_argument(
        "--agents",
        nargs="*",
        default=None,
        help="Optional filter for specific agent names",
    )
    parser.add_argument(
        "--runs-dir", type=str, default=None, help="Custom runs directory to scan"
    )
    parser.add_argument(
        "--output-dir",
        "--out-dir",
        type=str,
        default=None,
        help="Custom output directory for score reports",
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=4,
        help="Parallel workers (max 4 per host guidelines)",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=42,
        help="Random seed for deterministic matching and bootstrap",
    )
    parser.add_argument(
        "--tag-fresh-bots-per-game",
        action="store_true",
        default=False,
        help="legacy flag; fresh bots per game are now the default for every engine",
    )
    parser.add_argument(
        "--reuse-bots",
        action="store_true",
        default=False,
        help="Reuse one Bot per seat per worker across games (legacy behaviour)",
    )
    parser.add_argument(
        "--shared-match-seed",
        action="store_true",
        default=False,
        help="Use the supplied match seed as the base seed for every pairing",
    )
    parser.add_argument(
        "--token-cap-usd",
        type=_parse_league_token_cap,
        help="Filter submissions by token cap in USD (e.g. 0.5), token allowance "
        "(equiv:6000000), 'resources' for wall/CPU/memory/GPU eligibility, "
        "or 'none' / 'off' for unfiltered",
    )
    parser.add_argument(
        "--extra-bots",
        action="append",
        default=None,
        metavar="DIR",
        help="Extra directory containing peer/reference bots (repeatable). "
        "Supports <dir>/<agent>/<attempt>/bot.py and <dir>/<agent>/<game>/<condition>/<attempt>/bot.py",
    )
    parser.add_argument(
        "--submission",
        action="append",
        default=None,
        metavar="DIR",
        help="Built community WASM submission to enter (repeatable; see arena/README.md)",
    )
    parser.add_argument(
        "--reuse-scores",
        "--reuse-league",
        dest="reuse_league",
        action="append",
        default=None,
        metavar="PATH",
        help="Prior scores file from which to reuse complete pairings matched by build_sha256 (repeatable)",
    )
    parser.add_argument(
        "--anchors",
        nargs="*",
        help="Registered reference baselines to include as fixed opponents",
    )
    parser.add_argument(
        "--checkpoint-dir",
        type=Path,
        help="Reuse completed matchups from this local directory",
    )
    parser.add_argument(
        "--unique-ids",
        action="store_true",
        help="Append the first 8 hex of each build's files_sha256 to its entrant id "
        "(allows two physical builds that share a logical <agent>/<condition>/a<k> id)",
    )
    parser.add_argument(
        "--focus-agent", help="Score this agent against every other agent only"
    )
    parser.add_argument(
        "--move-time",
        type=float,
        default=None,
        help="Override move_time_s limit in seconds (default: config.toml)",
    )
    args = parser.parse_args()

    try:
        run_league(
            game_name=args.game,
            report_prefix=report_prefix,
            focus_agent=args.focus_agent,
            games_per_pair=args.games_per_pair,
            agent_filter=args.agents,
            runs_dir=args.runs_dir,
            output_dir=args.output_dir,
            workers=args.workers,
            seed=args.seed,
            tag_fresh_bots_per_game=args.tag_fresh_bots_per_game,
            shared_match_seed=args.shared_match_seed,
            reuse_bots=args.reuse_bots,
            token_cap_usd=args.token_cap_usd,
            anchors=args.anchors,
            checkpoint_dir=args.checkpoint_dir,
            unique_ids=args.unique_ids,
            extra_bot_dirs=args.extra_bots,
            reuse_leagues=args.reuse_league,
            submission_dirs=args.submission,
            move_time_s=args.move_time,
        )
    except ProvenanceConflict as exc:
        raise SystemExit(f"Scoring did not start: {exc}")


if __name__ == "__main__":
    main()
