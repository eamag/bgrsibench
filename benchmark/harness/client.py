"""LEGACY: used only by score.py to enumerate action_probs for exact exploitability on legacy games.
Matches run through match_worker.py.

Subprocess client for bot execution with strict wall-clock limits."""

import json
import os
import select
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from common import isolation
from harness import CODE_ROOT, PROJECT_ROOT
from harness.isolation_record import without_operator_vars

WORKER_SCRIPT = Path(__file__).resolve().parent / "worker.py"


class MatchFailure(Exception):
    """Base exception for bot execution failures."""

    failure_type = "failure"

    def __init__(self, message: str, details: str = ""):
        super().__init__(message)
        self.message = message
        self.details = details


class BotTimeout(MatchFailure):
    failure_type = "timeout"


class BotCrash(MatchFailure):
    failure_type = "crash"


class BotIllegalAction(MatchFailure):
    failure_type = "illegal_action"


class BotMalformedActionProbs(MatchFailure):
    failure_type = "malformed_action_probs"


class BotProcessClient:
    """Manages a single bot worker subprocess across games."""

    def __init__(self, data_dir: str, sandboxed: bool = True):
        self.data_dir = str(Path(data_dir).resolve())
        self.sandboxed = sandboxed
        self.proc: subprocess.Popen | None = None
        self._buf = b""
        self.initialized = False
        self.game_name: str | None = None
        self.player_id: int | None = None
        self.seed: int | None = None

    def start(self):
        if self.proc is not None and self.proc.poll() is None:
            return

        env = without_operator_vars(os.environ)
        env["OMP_NUM_THREADS"] = "1"
        env["MKL_NUM_THREADS"] = "1"
        env["VECLIB_MAXIMUM_THREADS"] = "1"
        env["OPENBLAS_NUM_THREADS"] = "1"

        # Prepend repo root to PYTHONPATH
        repo_root = CODE_ROOT
        existing_pythonpath = env.get("PYTHONPATH", "")
        env["PYTHONPATH"] = (
            f"{repo_root}:{existing_pythonpath}"
            if existing_pythonpath
            else str(repo_root)
        )

        cmd = [sys.executable, "-B", str(WORKER_SCRIPT)]
        if self.sandboxed:
            # Fail closed: without an isolation backend this raises instead of silently
            # running the bot worker unsandboxed. BENCH_BOT_NO_SANDBOX=1 selects the warned passthrough.
            backend = isolation.select_bot_backend()
            readable_paths = [
                Path(self.data_dir).resolve(),
                (PROJECT_ROOT / ".venv").resolve(),
                (PROJECT_ROOT / "open_spiel").resolve(),
                (PROJECT_ROOT / "novel_games").resolve(),
                WORKER_SCRIPT.resolve(),
            ]
            cmd = backend.wrap_agent_command(
                cmd,
                workspace=None,
                readable_paths=readable_paths,
                writable_paths=[],
                repo_root=PROJECT_ROOT,
                gpu=os.environ.get("BENCH_BOT_GPU", "1") != "0",
            )

        self.proc = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=env,
            bufsize=0,
        )
        os.set_blocking(self.proc.stdout.fileno(), False)
        self._buf = b""

    def is_alive(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def kill(self):
        if self.proc is not None:
            try:
                if self.proc.poll() is None:
                    self.proc.kill()
                    self.proc.wait(timeout=1.0)
            except Exception:
                pass
            finally:
                self.proc = None
                self._buf = b""
                self.initialized = False

    def _read_response_line(self, timeout_s: float) -> str:
        """Read a single newline-terminated line within timeout_s wall-clock seconds."""
        t0 = time.perf_counter()
        while b"\n" not in self._buf:
            elapsed = time.perf_counter() - t0
            rem = timeout_s - elapsed
            if rem <= 0:
                self.kill()
                raise BotTimeout(
                    f"Timed out after {timeout_s:.3f}s waiting for response"
                )

            r, _, _ = select.select([self.proc.stdout], [], [], rem)
            if not r:
                self.kill()
                raise BotTimeout(f"Timed out after {timeout_s:.3f}s in select")

            try:
                chunk = os.read(self.proc.stdout.fileno(), 65536)
            except OSError as e:
                self.kill()
                raise BotCrash(f"Subprocess pipe read error: {e}")

            if not chunk:
                # EOF reached: subprocess exited
                stderr_out = ""
                if self.proc.stderr:
                    try:
                        stderr_out = self.proc.stderr.read().decode(errors="replace")
                    except Exception:
                        pass
                retcode = self.proc.poll()
                self.kill()
                raise BotCrash(
                    f"Subprocess exited unexpectedly (code {retcode}). Stderr: {stderr_out}"
                )

            self._buf += chunk

        # Extract line from buffer
        line, sep, remainder = self._buf.partition(b"\n")
        self._buf = remainder
        return line.decode("utf-8").strip()

    def _send_command(
        self, cmd_dict: dict[str, Any], timeout_s: float
    ) -> dict[str, Any]:
        if not self.is_alive():
            self.start()

        msg_bytes = json.dumps(cmd_dict).encode("utf-8") + b"\n"
        try:
            self.proc.stdin.write(msg_bytes)
            self.proc.stdin.flush()
        except (BrokenPipeError, OSError) as e:
            self.kill()
            raise BotCrash(f"Failed to write to subprocess stdin: {e}")

        line = self._read_response_line(timeout_s)
        try:
            resp = json.loads(line)
        except json.JSONDecodeError as e:
            self.kill()
            raise BotCrash(f"Worker returned invalid JSON: {line} ({e})")

        if resp.get("status") != "ok":
            err = resp.get("error", "Unknown error")
            tb = resp.get("traceback", "")
            self.kill()
            raise BotCrash(f"Worker error: {err}", details=tb)

        return resp

    def init_bot(self, game_name: str, player_id: int, seed: int, timeout_s: float):
        self.game_name = game_name
        self.player_id = player_id
        self.seed = seed
        cmd = {
            "cmd": "init",
            "game_name": game_name,
            "player_id": player_id,
            "seed": seed,
            "data_dir": self.data_dir,
        }
        self._send_command(cmd, timeout_s)
        self.initialized = True

    def new_game(self, game_name: str, player_id: int, seed: int, timeout_s: float):
        """Backward compatibility: calls init_bot if not already initialized for this seat."""
        if not self.initialized:
            self.init_bot(game_name, player_id, seed, timeout_s)

    def act(self, obs: dict[str, Any], timeout_s: float) -> int:
        cmd = {"cmd": "act", "obs": obs}
        resp = self._send_command(cmd, timeout_s)
        action = resp.get("action")
        if action is None or not isinstance(action, int):
            raise BotIllegalAction(f"Bot returned non-integer action: {action}")
        return action

    def action_probs(self, obs: dict[str, Any], timeout_s: float) -> dict[int, float]:
        cmd = {"cmd": "action_probs", "obs": obs}
        resp = self._send_command(cmd, timeout_s)
        probs = resp.get("action_probs")
        if not isinstance(probs, dict):
            raise BotMalformedActionProbs(
                f"Bot returned non-dict action_probs: {probs}"
            )
        try:
            return {int(k): float(v) for k, v in probs.items()}
        except (ValueError, TypeError) as e:
            raise BotMalformedActionProbs(f"Failed to parse action_probs: {e}")

    def close(self):
        if self.is_alive():
            try:
                self.proc.stdin.write(b'{"cmd": "quit"}\n')
                self.proc.stdin.flush()
                self.proc.wait(timeout=0.5)
            except Exception:
                pass
        self.kill()

    def __del__(self):
        self.close()
