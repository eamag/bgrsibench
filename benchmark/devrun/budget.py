"""Token and cost accounting for developer runs: live token parsing and list-price cost estimates.

Process, CPU, memory and Metal GPU accounting plus live resource caps live in common/resources.py.
"""

from __future__ import annotations

import glob
import json
import re
import time
from pathlib import Path
from typing import Any

TOKEN_FIELDS = (
    "input_tokens_total",
    "input_tokens_uncached",
    "cached_input_tokens",
    "cache_creation_input_tokens",
    "output_tokens",
    "reasoning_tokens",
    "cost_usd",
)


def _json_lines(log_text: str):
    for line in log_text.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            yield json.loads(line)
        except ValueError:
            continue


def parse_tokens(tool: str, log_text: str) -> dict[str, Any] | None:
    """Token usage from an agent's dev.log. claude: the `"type":"result"` line(s); codex: the sum of
    `"type":"turn.completed"` lines. Other tools: None.

    Normalised fields: input_tokens_total (everything sent, cached or not), input_tokens_uncached,
    cached_input_tokens (cache reads), cache_creation_input_tokens (claude only), output_tokens (includes
    reasoning for both tools), reasoning_tokens, cost_usd (claude only)."""
    if tool == "claude":
        found = False
        acc = {
            "input": 0,
            "cache_creation": 0,
            "cache_read": 0,
            "output": 0,
            "thinking": 0,
            "cost": 0.0,
        }
        has_cost = False
        for msg in _json_lines(log_text):
            if msg.get("type") != "result" or not isinstance(msg.get("usage"), dict):
                continue
            found = True
            u = msg["usage"]
            acc["input"] += int(u.get("input_tokens") or 0)
            acc["cache_creation"] += int(u.get("cache_creation_input_tokens") or 0)
            acc["cache_read"] += int(u.get("cache_read_input_tokens") or 0)
            acc["output"] += int(u.get("output_tokens") or 0)
            acc["thinking"] += int(
                (u.get("output_tokens_details") or {}).get("thinking_tokens") or 0
            )
            if msg.get("total_cost_usd") is not None:
                has_cost = True
                acc["cost"] += float(msg["total_cost_usd"])
        if not found:
            return None
        return {
            "mode": "final_only",
            "is_live": False,
            "source": "claude result line",
            "events_count": 0,
            "input_tokens_total": acc["input"]
            + acc["cache_creation"]
            + acc["cache_read"],
            "input_tokens_uncached": acc["input"] + acc["cache_creation"],
            "cached_input_tokens": acc["cache_read"],
            "cache_creation_input_tokens": acc["cache_creation"],
            "output_tokens": acc["output"],
            "reasoning_tokens": acc["thinking"],
            "cost_usd": round(acc["cost"], 6) if has_cost else None,
        }
    if tool == "codex":
        turns = 0
        acc = {"input": 0, "cached": 0, "output": 0, "reasoning": 0}
        for msg in _json_lines(log_text):
            if msg.get("type") != "turn.completed" or not isinstance(
                msg.get("usage"), dict
            ):
                continue
            turns += 1
            u = msg["usage"]
            acc["input"] += int(u.get("input_tokens") or 0)
            acc["cached"] += int(u.get("cached_input_tokens") or 0)
            acc["output"] += int(u.get("output_tokens") or 0)
            acc["reasoning"] += int(u.get("reasoning_output_tokens") or 0)
        if not turns:
            return None
        return {
            "mode": "fallback",
            "is_live": False,
            "source": f"codex turn.completed x{turns}",
            "events_count": turns,
            "input_tokens_total": acc["input"],
            "input_tokens_uncached": acc["input"] - acc["cached"],
            "cached_input_tokens": acc["cached"],
            "cache_creation_input_tokens": None,
            "output_tokens": acc["output"],
            "reasoning_tokens": acc["reasoning"],
            "cost_usd": None,
        }
    if tool in GENERIC_USAGE_TOOLS:
        recs: dict[str, dict] = {}
        for msg in _json_lines(log_text):
            r = usage_record(tool, msg)
            if r is not None:
                recs[r[0]] = r[1]
        agg = _sum_records(recs.values())
        if not recs:
            return None
        return {
            "mode": "fallback",
            "is_live": False,
            "source": f"{tool} dev.log usage x{len(recs)}",
            "events_count": len(recs),
            "input_tokens_total": agg["uncached"] + agg["cache_write"] + agg["cached"],
            "input_tokens_uncached": agg["uncached"] + agg["cache_write"],
            "cached_input_tokens": agg["cached"],
            "cache_creation_input_tokens": agg["cache_write"],
            "output_tokens": agg["output"],
            "reasoning_tokens": agg["reasoning"],
            "cost_usd": None,
        }
    return None


# ---------------------------------------------------------------------------------------------------------------------
# opencode / agy / pi usage (20 Nov 2026). One normalised record per model request:
#   uncached (input not read from cache), cached (cache reads), cache_write, output (BILLED output, reasoning included),
#   reasoning (for the record).
# opencode `run --format json`: `step_finish` parts, tokens {input (uncached), output (excl. reasoning), reasoning,
#   cache {read, write}}; one per request of the main session only (subagent sessions are not streamed: the per-run
#   opencode database, session_v2 totals, covers them).
# agy `--output-format stream-json`: `step_update` with state DONE and `usage` {input_tokens (uncached), output_tokens,
#   thinking_tokens, cache_read_tokens}; thinking is not in total_tokens, so it is billed on top of output (upper bound).
# pi `--mode json`: `message_end` of an assistant message, usage {input (uncached), output (incl. reasoning),
#   reasoning, cacheRead, cacheWrite}; keyed by responseId.
# ---------------------------------------------------------------------------------------------------------------------
GENERIC_USAGE_TOOLS = ("opencode", "agy", "pi", "muse")


def usage_record(tool: str, m: dict) -> tuple[str, dict] | None:
    try:
        if tool == "opencode":
            if m.get("type") != "step_finish":
                return None
            part = m.get("part") or {}
            t = part.get("tokens")
            if not isinstance(t, dict):
                return None
            cache = t.get("cache") or {}
            reasoning = int(t.get("reasoning") or 0)
            return (
                str(part.get("id") or f"_{m.get('timestamp')}"),
                {
                    "uncached": int(t.get("input") or 0),
                    "cached": int(cache.get("read") or 0),
                    "cache_write": int(cache.get("write") or 0),
                    "output": int(t.get("output") or 0) + reasoning,
                    "reasoning": reasoning,
                },
            )
        if tool == "agy":
            su = m.get("step_update")
            if (
                m.get("event") != "step_update"
                or not isinstance(su, dict)
                or not isinstance(su.get("usage"), dict)
            ):
                return None
            if su.get("state") not in (None, "DONE"):
                return None
            u = su["usage"]
            thinking = int(u.get("thinking_tokens") or 0)
            return (
                f"{su.get('conversation_id')}:{su.get('step_index')}",
                {
                    "uncached": int(u.get("input_tokens") or 0),
                    "cached": int(u.get("cache_read_tokens") or 0),
                    "cache_write": 0,
                    "output": int(u.get("output_tokens") or 0) + thinking,
                    "reasoning": thinking,
                },
            )
        if tool == "muse":
            # `muse exec --json` emits run.usage as running totals for the run
            # (per model), not per request, so the latest event replaces the
            # earlier ones and the totals are charged once.
            if m.get("payload_type") != "run.usage":
                return None
            p = m.get("payload") or {}
            models = p.get("models")
            if not isinstance(models, list):
                return None
            uncached = cached = output = reasoning = calls = 0
            for entry in models:
                if not isinstance(entry, dict):
                    continue
                total_in = int(entry.get("input_tokens") or 0)
                cache = int(entry.get("cached_tokens") or 0)
                uncached += max(0, total_in - cache)
                cached += min(cache, total_in)
                output += int(entry.get("output_tokens") or 0)
                reasoning += int(entry.get("reasoning_tokens") or 0)
                calls += int(entry.get("calls") or 0)
            stream = (m.get("stream") or {}).get("id") or "muse"
            return (
                f"muse:{stream}",
                {
                    "uncached": uncached,
                    "cached": cached,
                    "cache_write": 0,
                    "output": output,
                    "reasoning": reasoning,
                    "calls": calls,
                },
            )
        if tool == "pi":
            msg = m.get("message")
            if (
                m.get("type") != "message_end"
                or not isinstance(msg, dict)
                or msg.get("role") != "assistant"
            ):
                return None
            u = msg.get("usage")
            if not isinstance(u, dict):
                return None
            return (
                str(msg.get("responseId") or f"_{msg.get('timestamp')}"),
                {
                    "uncached": int(u.get("input") or 0),
                    "cached": int(u.get("cacheRead") or 0),
                    "cache_write": int(u.get("cacheWrite") or 0),
                    "output": int(u.get("output") or 0),
                    "reasoning": int(u.get("reasoning") or 0),
                },
            )
    except (TypeError, ValueError):
        return None
    return None


def _sum_records(recs) -> dict[str, int]:
    agg = {"uncached": 0, "cached": 0, "cache_write": 0, "output": 0, "reasoning": 0}
    for r in recs:
        for k in agg:
            agg[k] += int(r.get(k) or 0)
    return agg


def opencode_db_totals(data_home: Path) -> dict | None:
    """Usage of every session (subagents included) in a run's private opencode database (XDG_DATA_HOME)."""
    import sqlite3

    db = Path(data_home) / "opencode" / "opencode.db"
    if not db.is_file():
        return None
    try:
        con = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=0.2)
        try:
            rows = con.execute(
                "SELECT id, parent_id, tokens_input, tokens_output, tokens_reasoning, tokens_cache_read, "
                "tokens_cache_write, model FROM session_v2"
            ).fetchall()
        finally:
            con.close()
    except Exception:
        return None
    agg = {"uncached": 0, "cached": 0, "cache_write": 0, "output": 0, "reasoning": 0}
    models = set()
    for _id, _parent, ti, to, tr, cr, cw, model in rows:
        agg["uncached"] += int(ti or 0)
        agg["cached"] += int(cr or 0)
        agg["cache_write"] += int(cw or 0)
        agg["output"] += int(to or 0) + int(tr or 0)
        agg["reasoning"] += int(tr or 0)
        if model:
            models.add(str(model))
    return {
        "sessions": len(rows),
        "subagent_sessions": sum(1 for r in rows if r[1]),
        "models": sorted(models),
        **agg,
    }


def metered_cpu_seconds(meter_jsonl_text: str) -> float:
    total = 0.0
    for msg in _json_lines(meter_jsonl_text):
        total += float(msg.get("cpu_seconds", 0.0) or 0.0)
    return total


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", s.lower())


def find_price(model: str, prices: dict[str, dict]) -> tuple[str | None, dict | None]:
    """Price entry for a model string (config [prices.*], matched on normalised substrings)."""
    m = _norm(model or "")
    for key, p in prices.items():
        if any(_norm(x) in m for x in p.get("match", [key])):
            return key, p
    return None, None


def cost_usd(
    p: dict | None,
    uncached_input: float,
    cached_input: float,
    output: float,
    cache_write: float = 0.0,
    cache_write_long: float = 0.0,
    request_input_total: float | None = None,
) -> float | None:
    """List-price cost of one request (or of an aggregate, if request_input_total is None: no long-context rule).
    output includes reasoning tokens."""
    if not p:
        return None
    mi = mo = 1.0
    thr = p.get("long_context_threshold")
    if thr and request_input_total is not None and request_input_total > thr:
        mi, mo = (
            float(p.get("long_context_input_mult", 1.0)),
            float(p.get("long_context_output_mult", 1.0)),
        )
    cw = p.get("cache_write", p["input"])
    cwl = p.get("cache_write_long", cw)
    return (
        uncached_input * p["input"] * mi
        + cached_input * p.get("cached_input", p["input"]) * mi
        + cache_write * cw * mi
        + cache_write_long * cwl * mi
        + output * p["output"] * mo
    ) / 1e6


class LiveTokens:
    """Live token usage and list-price cost of an agent run.

    claude: tails dev.log (stream-json). Each `assistant` line carries the API `usage` of its message; a message
    split over several lines repeats it, so each message id is counted once (largest figures). The final `result`
    line's per-model totals replace the running sum when it arrives.
    codex: tails the rollout files `$CODEX_HOME/sessions/**/rollout-*.jsonl` (`token_count` events: cumulative
    totals plus the last request's usage, so the long-context rule is applied per request); dev.log's
    `turn.completed` lines (end of turn only) are the fallback.
    opencode / agy / pi: tails dev.log (one usage record per request, see usage_record); opencode also reads the
    run's private database (aux_dir = its XDG_DATA_HOME), which includes subagent sessions; the larger cost wins."""

    def __init__(
        self,
        tool: str,
        model: str,
        prices: dict,
        log_path: Path,
        codex_home: Path | None = None,
        aux_dir: Path | None = None,
    ):
        self.tool, self.model, self.prices = tool, model, prices
        self.price_key, self.price = find_price(model, prices)
        self.log_path, self.codex_home = (
            Path(log_path),
            (Path(codex_home) if codex_home else None),
        )
        self.offsets: dict[str, int] = {}
        self.partial: dict[str, bytes] = {}
        self.claude_msgs: dict[str, dict] = {}
        self.claude_result: dict | None = None
        self.claude_reported_cost: float | None = None
        # claude with --include-partial-messages: the message being streamed per (sub)agent (parent_tool_use_id).
        self.claude_current: dict[str, str] = {}
        # Largest list-price cost of a single model response seen so far (run_dev stops at cap minus this).
        self.max_request_cost = 0.0
        self.codex_files: dict[str, dict] = {}
        self.codex_turns: list[dict] = []
        self.aux_dir = Path(aux_dir) if aux_dir else None
        self.gen_records: dict[str, dict] = {}
        self.agy_result: dict | None = None
        self.oc_db: dict | None = None
        # pi (OpenRouter, free models only): every model named by an assistant message, and the provider-reported
        # charge per response (usage.cost.total), which must stay 0.
        self.pi_models: set[str] = set()
        self.pi_charges: dict[str, float] = {}
        self.source = None
        # Live monitor state & evidence
        self.monitor_started_at = time.time()
        self.monitor_stopped_at: float | None = None
        self.poll_count = 0
        self.last_poll_time: float | None = None
        self.latest_rate_limits: dict[str, Any] | None = None
        self.latest_plan_type: str | None = None
        self.model_context_window: int | None = None

    def stop(self) -> None:
        if self.monitor_stopped_at is None:
            self.monitor_stopped_at = time.time()

    def _new_lines(self, path: Path):
        key = str(path)
        try:
            with open(path, "rb") as f:
                f.seek(self.offsets.get(key, 0))
                data = f.read()
                self.offsets[key] = f.tell()
        except OSError:
            return []
        data = self.partial.pop(key, b"") + data
        lines = data.split(b"\n")
        if lines and lines[-1]:
            self.partial[key] = lines[-1]
        out = []
        for ln in lines[:-1]:
            ln = ln.strip()
            if ln.startswith(b"{"):
                try:
                    out.append(json.loads(ln))
                except ValueError:
                    pass
        return out

    def poll(self) -> None:
        self.poll_count += 1
        self.last_poll_time = time.time()
        if self.tool == "claude":
            # 20 Nov 2026 fix: an `assistant` line carries the usage of message_start, so its output_tokens stays tiny
            # (Sonnet ewn a1: per-message sum $0.439, result line $0.714). Each message's output is now, in order of
            # preference: the `message_delta` running total (stream_event, --include-partial-messages); else an
            # estimate from the streamed / logged content length (chars / 3.5, thinking included); never less than
            # message_start's figure.
            for m in self._new_lines(self.log_path):
                t = m.get("type")
                if t == "stream_event" and isinstance(m.get("event"), dict):
                    ev, parent = m["event"], str(m.get("parent_tool_use_id"))
                    et = ev.get("type")
                    if et == "message_start" and isinstance(ev.get("message"), dict):
                        msg = ev["message"]
                        mid = msg.get("id") or f"_{len(self.claude_msgs)}"
                        self.claude_current[parent] = mid
                        self._claude_usage(
                            mid, msg.get("model"), msg.get("usage") or {}
                        )
                    elif et == "message_delta" and parent in self.claude_current:
                        rec = self._claude_usage(
                            self.claude_current[parent], None, ev.get("usage") or {}
                        )
                        rec["out_final"] = max(
                            rec.get("out_final") or 0,
                            int((ev.get("usage") or {}).get("output_tokens") or 0),
                        )
                    elif et == "content_block_delta" and parent in self.claude_current:
                        d = ev.get("delta") or {}
                        rec = self.claude_msgs.get(self.claude_current[parent])
                        if rec is not None:
                            rec["s_vis"] += len(d.get("text") or "") + len(
                                d.get("partial_json") or ""
                            )
                            rec["s_think"] += len(d.get("thinking") or "")
                            rec["s_sig"] += len(d.get("signature") or "")
                elif t == "assistant" and isinstance(m.get("message"), dict):
                    msg = m["message"]
                    mid = msg.get("id") or f"_{len(self.claude_msgs)}"
                    rec = self._claude_usage(
                        mid, msg.get("model"), msg.get("usage") or {}
                    )
                    for block in msg.get("content") or []:
                        if not isinstance(block, dict):
                            continue
                        body = json.dumps(block, sort_keys=True)
                        h = hash(body)
                        if h in rec["blocks"]:
                            continue
                        rec["blocks"].add(h)
                        bt = block.get("type")
                        if bt == "text":
                            rec["c_vis"] += len(block.get("text") or "")
                        elif bt == "thinking":
                            rec["c_think"] += len(block.get("thinking") or "")
                            rec["c_sig"] += len(block.get("signature") or "")
                        elif bt == "tool_use":
                            rec["c_vis"] += len(
                                json.dumps(block.get("input") or {})
                            ) + len(block.get("name") or "")
                elif t == "result" and isinstance(m.get("usage"), dict):
                    self.claude_result = m
                    if m.get("total_cost_usd") is not None:
                        self.claude_reported_cost = float(m["total_cost_usd"])
        elif self.tool == "codex":
            if self.codex_home is not None and self.codex_home.is_dir():
                for f in glob.glob(
                    str(self.codex_home / "sessions" / "**" / "rollout-*.jsonl"),
                    recursive=True,
                ):
                    st = self.codex_files.setdefault(
                        f, {"total": None, "cost": 0.0, "reqs": 0, "long": 0}
                    )
                    for m in self._new_lines(Path(f)):
                        p = m.get("payload") or {}
                        if p.get("type") != "token_count" or not p.get("info"):
                            continue
                        info = p.get("info") or {}
                        if info.get("model_context_window"):
                            self.model_context_window = int(
                                info["model_context_window"]
                            )
                        rl = p.get("rate_limits") or {}
                        if rl:
                            self.latest_rate_limits = rl
                            if rl.get("plan_type"):
                                self.latest_plan_type = str(rl["plan_type"])
                        tot, last = (
                            info.get("total_token_usage"),
                            info.get("last_token_usage"),
                        )
                        if not tot or tot == st["total"]:
                            continue
                        st["total"] = tot
                        if last:
                            st["reqs"] += 1
                            inp, cached = (
                                int(last.get("input_tokens") or 0),
                                int(last.get("cached_input_tokens") or 0),
                            )
                            thr = (self.price or {}).get("long_context_threshold")
                            st["long"] += int(bool(thr and inp > thr))
                            c = cost_usd(
                                self.price,
                                inp - cached,
                                cached,
                                int(last.get("output_tokens") or 0),
                                int(last.get("cache_write_input_tokens") or 0),
                                0,
                                request_input_total=inp,
                            )
                            st["cost"] += c or 0.0
                            self.max_request_cost = max(self.max_request_cost, c or 0.0)
            for m in self._new_lines(self.log_path):
                if m.get("type") == "turn.completed" and isinstance(
                    m.get("usage"), dict
                ):
                    self.codex_turns.append(m["usage"])
        elif self.tool in GENERIC_USAGE_TOOLS:
            for m in self._new_lines(self.log_path):
                if self.tool == "pi" and m.get("type") in (
                    "message_start",
                    "message_update",
                    "message_end",
                ):
                    msg = m.get("message") or {}
                    if isinstance(msg, dict) and msg.get("role") == "assistant":
                        if msg.get("model") or msg.get("provider"):
                            self.pi_models.add(
                                f"{msg.get('provider')}/{msg.get('model')}"
                            )
                        try:
                            charge = float(
                                ((msg.get("usage") or {}).get("cost") or {}).get(
                                    "total"
                                )
                                or 0.0
                            )
                        except (TypeError, ValueError):
                            charge = float("inf")  # unreadable charge: treat as paid
                        if charge:
                            key = str(
                                msg.get("responseId") or f"_{msg.get('timestamp')}"
                            )
                            self.pi_charges[key] = max(
                                self.pi_charges.get(key, 0.0), charge
                            )
                r = usage_record(self.tool, m)
                if r is not None:
                    self.gen_records[r[0]] = r[1]
                elif (
                    self.tool == "agy"
                    and m.get("event") == "result"
                    and isinstance((m.get("result") or {}).get("usage"), dict)
                ):
                    self.agy_result = m["result"]["usage"]
            if self.tool == "opencode" and self.aux_dir is not None:
                db = opencode_db_totals(self.aux_dir)
                if db is not None:
                    self.oc_db = db

    def summary(self) -> dict[str, Any] | None:
        if self.tool == "claude":
            return self._claude_summary()
        if self.tool == "codex":
            return self._codex_summary()
        if self.tool in GENERIC_USAGE_TOOLS:
            return self._generic_summary()
        return None

    def _generic_summary(self):
        cands = []  # (cost, agg, source)
        if self.gen_records:
            agg = _sum_records(self.gen_records.values())
            # Per request, so a long-context rule (none of the current free-model prices has one) would apply.
            thr = (self.price or {}).get("long_context_threshold")
            c = 0.0
            for r in self.gen_records.values():
                c1 = (
                    cost_usd(
                        self.price,
                        r["uncached"],
                        r["cached"],
                        r["output"],
                        r["cache_write"],
                        request_input_total=(
                            r["uncached"] + r["cached"] + r["cache_write"]
                        )
                        if thr
                        else None,
                    )
                    or 0.0
                )
                c += c1
                self.max_request_cost = max(self.max_request_cost, c1)
            label = (
                f"{self.tool} dev.log usage x{len(self.gen_records)} requests (live)"
            )
            if self.tool == "muse":
                calls = sum(int(r.get("calls") or 0) for r in self.gen_records.values())
                label = f"muse run.usage x{calls} calls (cumulative)"
            cands.append((c, agg, label))
        if self.agy_result:
            u = self.agy_result
            th = int(u.get("thinking_tokens") or 0)
            agg = {
                "uncached": int(u.get("input_tokens") or 0),
                "cached": int(u.get("cache_read_tokens") or 0),
                "cache_write": 0,
                "output": int(u.get("output_tokens") or 0) + th,
                "reasoning": th,
            }
            cands.append(
                (
                    cost_usd(self.price, agg["uncached"], agg["cached"], agg["output"])
                    or 0.0,
                    agg,
                    "agy result line",
                )
            )
        if self.oc_db and self.oc_db.get("sessions"):
            agg = {
                k: self.oc_db[k]
                for k in ("uncached", "cached", "cache_write", "output", "reasoning")
            }
            cands.append(
                (
                    cost_usd(
                        self.price,
                        agg["uncached"],
                        agg["cached"],
                        agg["output"],
                        agg["cache_write"],
                    )
                    or 0.0,
                    agg,
                    f"opencode run database ({self.oc_db['sessions']} sessions, "
                    f"{self.oc_db['subagent_sessions']} subagent)",
                )
            )
        if not cands:
            return None
        cost, agg, src = max(
            cands,
            key=lambda x: (x[0], x[1]["uncached"] + x[1]["cached"] + x[1]["output"]),
        )
        price_evidence = {
            "price_key": self.price_key,
            "model": self.model,
            "rates": {
                k: v
                for k, v in self.price.items()
                if k not in ("match", "note", "source", "checked", "status")
            }
            if self.price
            else None,
            "rule": (self.price or {}).get("rule"),
        }
        return {
            "mode": "live",
            "is_live": True,
            "source": src,
            "sources_compared": [
                {"source": s_, "cost_usd_list": round(c_, 6)} for c_, _, s_ in cands
            ],
            "events_count": len(self.gen_records),
            "input_tokens_total": agg["uncached"] + agg["cache_write"] + agg["cached"],
            "input_tokens_uncached": agg["uncached"] + agg["cache_write"],
            "cached_input_tokens": agg["cached"],
            "cache_creation_input_tokens": agg["cache_write"],
            "output_tokens": agg["output"],
            "reasoning_tokens": agg["reasoning"],
            "output_includes_reasoning": True,
            "cost_usd": None,
            "cost_usd_list": round(cost, 6) if self.price else None,
            "price_key": self.price_key,
            "price_evidence": price_evidence,
            "opencode_db": self.oc_db,
            "pi_models_seen": sorted(self.pi_models) if self.tool == "pi" else None,
            "provider_charged_usd": round(sum(self.pi_charges.values()), 6)
            if self.tool == "pi"
            else None,
            "monitor_state": {
                "started_at": self.monitor_started_at,
                "stopped_at": self.monitor_stopped_at,
                "poll_count": self.poll_count,
                "last_poll_time": self.last_poll_time,
                "active": self.monitor_stopped_at is None,
            },
        }

    def _claude_usage(self, mid: str, model: str | None, u: dict) -> dict:
        rec = self.claude_msgs.get(mid)
        if rec is None:
            rec = self.claude_msgs[mid] = {
                "model": model or self.model,
                "input": 0,
                "cache_read": 0,
                "cw_total": 0,
                "cw_1h": 0,
                "output": 0,
                "out_final": None,
                "s_vis": 0,
                "s_think": 0,
                "s_sig": 0,
                "c_vis": 0,
                "c_think": 0,
                "c_sig": 0,
                "blocks": set(),
            }
        if model:
            rec["model"] = model
        cc = u.get("cache_creation") or {}
        for k, f in (
            ("input", "input_tokens"),
            ("cache_read", "cache_read_input_tokens"),
            ("cw_total", "cache_creation_input_tokens"),
            ("output", "output_tokens"),
        ):
            rec[k] = max(rec[k], int(u.get(f) or 0))
        rec["cw_1h"] = max(rec["cw_1h"], int(cc.get("ephemeral_1h_input_tokens") or 0))
        return rec

    @staticmethod
    def _claude_out(rec: dict) -> int:
        if rec.get("out_final"):
            return max(rec["output"], rec["out_final"])
        # Fitted on the Sonnet 5.5 capped logs (20 Nov): visible output (text, tool-call JSON) about 2.0 characters per
        # token; thinking is redacted to a signature, about 5 signature characters per thinking token (ewn a1: estimate
        # 28,392 vs 28,321 billed; clobber88 a1: 24,222 vs 23,114); plain thinking text at 3.5.
        est = (
            max(rec["s_vis"], rec["c_vis"]) / 2.0
            + max(rec["s_think"], rec["c_think"]) / 3.5
            + max(rec["s_sig"], rec["c_sig"]) / 5.0
        )
        return max(rec["output"], int(round(est)))

    def _claude_summary(self):
        per_model: dict[str, dict] = {}
        if self.claude_result is not None and isinstance(
            self.claude_result.get("modelUsage"), dict
        ):
            src = "claude result line (modelUsage)"
            for name, mu in self.claude_result["modelUsage"].items():
                cw = int(mu.get("cacheCreationInputTokens") or 0)
                cw1h = int(mu.get("cacheCreationEphemeral1hInputTokens") or 0)
                per_model[name] = {
                    "input": int(mu.get("inputTokens") or 0),
                    "cache_read": int(mu.get("cacheReadInputTokens") or 0),
                    "cw_total": cw,
                    "cw_1h": cw1h,
                    "output": int(mu.get("outputTokens") or 0),
                    "thinking": int(mu.get("thinkingTokens") or 0),
                }
            mode = "live" if self.claude_msgs else "final_only"
            is_live = bool(self.claude_msgs)
            events_count = len(self.claude_msgs)
        elif self.claude_msgs:
            src = f"claude assistant messages x{len(self.claude_msgs)} (live)"
            n_final = 0
            for rec in self.claude_msgs.values():
                d = per_model.setdefault(
                    rec["model"],
                    {
                        "input": 0,
                        "cache_read": 0,
                        "cw_total": 0,
                        "cw_1h": 0,
                        "output": 0,
                        "thinking": None,
                    },
                )
                for k in ("input", "cache_read", "cw_total", "cw_1h"):
                    d[k] += rec[k]
                d["output"] += self._claude_out(rec)
                n_final += bool(rec.get("out_final"))
                _, p = find_price(rec["model"], self.prices)
                c = (
                    cost_usd(
                        p or self.price,
                        rec["input"],
                        rec["cache_read"],
                        self._claude_out(rec),
                        rec["cw_total"] - rec["cw_1h"],
                        rec["cw_1h"],
                    )
                    or 0.0
                )
                self.max_request_cost = max(self.max_request_cost, c)
            src += f"; output from message_delta for {n_final}, content estimate for the rest"
            mode = "live"
            is_live = True
            events_count = len(self.claude_msgs)
        else:
            return None
        tot = {"input": 0, "cache_read": 0, "cw_total": 0, "output": 0, "thinking": 0}
        cost, unpriced = 0.0, []
        for name, d in per_model.items():
            _, p = find_price(name, self.prices)
            if p is None:
                _, p = self.price_key, self.price
                unpriced.append(name)
            c = cost_usd(
                p,
                d["input"],
                d["cache_read"],
                d["output"],
                d["cw_total"] - d["cw_1h"],
                d["cw_1h"],
            )
            cost += c or 0.0
            for k in tot:
                tot[k] += d.get(k) or 0
        price_evidence = {
            "price_key": self.price_key,
            "model": self.model,
            "models": sorted(per_model),
            "unpriced_models": unpriced,
            "rates": {
                k: v
                for k, v in self.price.items()
                if k not in ("match", "note", "source", "checked", "status")
            }
            if self.price
            else None,
        }
        cohort_evidence = {
            "cost_usd_reported": self.claude_reported_cost,
        }
        monitor_state = {
            "started_at": self.monitor_started_at,
            "stopped_at": self.monitor_stopped_at,
            "poll_count": self.poll_count,
            "last_poll_time": self.last_poll_time,
            "active": self.monitor_stopped_at is None,
        }
        return {
            "mode": mode,
            "is_live": is_live,
            "source": src,
            "events_count": events_count,
            "input_tokens_total": tot["input"] + tot["cw_total"] + tot["cache_read"],
            "input_tokens_uncached": tot["input"] + tot["cw_total"],
            "cached_input_tokens": tot["cache_read"],
            "cache_creation_input_tokens": tot["cw_total"],
            "output_tokens": tot["output"],
            "reasoning_tokens": tot["thinking"]
            if self.claude_result is not None
            else None,
            "cost_usd": self.claude_reported_cost,
            "cost_usd_list": round(cost, 6) if self.price else None,
            "price_key": self.price_key,
            "models": sorted(per_model),
            "unpriced_models": unpriced,
            "price_evidence": price_evidence,
            "cohort_evidence": cohort_evidence,
            "monitor_state": monitor_state,
        }

    def _codex_summary(self):
        files = [st for st in self.codex_files.values() if st["total"]]
        if files:
            agg = {"input": 0, "cached": 0, "output": 0, "reasoning": 0}
            for st in files:
                t = st["total"]
                agg["input"] += int(t.get("input_tokens") or 0)
                agg["cached"] += int(t.get("cached_input_tokens") or 0)
                agg["output"] += int(t.get("output_tokens") or 0)
                agg["reasoning"] += int(t.get("reasoning_output_tokens") or 0)
            cost = sum(st["cost"] for st in files)
            if cost == 0.0 and agg["input"] > 0 and self.price:
                cost = (
                    cost_usd(
                        self.price,
                        agg["input"] - agg["cached"],
                        agg["cached"],
                        agg["output"],
                    )
                    or 0.0
                )
            src = (
                f"codex rollout token_count ({len(files)} file(s), {sum(st['reqs'] for st in files)} requests, "
                f"{sum(st['long'] for st in files)} long-context)"
            )
            mode = "live"
            is_live = True
            events_count = sum(st["reqs"] for st in files)
        elif self.codex_turns:
            agg = {"input": 0, "cached": 0, "output": 0, "reasoning": 0}
            for u in self.codex_turns:
                agg["input"] += int(u.get("input_tokens") or 0)
                agg["cached"] += int(u.get("cached_input_tokens") or 0)
                agg["output"] += int(u.get("output_tokens") or 0)
                agg["reasoning"] += int(u.get("reasoning_output_tokens") or 0)
            cost = (
                cost_usd(
                    self.price,
                    agg["input"] - agg["cached"],
                    agg["cached"],
                    agg["output"],
                )
                or 0.0
            )
            src = f"codex turn.completed x{len(self.codex_turns)} (short-context rates: lower bound)"
            mode = "fallback"
            is_live = False
            events_count = len(self.codex_turns)
        else:
            return None
        price_evidence = {
            "price_key": self.price_key,
            "model": self.model,
            "rates": {
                k: v
                for k, v in self.price.items()
                if k not in ("match", "note", "source", "checked", "status")
            }
            if self.price
            else None,
            "long_context_threshold": (self.price or {}).get("long_context_threshold"),
            "long_context_input_mult": (self.price or {}).get(
                "long_context_input_mult"
            ),
            "long_context_output_mult": (self.price or {}).get(
                "long_context_output_mult"
            ),
        }
        cohort_evidence = {
            "plan_type": self.latest_plan_type,
            "rate_limits": self.latest_rate_limits,
            "model_context_window": self.model_context_window,
        }
        monitor_state = {
            "started_at": self.monitor_started_at,
            "stopped_at": self.monitor_stopped_at,
            "poll_count": self.poll_count,
            "last_poll_time": self.last_poll_time,
            "active": self.monitor_stopped_at is None,
        }
        return {
            "mode": mode,
            "is_live": is_live,
            "source": src,
            "events_count": events_count,
            "input_tokens_total": agg["input"],
            "input_tokens_uncached": agg["input"] - agg["cached"],
            "cached_input_tokens": agg["cached"],
            "cache_creation_input_tokens": None,
            "output_tokens": agg["output"],
            "reasoning_tokens": agg["reasoning"],
            "cost_usd": None,
            "cost_usd_list": round(cost, 6) if self.price else None,
            "price_key": self.price_key,
            "price_evidence": price_evidence,
            "cohort_evidence": cohort_evidence,
            "monitor_state": monitor_state,
        }


def list_cost_from_tokens(
    tool: str, model: str, tokens: dict | None, prices: dict
) -> float | None:
    """Backfill: list-price cost from parse_tokens() totals (no per-request long-context rule)."""
    if not tokens:
        return None
    _, p = find_price(model, prices)
    if p is None:
        return None
    if tool == "claude":
        # The result line of older logs has the 1 h / 5 min split only in `usage.cache_creation`; parse_tokens drops
        # it, and Claude Code writes 1 h entries, so cache creation is priced at the 1 h rate.
        cw = tokens.get("cache_creation_input_tokens") or 0
        unc = (tokens.get("input_tokens_uncached") or 0) - cw
        return cost_usd(
            p,
            unc,
            tokens.get("cached_input_tokens") or 0,
            tokens.get("output_tokens") or 0,
            0,
            cw,
        )
    return cost_usd(
        p,
        tokens.get("input_tokens_uncached") or 0,
        tokens.get("cached_input_tokens") or 0,
        tokens.get("output_tokens") or 0,
    )
