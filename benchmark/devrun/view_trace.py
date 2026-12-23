#!/usr/bin/env python3
"""Human-readable viewer for benchmark agent traces (dev.log, acp.jsonl, trace.jsonl.zst/.gz).

Skips noisy streaming/ACTIVE/system JSON events and prints a clean timeline of:
- Run header (model, game, status, wall/CPU/GPU/RAM, token totals)
- Agent plans (update_steps), thoughts/responses, file reads/writes/edits, commands & outputs
- Errors and final summary

Usage:
    .venv/bin/python devrun/view_trace.py runs/helium_1h_20261221/.../a1
    .venv/bin/python devrun/view_trace.py path/to/dev.log --compact
    .venv/bin/python devrun/view_trace.py path/to/dev.log --follow
    .venv/bin/python devrun/view_trace.py path/to/trace.jsonl.zst --md trace.md
"""

from __future__ import annotations

import argparse
import gzip
import json
import shutil
import subprocess
import sys
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any


def _use_color(args: argparse.Namespace) -> bool:
    if args.md or args.no_color:
        return False
    return sys.stdout.isatty()


class Style:
    def __init__(self, enabled: bool):
        self.e = enabled

    def _w(self, code: str, text: str) -> str:
        return f"\033[{code}m{text}\033[0m" if self.e else text

    def bold(self, s: str) -> str:
        return self._w("1", s)

    def dim(self, s: str) -> str:
        return self._w("2", s)

    def cyan(self, s: str) -> str:
        return self._w("36", s)

    def green(self, s: str) -> str:
        return self._w("32", s)

    def yellow(self, s: str) -> str:
        return self._w("33", s)

    def red(self, s: str) -> str:
        return self._w("31", s)

    def magenta(self, s: str) -> str:
        return self._w("35", s)


def _resolve_trace(path: Path) -> tuple[Path, Path | None]:
    """Return (trace_file, run_dir_or_none)."""
    if path.is_dir():
        for name in ("dev.log", "acp.jsonl", "trace.jsonl.zst", "trace.jsonl.gz"):
            cand = path / name
            if cand.is_file():
                return cand, path
        raise FileNotFoundError(
            f"No dev.log / acp.jsonl / trace.jsonl.* found in {path}"
        )
    return path, path.parent if (path.parent / "run.json").is_file() else None


def _iter_lines(trace_file: Path) -> Iterator[str]:
    name = trace_file.name
    if name.endswith(".zst"):
        zstd = shutil.which("zstd")
        if not zstd:
            raise RuntimeError("zstd binary required to read .zst traces")
        proc = subprocess.Popen(
            [zstd, "-dc", str(trace_file)],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            errors="replace",
        )
        assert proc.stdout is not None
        yield from proc.stdout
        proc.wait()
    elif name.endswith(".gz"):
        with gzip.open(trace_file, "rt", encoding="utf-8", errors="replace") as fh:
            yield from fh
    else:
        with trace_file.open("r", encoding="utf-8", errors="replace") as fh:
            yield from fh


def _shorten_path(p: str, cwd: str | None) -> str:
    if not p:
        return ""
    if cwd and p.startswith(cwd.rstrip("/") + "/"):
        return p[len(cwd.rstrip("/")) + 1 :]
    home = str(Path.home())
    if p.startswith(home + "/"):
        return "~/" + p[len(home) + 1 :]
    return p


def _truncate_output(text: str, max_lines: int, max_chars: int) -> str:
    lines = [ln.rstrip() for ln in text.strip().splitlines() if ln.strip()]
    if not lines:
        return ""
    if len(lines) > max_lines:
        head = max(2, max_lines // 2)
        tail = max_lines - head
        omitted = len(lines) - max_lines
        lines = lines[:head] + [f"… ({omitted} lines omitted) …"] + lines[-tail:]
    out = "\n".join(lines)
    if len(out) > max_chars:
        out = out[:max_chars] + " …"
    return out


class TraceFormatter:
    def __init__(
        self,
        *,
        style: Style,
        md: bool = False,
        compact: bool = False,
        show_reads: bool = False,
        max_out_lines: int = 8,
        max_out_chars: int = 800,
    ):
        self.s = style
        self.md = md
        self.compact = compact
        self.show_reads = show_reads
        self.max_out_lines = 3 if compact else max_out_lines
        self.max_out_chars = 260 if compact else max_out_chars
        self.cwd: str | None = None
        self.model: str | None = None
        self._text_buf: dict[int, list[str]] = {}
        self.tokens = {"in": 0, "out": 0, "think": 0, "cache": 0}
        self.tool_counts: dict[str, int] = {}
        self._read_streak: list[str] = []

    def _flush_reads(self) -> list[str]:
        if not self._read_streak:
            return []
        files = self._read_streak
        self._read_streak = []
        if len(files) == 1:
            msg = f"read {files[0]}"
        else:
            shown = ", ".join(files[:4]) + (
                f" (+{len(files) - 4} more)" if len(files) > 4 else ""
            )
            msg = f"read {len(files)} files: {shown}"
        if self.md:
            return [f"- *Read*: `{msg}`"]
        return [self.s.dim(f"  [read] {msg}")]

    def _emit_tool(
        self,
        step_id: str,
        name: str,
        params: dict[str, Any],
        output: str,
        duration: float | None,
    ) -> list[str]:
        self.tool_counts[name] = self.tool_counts.get(name, 0) + 1
        dt = f" ({duration:.1f}s)" if duration is not None and duration >= 0.5 else ""

        if (
            name
            in ("read_file", "view_file", "list_dir", "grep_search", "find_by_name")
            and not self.show_reads
        ):
            target = (
                params.get("Path")
                or params.get("DirectoryPath")
                or params.get("SearchPath")
                or params.get("Query")
                or name
            )
            self._read_streak.append(_shorten_path(str(target), self.cwd))
            return []

        out_lines = self._flush_reads()

        if name == "update_steps":
            steps = params.get("steps") or []
            active = [
                st.get("title", "") for st in steps if st.get("status") == "in_progress"
            ]
            done_n = sum(1 for st in steps if st.get("status") == "done")
            summary = f"{done_n}/{len(steps)} done" + (
                f" -> {', '.join(active)}" if active else ""
            )
            if self.md:
                out_lines.append(f"- **Plan** ({step_id}): {summary}")
            else:
                out_lines.append(self.s.magenta(f"[{step_id}] PLAN: {summary}"))
            return out_lines

        if name in (
            "write_file",
            "write_to_file",
            "edit_file",
            "replace_file_content",
            "multi_replace_file_content",
        ):
            path = _shorten_path(
                str(params.get("Path") or params.get("TargetFile") or ""), self.cwd
            )
            verb = "WRITE" if "write" in name else "EDIT"
            if self.md:
                out_lines.append(f"- **{verb}** `{path}`{dt}")
            else:
                out_lines.append(
                    f"{self.s.cyan(f'[{step_id}] {verb}')} {path}{self.s.dim(dt)}"
                )
            return out_lines

        if name in ("run_command", "bash", "shell", "execute"):
            cmd = str(params.get("CommandLine") or params.get("command") or "").strip()
            cmd_one = " ".join(cmd.splitlines())
            if len(cmd_one) > (120 if self.compact else 220):
                cmd_one = cmd_one[: (120 if self.compact else 220)] + " …"
            trunc = _truncate_output(output, self.max_out_lines, self.max_out_chars)
            if self.md:
                out_lines.append(f"- **CMD** ({step_id}{dt}): `{cmd_one}`")
                if trunc:
                    out_lines.append(
                        "  ```text\n  " + trunc.replace("\n", "\n  ") + "\n  ```"
                    )
            else:
                out_lines.append(
                    f"{self.s.green(f'[{step_id}] CMD')}{self.s.dim(dt)}: {cmd_one}"
                )
                if trunc:
                    for tl in trunc.splitlines():
                        out_lines.append(self.s.dim("    | ") + tl)
            return out_lines

        # Generic tool
        brief = _shorten_path(
            str(
                params.get("Path")
                or params.get("CommandLine")
                or params.get("query")
                or ""
            ),
            self.cwd,
        )
        if not brief and params:
            brief = json.dumps(params, ensure_ascii=False)[:100]
        if self.md:
            out_lines.append(f"- **{name}** ({step_id}{dt}): `{brief}`")
        else:
            out_lines.append(
                f"{self.s.yellow(f'[{step_id}] {name}')}{self.s.dim(dt)}: {brief}"
            )
        return out_lines

    def feed_line(self, raw_line: str) -> list[str]:
        s = raw_line.strip()
        if not s:
            return []
        if not s.startswith("{"):
            # Plain-text error or notable stdout line
            low = s.lower()
            if any(
                k in low
                for k in ("error", "agy_error", "traceback", "exception", "quota")
            ):
                out = self._flush_reads()
                out.append(
                    f"> **ERROR**: `{s[:260]}`"
                    if self.md
                    else self.s.red(f"[ERROR] {s[:260]}")
                )
                return out
            return []

        try:
            obj = json.loads(s)
        except ValueError:
            return []
        if not isinstance(obj, dict):
            return []

        # --- Format 1: agy stream-json ---
        if "event" in obj:
            ev = obj.get("event")
            if ev == "init":
                init = obj.get("init") or {}
                self.model = init.get("model")
                self.cwd = init.get("cwd")
                return []
            if ev == "step_update":
                su = obj.get("step_update") or {}
                st = su.get("step_type")
                state = su.get("state")
                idx = int(su.get("step_index") or 0)

                if st == "agent_response":
                    delta = su.get("text_delta") or su.get("text") or ""
                    if delta:
                        self._text_buf.setdefault(idx, []).append(delta)
                    if state == "DONE":
                        u = su.get("usage") or {}
                        self.tokens["in"] += int(u.get("input_tokens") or 0)
                        self.tokens["out"] += int(u.get("output_tokens") or 0)
                        self.tokens["think"] += int(u.get("thinking_tokens") or 0)
                        self.tokens["cache"] += int(u.get("cache_read_tokens") or 0)
                        text = "".join(self._text_buf.pop(idx, [])).strip()
                        if text:
                            out = self._flush_reads()
                            if self.md:
                                out.append(f"\n> **Agent (#{idx})**: {text}\n")
                            else:
                                out.append(self.s.bold(f"[#{idx} AGENT] ") + text)
                            return out
                    return []

                if st == "tool" and state == "DONE":
                    ti = su.get("tool_info") or {}
                    return self._emit_tool(
                        f"#{idx}",
                        str(su.get("tool_name") or ti.get("name") or "tool"),
                        ti.get("parameters") or {},
                        str(ti.get("output") or ti.get("result") or ""),
                        su.get("duration_seconds"),
                    )

                if st == "error_message" and state == "DONE":
                    msg = su.get("message") or su.get("error") or ""
                    if msg:
                        out = self._flush_reads()
                        out.append(self.s.red(f"[#{idx} ERROR] {msg}"))
                        return out
                return []

            if ev == "result":
                res = obj.get("result") or {}
                status = res.get("status")
                resp = (res.get("response") or "").strip()
                out = self._flush_reads()
                if status or resp:
                    snippet = _truncate_output(resp, 10, 800)
                    if self.md:
                        out.append(f"\n### Final Result (`{status}`)\n{snippet}\n")
                    else:
                        out.append(self.s.bold(f"\n=== RESULT ({status}) ==="))
                        if snippet:
                            out.append(snippet)
                return out

        # --- Format 2: Vibe ACP JSONL (acp.jsonl) ---
        if "method" in obj:
            method = str(obj.get("method") or "")
            params = obj.get("params") or {}
            if method == "session/update":
                upd = params.get("update") or {}
                kind = upd.get("sessionUpdate") or upd.get("type") or ""
                if kind == "tool_call_update" and upd.get("status") == "completed":
                    title = str(upd.get("title") or upd.get("toolCallId") or "tool")
                    raw_out = upd.get("rawOutput") or ""
                    if isinstance(raw_out, dict):
                        raw_out = json.dumps(raw_out)
                    return self._emit_tool(
                        "acp", title, upd.get("rawInput") or {}, str(raw_out), None
                    )
                if kind == "agent_message_chunk":
                    content = upd.get("content") or {}
                    txt = (
                        (content.get("text") or "").strip()
                        if isinstance(content, dict)
                        else ""
                    )
                    if txt and len(txt) > 30:
                        out = self._flush_reads()
                        out.append(self.s.bold("[AGENT] ") + txt[:300])
                        return out
            return []

        # --- Format 3: Claude / Codex / Muse / Pi / OpenCode JSONL ---
        typ = str(obj.get("type") or "")
        if typ == "assistant":
            msg = obj.get("message") or {}
            out = []
            for blk in msg.get("content") or []:
                if not isinstance(blk, dict):
                    continue
                if blk.get("type") == "text" and blk.get("text", "").strip():
                    out += self._flush_reads()
                    out.append(self.s.bold("[AGENT] ") + blk["text"].strip()[:400])
                elif blk.get("type") == "tool_use":
                    out += self._emit_tool(
                        "tool",
                        str(blk.get("name") or "tool"),
                        blk.get("input") or {},
                        "",
                        None,
                    )
            return out
        if typ == "item.completed":
            item = obj.get("item") or {}
            it = item.get("type")
            if it == "command_execution":
                return self._emit_tool(
                    "cmd",
                    "run_command",
                    {"CommandLine": item.get("command") or ""},
                    str(item.get("aggregated_output") or ""),
                    None,
                )
            if it == "agent_message" and item.get("text"):
                out = self._flush_reads()
                out.append(self.s.bold("[AGENT] ") + str(item["text"]).strip()[:400])
                return out

        return []

    def finish(self) -> list[str]:
        out = self._flush_reads()
        if any(self.tokens.values()) or self.tool_counts:
            t_str = ", ".join(f"{k}={v}" for k, v in sorted(self.tool_counts.items()))
            tok_str = (
                f"in={self.tokens['in']:,} (cache={self.tokens['cache']:,}) "
                f"out={self.tokens['out']:,} think={self.tokens['think']:,}"
                if any(self.tokens.values())
                else "n/a"
            )
            if self.md:
                out.append(
                    f"\n---\n**Totals:** tools: `{t_str}` | tokens: `{tok_str}`\n"
                )
            else:
                out.append(
                    self.s.bold("\nTotals: ") + f"tools({t_str}) | tokens({tok_str})"
                )
        return out


def _print_header(
    run_dir: Path | None, trace_file: Path, s: Style, md: bool
) -> list[str]:
    lines: list[str] = []
    meta: dict[str, Any] = {}
    if run_dir and (run_dir / "run.json").is_file():
        try:
            meta = json.loads((run_dir / "run.json").read_text())
        except Exception:
            pass
    elif run_dir and (run_dir / ".budget_status.json").is_file():
        try:
            st = json.loads((run_dir / ".budget_status.json").read_text())
            meta = {
                "status": "running",
                "budget_used": {
                    "cpu_s": st.get("cpu_used_s"),
                    "gpu_s": st.get("gpu_s"),
                },
            }
        except Exception:
            pass

    title = f"{meta.get('game', trace_file.parent.name)} — {meta.get('model', 'trace')}"
    used = meta.get("budget_used") or {}
    stats = []
    if meta.get("status"):
        stats.append(f"status={meta['status']}")
    if used.get("wall_s") is not None:
        stats.append(f"wall={used['wall_s']:.0f}s")
    if used.get("cpu_s") is not None:
        stats.append(f"cpu={used['cpu_s']:.0f}s")
    if used.get("gpu_s"):
        stats.append(f"gpu={used['gpu_s']:.1f}s")
    if used.get("peak_mem_gb") is not None:
        stats.append(f"mem={used['peak_mem_gb']:.2f}GB")
    stats.append(f"raw={trace_file.stat().st_size / 1024:.1f}KB")

    if md:
        lines.append(f"# Trace: {title}\n")
        lines.append(f"- Source: `{trace_file}`")
        lines.append(f"- Stats: `{' | '.join(stats)}`\n")
    else:
        lines.append(s.bold(f"=== {title} ==="))
        lines.append(s.dim(f"  {trace_file}  ({' | '.join(stats)})"))
    return lines


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Human-readable viewer for agent build traces."
    )
    parser.add_argument(
        "target",
        type=Path,
        help="Run directory or trace file (dev.log, acp.jsonl, trace.jsonl.zst)",
    )
    parser.add_argument(
        "--compact", "-c", action="store_true", help="Shorter command/output previews"
    )
    parser.add_argument(
        "--reads",
        action="store_true",
        help="Show every read_file/grep/list_dir individually instead of grouping",
    )
    parser.add_argument(
        "--follow",
        "-f",
        action="store_true",
        help="Live-tail an in-progress dev.log / acp.jsonl",
    )
    parser.add_argument(
        "--md",
        type=Path,
        default=None,
        help="Write clean Markdown transcript to this file instead of stdout",
    )
    parser.add_argument("--no-color", action="store_true", help="Disable ANSI colors")
    parser.add_argument(
        "--tail", type=int, default=0, help="Show only the last N rendered lines"
    )
    args = parser.parse_args(argv)

    trace_file, run_dir = _resolve_trace(args.target)
    s = Style(_use_color(args))
    fmt = TraceFormatter(
        style=s, md=args.md is not None, compact=args.compact, show_reads=args.reads
    )

    header = _print_header(run_dir, trace_file, s, args.md is not None)

    if args.follow:
        for ln in header:
            print(ln)
        with trace_file.open("r", encoding="utf-8", errors="replace") as fh:
            try:
                while True:
                    line = fh.readline()
                    if not line:
                        time.sleep(0.5)
                        continue
                    for out in fmt.feed_line(line):
                        print(out, flush=True)
            except KeyboardInterrupt:
                for out in fmt.finish():
                    print(out)
                return 0

    rendered = list(header)
    for line in _iter_lines(trace_file):
        rendered.extend(fmt.feed_line(line))
    rendered.extend(fmt.finish())

    if args.tail > 0:
        rendered = header + rendered[-args.tail :]

    text = "\n".join(rendered) + "\n"
    if args.md is not None:
        args.md.write_text(text, encoding="utf-8")
        print(f"Wrote readable trace ({len(rendered)} lines) to {args.md}")
    else:
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
