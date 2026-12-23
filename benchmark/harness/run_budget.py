"""Read the limits a build was offered, including workspaces from before run.json recorded them."""

import json
import math
import re
from datetime import datetime
from pathlib import Path
from typing import Any


def parse_token_cap(val: Any) -> float | str | None:
    """Parse an omitted filter, explicit uncapped, resource-only, a positive USD limit, or a token
    allowance 'equiv:<N>'. The historical argument name is kept for CLI compatibility; 'resources' selects the
    explicit wall/CPU/memory/GPU eligibility path rather than the old None bypass."""
    if val is None:
        return None
    value = str(val).strip().lower()
    if value in ("resource", "resources", "resource-only"):
        return "resources"
    if value in ("none", "uncapped"):
        return "uncapped"
    if value.startswith("equiv:"):
        allowance = float(value.split(":", 1)[1])
        if not math.isfinite(allowance) or allowance <= 0:
            raise ValueError(
                "Token allowance must be equiv:<positive input-token equivalents>"
            )
        return f"equiv:{_num(allowance)}"
    cap = float(value)
    if not math.isfinite(cap) or cap <= 0:
        raise ValueError(
            "Token cap must be a positive finite USD amount, 'equiv:<N>', 'resources' or 'none'"
        )
    return cap


def _num(x: float) -> str:
    return str(int(x)) if float(x).is_integer() else repr(float(x))


def token_cap_allowance(parsed: Any) -> float | None:
    """The input-token-equivalent allowance of an 'equiv:<N>' filter, else None."""
    if isinstance(parsed, str) and parsed.startswith("equiv:"):
        return float(parsed.split(":", 1)[1])
    return None


def describe_token_cap(parsed: Any) -> tuple[str, str]:
    """(report label, file-name suffix) for a parsed token-cap or resource filter."""
    if parsed == "resources":
        return "wall/CPU/memory/GPU resources", "_resources"
    allowance = token_cap_allowance(parsed)
    if allowance is not None:
        return (
            f"{_num(allowance)} input-token equivalents per build",
            f"_{_num(allowance)}equiv",
        )
    if isinstance(parsed, (int, float)):
        return f"${parsed:g}", f"_{parsed:g}usd"
    return "uncapped", "_uncapped"


def read_run_budget(workspace: Path, run: dict, condition: str) -> dict | None:
    has_token_cap = False
    raw_token_cap = None
    if "budget" in run:
        budget = run["budget"]
        if not isinstance(budget, dict):
            return None
        wall = budget.get("wall_seconds")
        cpu = budget.get("cpu_core_seconds")
        source = "run.json"
        if "token_cap_usd" in budget:
            has_token_cap = True
            raw_token_cap = budget.get("token_cap_usd")
    else:
        try:
            wall = (workspace / ".budget").read_text().strip()
            if condition == "heuristics":
                cpu = 0
            else:
                task = (workspace / "TASK.md").read_text()
                match = re.search(r"up to\s+([\d.]+) CPU-core-minutes", task)
                if match is None:
                    return None
                cpu = float(match[1]) * 60
        except (OSError, ValueError):
            return None
        source = "workspace"
    try:
        wall = float(wall)
        cpu = None if cpu is None else float(cpu)
    except (TypeError, ValueError):
        return None
    if not (math.isfinite(wall) and wall > 0):
        return None
    if cpu is not None and not (math.isfinite(cpu) and cpu >= 0):
        return None
    res = {"wall_seconds": wall, "cpu_core_seconds": cpu, "source": source}
    if source == "run.json":
        for key in (
            "wall_grace_seconds",
            "gpu_core_seconds",
            "max_cores",
            "mem_cap_gb",
            "resource_accounting",
        ):
            if key in run["budget"]:
                res[key] = run["budget"][key]
    if has_token_cap:
        try:
            cap = parse_token_cap(raw_token_cap)
        except ValueError:
            return res
        res["token_cap_usd"] = None if cap == "uncapped" else cap
        if source == "run.json":
            # the allowance the USD stop was derived from; check_token_compliance matches on it.
            for key in ("token_cap_input_equiv", "token_cap_basis", "price_key"):
                if key in run["budget"]:
                    res[key] = run["budget"][key]
    return res


def check_token_compliance(
    budget: dict | None,
    budget_used: dict | None,
    contract: str | None,
    target_token_cap: float | str | None,
    usage_at_end: bool = False,
) -> tuple[bool, str | None]:
    """Check whether a run meets the requested token cap condition.

    Returns (eligible, exclusion_reason).
    When target_token_cap is None (historical mode), returns (True, None).

    `usage_at_end` marks a client that reports tokens only as cumulative totals
    when the run ends (muse, 17 Dec 2026), so no live USD stop is possible. Such
    a run is accepted on its observed final cost instead, which must be under the
    cap, with at least one response recorded; the spend bound during the run is
    the client's model-step limit, not the cap.
    """
    if target_token_cap is None:
        return True, None

    if not isinstance(budget, dict):
        return False, "unknown budget"
    if "token_cap_usd" not in budget:
        return False, "unknown token cap"
    if contract != "v6.1":
        return False, "unverified budget accounting"
    capped = target_token_cap != "uncapped"
    allowance = token_cap_allowance(target_token_cap)
    if allowance is not None:
        # The allowance is the condition; the USD stop is the run's own price conversion of it.
        if (
            budget.get("token_cap_basis") != "input_equiv"
            or budget.get("token_cap_input_equiv") != allowance
        ):
            return False, "different token budget"
        run_cap = budget.get("token_cap_usd")
        if (
            not isinstance(run_cap, (int, float))
            or not math.isfinite(run_cap)
            or run_cap <= 0
        ):
            return False, "unknown token cap"
        target_token_cap = float(run_cap)
    elif budget["token_cap_usd"] != (target_token_cap if capped else None):
        return False, "different token budget"
    if not isinstance(budget_used, dict):
        return False, "missing budget measurements"

    cpu, cpu_cap = budget_used.get("cpu_s"), budget.get("cpu_core_seconds")
    if not isinstance(cpu, (int, float)) or not math.isfinite(cpu) or cpu < 0:
        return False, "missing final CPU usage"
    if (
        not isinstance(cpu_cap, (int, float))
        or not math.isfinite(cpu_cap)
        or cpu_cap <= 0
    ):
        return False, "unknown CPU cap"
    if budget_used.get("over_cpu_cap") is True or cpu > cpu_cap:
        return False, "over CPU cap"

    cost = budget_used.get("cost_usd_list")
    if not isinstance(cost, (int, float)) or not math.isfinite(cost) or cost < 0:
        return False, "missing final token cost"
    if not capped:
        return True, None
    if budget_used.get("token_cap_enforced_live") is not True and not usage_at_end:
        return False, "token cap not enforced live"
    tokens = budget_used.get("tokens")
    source = tokens.get("source") if isinstance(tokens, dict) else None
    if (
        not isinstance(source, str)
        or not source
        or tokens.get("is_live") is False
        or source.startswith("codex turn.completed")
    ):
        return False, "missing live token telemetry"
    if usage_at_end and not tokens.get("events_count"):
        return False, "no response recorded at run end"
    if budget_used.get("over_token_cap") is True or cost > target_token_cap:
        return (
            False,
            f"over token cap (cost ${cost:.4f}, limit ${target_token_cap:.2f})",
        )
    return True, None


def _finite_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and math.isfinite(value)


def check_resource_compliance(
    budget: dict | None,
    budget_used: dict | None,
    contract: str | None,
) -> tuple[bool, str | None]:
    """Validate an explicit resource-only run; token price and token telemetry are not eligibility inputs."""
    if not isinstance(budget, dict):
        return False, "unknown budget"
    if budget.get("resource_accounting") != "v7.3":
        return False, "not a resource-accounted run"
    if contract != "v6.1":
        return False, "unverified game contract"
    if (
        budget.get("token_cap_usd") is not None
        or budget.get("token_cap_input_equiv") is not None
    ):
        return False, "resource-only run has a token budget"
    if not isinstance(budget_used, dict):
        return False, "missing budget measurements"

    wall_cap = budget.get("wall_seconds")
    grace = budget.get("wall_grace_seconds", 0)
    if not _finite_number(wall_cap) or wall_cap <= 0:
        return False, "unknown wall cap"
    if not _finite_number(grace) or grace < 0:
        return False, "unknown wall grace"
    expected_wall_cap = wall_cap + grace
    recorded_wall_cap = budget_used.get("wall_cap_s")
    if (
        not _finite_number(recorded_wall_cap)
        or abs(recorded_wall_cap - expected_wall_cap) > 0.01
    ):
        return False, "inconsistent wall cap"
    wall = budget_used.get("wall_s")
    if not _finite_number(wall) or wall < 0:
        return False, "missing final wall usage"
    if budget_used.get("wall_enforced_live") is not True:
        return False, "wall cap not enforced live"
    if budget_used.get("over_wall_cap") is True or wall > expected_wall_cap + 0.25:
        return False, "over wall cap"

    cpu, cpu_cap = budget_used.get("cpu_s"), budget.get("cpu_core_seconds")
    if not _finite_number(cpu) or cpu < 0:
        return False, "missing final CPU usage"
    if cpu_cap is not None:
        if not _finite_number(cpu_cap) or cpu_cap <= 0:
            return False, "unknown CPU cap"
        if budget_used.get("over_cpu_cap") is True or cpu > cpu_cap:
            return False, "over CPU cap"

    gpu = budget_used.get("gpu_s")
    gpu_info = budget_used.get("gpu")
    if not _finite_number(gpu) or gpu < 0:
        return False, "missing final GPU usage"
    if not isinstance(gpu_info, dict) or not gpu_info.get("method"):
        return False, "missing GPU telemetry"
    gpu_cap = budget.get("gpu_core_seconds")
    if gpu_cap is not None:
        if not _finite_number(gpu_cap) or gpu_cap <= 0:
            return False, "unknown GPU cap"
        recorded_gpu_cap = budget_used.get("gpu_cap_s")
        if (
            not _finite_number(recorded_gpu_cap)
            or abs(recorded_gpu_cap - gpu_cap) > 0.01
        ):
            return False, "inconsistent GPU cap"
        if budget_used.get("over_gpu_cap") is True or gpu > gpu_cap:
            return False, "over GPU cap"

    max_cores = budget.get("max_cores")
    mem_cap = budget.get("mem_cap_gb")
    if (max_cores is not None or mem_cap is not None) and budget_used.get(
        "resource_caps_enforced_live"
    ) is not True:
        return False, "core/memory caps not enforced live"
    if max_cores is not None:
        if not _finite_number(max_cores) or max_cores <= 0:
            return False, "unknown core cap"
        if budget_used.get("max_cores") != max_cores:
            return False, "inconsistent core cap"
        peak_cores = budget_used.get("peak_cores_2s")
        if not _finite_number(peak_cores) or peak_cores < 0:
            return False, "missing core usage"
    if mem_cap is not None:
        if not _finite_number(mem_cap) or mem_cap <= 0:
            return False, "unknown memory cap"
        if budget_used.get("mem_cap_gb") != mem_cap:
            return False, "inconsistent memory cap"
        peak_mem = budget_used.get("peak_mem_gb")
        kills = budget_used.get("mem_kills")
        if not _finite_number(peak_mem) or peak_mem < 0:
            return False, "missing memory usage"
        if not _finite_number(kills) or kills < 0:
            return False, "missing memory-kill record"
        if budget_used.get("over_mem_cap") is True or kills or peak_mem > mem_cap:
            return False, "over memory cap"
    return True, None


def check_local_model_guard(guard: dict | None) -> tuple[bool, str | None]:
    """Evidence that a pi run used only its runner-owned, measured local LiteRT sidecar."""
    if not isinstance(guard, dict):
        return False, "missing local model guard"
    if guard.get("owned_by_runner") is not True:
        return False, "local sidecar was not owned and measured by the runner"
    if not isinstance(guard.get("server_pid"), int) or guard["server_pid"] <= 0:
        return False, "missing local sidecar pid"
    base_url = guard.get("base_url")
    if not isinstance(base_url, str) or not base_url.startswith("http://127.0.0.1:"):
        return False, "local sidecar is not a runner-owned localhost endpoint"
    model = guard.get("model")
    if not isinstance(model, str) or not model:
        return False, "missing local model id"
    if guard.get("models_seen") != [f"litert/{model}"]:
        return False, "local run used a different model or no model response"
    for key in ("models_available", "models_available_end"):
        listed = guard.get(key)
        if not isinstance(listed, list) or model not in listed:
            return False, f"local model missing from {key}"
    if guard.get("provider_charged_usd") != 0:
        return False, "local route reported a provider charge"
    cpu = guard.get("cpu_s_exact")
    if not _finite_number(cpu) or cpu < 0:
        return False, "missing exact local sidecar CPU"
    gpu = guard.get("gpu_s_sampled")
    if not _finite_number(gpu) or gpu < 0:
        return False, "missing sampled local sidecar GPU"
    startup = guard.get("startup")
    if not isinstance(startup, dict):
        return False, "missing local sidecar startup resource samples"
    for key in ("wall_s", "cpu_s_ledger", "gpu_s_sampled"):
        value = startup.get(key)
        if not _finite_number(value) or value < 0:
            return False, f"missing local sidecar startup {key}"
    peaks = startup.get("peak_mem_gb_by_role")
    if peaks is not None:
        model_peak = peaks.get("model_server") if isinstance(peaks, dict) else None
        if not _finite_number(model_peak) or model_peak < 0:
            return False, "missing local sidecar startup memory peak"
    return True, None


def check_openrouter_guard(guard: dict | None) -> tuple[bool, str | None]:
    """The existing no-spend OpenRouter account baseline, shared by capped and resource-only leagues."""
    if not isinstance(guard, dict):
        return False, "missing OpenRouter guard"
    baseline = guard.get("account_usage_baseline")
    if (
        guard.get("provider_charged_usd") != 0
        or baseline is None
        or guard.get("account_usage_before") != baseline
        or guard.get("account_usage_after") != baseline
        or guard.get("stopped_all_pi_runs")
    ):
        return False, "OpenRouter account guard failed"
    return True, None


def archived_run(workspace: Path, league_timestamp: float) -> dict:
    """A reused attempt directory can refer to a run that finished after an old league."""
    try:
        run = json.loads((workspace / "run.json").read_text())
        end = run["end"]
        if isinstance(end, (int, float)):
            end_ts = float(end)
        else:
            end_ts = datetime.fromisoformat(end).timestamp()
        if not math.isfinite(end_ts) or end_ts > league_timestamp:
            return {}
        return run
    except (OSError, ValueError, TypeError, KeyError):
        return {}
