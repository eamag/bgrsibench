#!/usr/bin/env python3
"""acp_client.py: stdlib-only ACP (JSON-RPC 2.0 over newline-delimited JSON) client for Mistral Vibe.

Vibe ships only an ACP server (no prompt mode). This client starts it, negotiates a session,
sets the advertised model / thinking / auto-approve options, sends one prompt and waits for
`stopReason`. Every message in both directions is logged as JSONL. Token usage reported by
Vibe (`usage_update` notifications and the prompt response) is written atomically to a JSON
file so the runner can enforce a live token cap while the run is in progress.

Exit 0 iff the prompt ends with `stopReason == "end_turn"`, non-zero otherwise.
"""

from __future__ import annotations

import argparse
import json
import os
import queue
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any


def now() -> float:
    return time.time()


class ACPClient:
    def __init__(
        self,
        binary: str,
        cwd: Path,
        log_path: Path,
        usage_path: Path,
        stderr_path: Path | None,
    ):
        self.cwd = Path(cwd).resolve()
        self.log_path = Path(log_path)
        self.usage_path = Path(usage_path)
        self.q: queue.Queue[dict] = queue.Queue()
        self.next_id = 1
        self.session_id: str | None = None
        self.stop_reason: str | None = None
        self.error: str | None = None
        self.usage: dict[str, Any] = {
            "mode": "none",
            "is_live": False,
            "promptTokens": 0,
            "completionTokens": 0,
            "cachedTokens": 0,
            "totalTokens": 0,
            "thoughtTokens": None,
            "cachedReadTokens": None,
            "cachedWriteTokens": None,
            "events": 0,
            "stopReason": None,
        }
        self.stderr_f = open(stderr_path, "wb") if stderr_path else subprocess.DEVNULL
        self.log_f = open(self.log_path, "w", encoding="utf-8")
        env = {**os.environ, "PWD": str(self.cwd)}
        self.proc = subprocess.Popen(
            [binary],
            cwd=self.cwd,
            env=env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=self.stderr_f,
            bufsize=0,
        )
        self.reader = threading.Thread(
            target=self._read_loop, daemon=True, name="acp-reader"
        )
        self.reader.start()

    def _write_usage(self) -> None:
        self.usage_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.usage_path.with_suffix(self.usage_path.suffix + ".tmp")
        tmp.write_text(json.dumps(self.usage) + "\n")
        os.replace(tmp, self.usage_path)

    def _record(self, direction: str, message: dict) -> None:
        self.log_f.write(
            json.dumps({"ts": now(), "direction": direction, "message": message}) + "\n"
        )
        self.log_f.flush()

    def _read_loop(self) -> None:
        assert self.proc.stdout is not None
        for raw in self.proc.stdout:
            try:
                m = json.loads(raw)
            except ValueError:
                self._record("recv-raw", {"raw": raw.decode("utf-8", "replace")[:4000]})
                continue
            self._record("recv", m)
            self.q.put(m)
        self.q.put({"__eof__": True})

    def send(self, message: dict) -> None:
        self._record("send", message)
        assert self.proc.stdin is not None
        self.proc.stdin.write((json.dumps(message) + "\n").encode())
        self.proc.stdin.flush()

    def request(self, method: str, params: dict, timeout_s: float) -> dict | None:
        mid = self.next_id
        self.next_id += 1
        self.send({"jsonrpc": "2.0", "id": mid, "method": method, "params": params})
        deadline = time.time() + timeout_s
        while True:
            remaining = deadline - time.time()
            if remaining <= 0:
                return None
            try:
                m = self.q.get(timeout=min(remaining, 0.5))
            except queue.Empty:
                continue
            if m.get("__eof__"):
                self.q.put(m)
                return None
            self._handle_notification(m)
            if m.get("id") == mid and ("result" in m or "error" in m):
                if "error" in m:
                    self.error = f"{method}: {json.dumps(m['error'])[:2000]}"
                    return None
                return m.get("result")

    def _handle_notification(self, m: dict) -> None:
        """Handle server requests and usage updates as they arrive."""
        if m.get("method") == "session/request_permission":
            params = m.get("params") or {}
            options = params.get("options") or []
            allowed = [o for o in options if str(o.get("kind", "")).startswith("allow")]
            choice = allowed or options
            oid = str((choice[0] if choice else {}).get("optionId") or "allow_once")
            self.send(
                {
                    "jsonrpc": "2.0",
                    "id": m["id"],
                    "result": {"outcome": {"outcome": "selected", "optionId": oid}},
                }
            )
        elif m.get("method") in (
            "session/elicitation",
            "session/request_acp_permission",
        ):
            # Auto-approve any other interactive request rather than hanging the run.
            self.send({"jsonrpc": "2.0", "id": m["id"], "result": {"outcome": "allow"}})
        if m.get("method") == "session/update":
            u = (m.get("params") or {}).get("update") or {}
            meta = u.get("_meta") or {}
            if u.get("sessionUpdate") == "usage_update" or any(
                k in meta for k in ("promptTokens", "completionTokens", "totalTokens")
            ):
                changed = False
                for src, dst in (
                    ("promptTokens", "promptTokens"),
                    ("completionTokens", "completionTokens"),
                    ("cachedTokens", "cachedTokens"),
                    ("totalTokens", "totalTokens"),
                    ("thoughtTokens", "thoughtTokens"),
                    ("cachedReadTokens", "cachedReadTokens"),
                    ("cachedWriteTokens", "cachedWriteTokens"),
                ):
                    if meta.get(src) is not None and meta[src] != self.usage.get(dst):
                        self.usage[dst] = meta[src]
                        changed = True
                if changed:
                    self.usage["events"] += 1
                    self.usage["mode"] = "live"
                    self.usage["is_live"] = True
                    self._write_usage()

    def wait_prompt(self, expected_id: int, timeout_s: float) -> None:
        deadline = time.time() + timeout_s
        while True:
            remaining = deadline - time.time()
            if remaining <= 0:
                self.error = self.error or f"prompt timed out after {timeout_s}s"
                return
            try:
                m = self.q.get(timeout=min(remaining, 0.5))
            except queue.Empty:
                continue
            if m.get("__eof__"):
                self.error = (
                    self.error
                    or "vibe-acp closed stdout before answering session/prompt"
                )
                return
            self._handle_notification(m)
            if m.get("id") == expected_id and ("result" in m or "error" in m):
                if "error" in m:
                    self.error = f"session/prompt: {json.dumps(m['error'])[:2000]}"
                    return
                result = m.get("result") or {}
                self.stop_reason = result.get("stopReason")
                self.usage["stopReason"] = self.stop_reason
                u = result.get("usage") or {}
                for src, dst in (
                    ("inputTokens", "promptTokens"),
                    ("outputTokens", "completionTokens"),
                    ("totalTokens", "totalTokens"),
                    ("thoughtTokens", "thoughtTokens"),
                    ("cachedReadTokens", "cachedReadTokens"),
                    ("cachedWriteTokens", "cachedWriteTokens"),
                ):
                    if u.get(src) is not None:
                        self.usage[dst] = max(
                            int(self.usage.get(dst) or 0), int(u[src])
                        )
                self._write_usage()
                return

    def close(self) -> None:
        try:
            if self.proc.stdin:
                self.proc.stdin.close()
        except OSError:
            pass
        try:
            self.proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait()
        self.log_f.close()
        if self.stderr_f not in (None, subprocess.DEVNULL):
            self.stderr_f.close()


def choose_option(options: list[dict], wanted: str) -> str | None:
    vals = [
        str(o.get("value")) for o in options if isinstance(o, dict) and "value" in o
    ]
    if wanted in vals:
        return wanted
    # Some Vibe builds rename a "-latest" alias ("mistral-medium-latest" -> "mistral-medium-3.5").
    # Never fall back to any other model: a run must use the model it is recorded as.
    if wanted.endswith("-latest"):
        for v in vals:
            if v.startswith(wanted.removesuffix("latest")):
                return v
    return wanted  # try the requested id anyway; Vibe may accept aliases it does not advertise


def current_value(result: dict | None, key: str) -> str | None:
    for o in (result or {}).get("configOptions") or []:
        if isinstance(o, dict) and o.get("id") == key:
            return o.get("currentValue")
    return None


def main() -> int:
    ap = argparse.ArgumentParser(description="Run one Mistral Vibe prompt over ACP")
    ap.add_argument("--vibe-bin", required=True)
    ap.add_argument("--workspace", required=True)
    ap.add_argument("--task-file", default=None)
    ap.add_argument("--task-text", default=None)
    ap.add_argument("--log", required=True)
    ap.add_argument("--usage-out", required=True)
    ap.add_argument("--stderr", default=None)
    ap.add_argument(
        "--model",
        required=True,
        help="model id, optionally followed by #thinking level",
    )
    ap.add_argument(
        "--thinking", default=None, help="override the thinking level in --model"
    )
    ap.add_argument("--init-timeout", type=float, default=90.0)
    ap.add_argument("--prompt-timeout", type=float, default=3600.0)
    args = ap.parse_args()

    model, _, effort_from_model = args.model.partition("#")
    thinking = args.thinking or effort_from_model
    if bool(args.task_file) == bool(args.task_text):
        ap.error("give exactly one of --task-file and --task-text")
    task = Path(args.task_file).read_text() if args.task_file else args.task_text
    # The client must run inside the sandbox, where the runner's workspace is the only writable place.
    client = ACPClient(
        args.vibe_bin,
        Path(args.workspace),
        Path(args.log),
        Path(args.usage_out),
        Path(args.stderr) if args.stderr else None,
    )
    try:
        init = client.request(
            "initialize",
            {
                "protocolVersion": 1,
                "clientCapabilities": {
                    "fs": {"readTextFile": False, "writeTextFile": False},
                    "terminal": False,
                    "mcp": False,
                },
            },
            args.init_timeout,
        )
        if init is None:
            client.usage["error"] = client.error or "initialize failed"
            client._write_usage()
            return 2
        # A fresh VIBE_HOME has no model catalog yet: the first session offers only the default model while the
        # catalog is being fetched. Ask again until the requested model is offered.
        for attempt in range(6):
            new = client.request(
                "session/new",
                {"cwd": str(Path(args.workspace).resolve()), "mcpServers": []},
                args.init_timeout,
            )
            if not new or not new.get("sessionId"):
                client.usage["error"] = client.error or "session/new failed"
                client._write_usage()
                return 2
            offered = [
                o.get("options") or []
                for o in new.get("configOptions") or []
                if isinstance(o, dict) and o.get("id") == "model"
            ]
            if not offered or choose_option(offered[0], model) in {
                str(o.get("value")) for o in offered[0] if isinstance(o, dict)
            }:
                break
            time.sleep(5)
        client.session_id = new["sessionId"]
        modes = (new.get("modes") or {}).get("availableModes") or []
        options = new.get("configOptions") or []
        selectable: dict[str, list[dict]] = {}
        for o in options:
            if isinstance(o, dict) and o.get("id"):
                selectable[str(o["id"])] = o.get("options") or []
        wanted = {"mode": "auto-approve", "model": model}
        if thinking:
            wanted["thinking"] = thinking
        chosen: dict[str, str] = {}
        for key, value in wanted.items():
            target = choose_option(selectable.get(key, []), value)
            chosen[key] = target
            if target and (
                not any(
                    o.get("id") == key and o.get("currentValue") == target
                    for o in options
                )
            ):
                result = client.request(
                    "session/set_config_option",
                    {"sessionId": client.session_id, "configId": key, "value": target},
                    min(30.0, args.init_timeout),
                )
            else:
                result = new
            if key == "model" and options and current_value(result, key) != target:
                client.usage["error"] = (
                    f"model {model!r} is not available in this Vibe login "
                    f"(session model: {current_value(result, key)!r})"
                )
                client._write_usage()
                print(client.usage["error"], file=sys.stderr)
                return 2
        # Prefer the dedicated mode method if the config-option path was not accepted.
        if not any(m.get("id") == "auto-approve" for m in modes):
            client.request(
                "session/set_mode",
                {"sessionId": client.session_id, "modeId": "auto-approve"},
                min(30.0, args.init_timeout),
            )
        client.usage["config"] = chosen
        client.usage["advertised_options"] = {
            k: sorted(str(o.get("value")) for o in v if isinstance(o, dict))
            for k, v in selectable.items()
        }
        client._write_usage()

        # The ACP prompt id is the next request id; session/prompt's result carries stopReason.
        mid = client.next_id
        client.request_direct = None
        client.send(
            {
                "jsonrpc": "2.0",
                "id": mid,
                "method": "session/prompt",
                "params": {
                    "sessionId": client.session_id,
                    "prompt": [{"type": "text", "text": task}],
                },
            }
        )
        client.wait_prompt(mid, args.prompt_timeout)
        if client.error:
            client.usage["error"] = client.error
        client._write_usage()
        return 0 if client.stop_reason == "end_turn" else 1
    finally:
        client.close()


if __name__ == "__main__":
    sys.exit(main())
