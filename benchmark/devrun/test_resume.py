"""End-to-end tests for resuming interrupted / quota-stopped developer runs."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from devrun.run_dev import build_launch_cmd, extract_session_id
from harness.audit import audit_workspace

REPO_ROOT = Path(__file__).resolve().parents[1]
PY = sys.executable


class ResumeRunTests(unittest.TestCase):
    def setUp(self) -> None:
        # The subprocess runs use fake agent commands. Where no sandbox exists (Linux CI) they run
        # unsandboxed; with Seatbelt or the run container available, that is still what gets used.
        env = patch.dict("os.environ", {"BENCH_UNSAFE_NO_SANDBOX": "1"})
        env.start()
        self.addCleanup(env.stop)
        runs_root = REPO_ROOT / "runs"
        runs_root.mkdir(exist_ok=True)
        self.tmp = Path(tempfile.mkdtemp(prefix="_test_resume_", dir=runs_root))

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_build_launch_cmd_uses_cli_resume_for_agy(self) -> None:
        cmd = build_launch_cmd(
            "agy",
            "gemini-helium-xhigh",
            30.0,
            is_resume=True,
            resume_session_id="conv-abc-123",
        )
        self.assertIn("--resume", cmd)
        self.assertEqual(cmd[cmd.index("--resume") + 1], "conv-abc-123")
        self.assertIn("Continue from where you left off", cmd[-1])

    def test_quota_interrupt_preserves_home_and_resumes_cleanly(self) -> None:
        # Session 1: emits init + tool + modifies bot.py + writes practice artifact + hits quota (exit 3).
        cmd1 = [
            PY,
            str(REPO_ROOT / "devrun" / "run_dev.py"),
            "--tool",
            "agy",
            "--model",
            "gemini-helium-xhigh",
            "--game",
            "amazons",
            "--no-wasm",
            "--attempt",
            "1",
            "--runs-dir",
            str(self.tmp),
            "--wall-minutes",
            "10",
            "--fake-cmd",
            (
                'printf \'{"event":"init","conversation_id":"conv-xyz-789"}\n'
                '{"event":"step_update","step_update":{"step_index":1,"state":"DONE","step_type":"tool","tool_name":"write_file"}}\n'
                "AGY_ERROR: RESOURCE_EXHAUSTED\n' && "
                'mkdir -p .practice && echo "weights_v1" > .practice/w.txt && '
                'printf "\n# session1_work\n" >> bot.py && exit 3'
            ),
        ]
        p1 = subprocess.run(cmd1, cwd=REPO_ROOT, capture_output=True, text=True)
        self.assertEqual(p1.returncode, 0, p1.stderr)

        ws = self.tmp / "agy_gemini-helium-xhigh" / "amazons" / "training" / "a1"
        rj1 = json.loads((ws / "run.json").read_text())
        self.assertEqual(rj1["status"], "quota")
        res1 = rj1["resume"]
        self.assertTrue(res1["resumable"])
        self.assertEqual(res1["conversation_id"], "conv-xyz-789")
        self.assertIsNotNone(res1["tool_home"])
        saved_home = ws.parent / res1["tool_home"]
        self.assertTrue(
            saved_home.is_dir(), "Preserved _agy_home must remain on disk for resume"
        )
        self.assertGreater(res1["remaining_wall_s"], 500.0)

        # Session 2: resume in the same workspace; verify prior edits & .practice survived and status=ok!
        cmd2 = [
            PY,
            str(REPO_ROOT / "devrun" / "run_dev.py"),
            "--tool",
            "agy",
            "--model",
            "gemini-helium-xhigh",
            "--game",
            "amazons",
            "--no-wasm",
            "--attempt",
            "1",
            "--runs-dir",
            str(self.tmp),
            "--wall-minutes",
            "10",
            "--resume",
            "--fake-cmd",
            (
                'grep -q "session1_work" bot.py && '
                'grep -q "weights_v1" .practice/w.txt && '
                'printf \'{"event":"step_update","step_update":{"step_index":2,"state":"DONE","step_type":"tool","tool_name":"edit_file"}}\n\' && '
                'printf "# session2_work\n" >> bot.py && echo "done" > NOTES.md'
            ),
        ]
        p2 = subprocess.run(cmd2, cwd=REPO_ROOT, capture_output=True, text=True)
        self.assertEqual(p2.returncode, 0, p2.stderr + p2.stdout)

        rj2 = json.loads((ws / "run.json").read_text())
        self.assertEqual(rj2["status"], "ok")
        self.assertFalse(rj2["resume"]["resumable"])
        self.assertEqual(len(rj2["sessions"]), 2)
        self.assertEqual(rj2["budget"]["wall_seconds"], 600.0)
        self.assertFalse(
            saved_home.exists(),
            "Tool home must be removed once terminal status is reached",
        )

        dev_log = (ws / "dev.log").read_text()
        self.assertIn('"event": "resume"', dev_log)
        self.assertEqual(extract_session_id("agy", dev_log), "conv-xyz-789")
        self.assertIn("session1_work", (ws / "bot.py").read_text())
        self.assertIn("session2_work", (ws / "bot.py").read_text())

        aud = audit_workspace(ws, "training", "amazons")
        self.assertTrue(aud["valid"], aud.get("validation_errors"))

    def test_run_matrix_keeps_resumable_quota_dir_and_resumes_next_pass(self) -> None:
        roster = self.tmp / "roster.toml"
        roster.write_text('[[agents]]\ntool = "agy"\nmodel = "gemini-helium-xhigh"\n')

        # Pass 1: hits quota mid-run
        p1 = subprocess.run(
            [
                PY,
                str(REPO_ROOT / "devrun" / "run_matrix.py"),
                "--agents",
                str(roster),
                "--games",
                "pig",
                "--no-wasm",
                "--attempts",
                "1",
                "--runs-dir",
                str(self.tmp),
                "--wall-minutes",
                "10",
                "--parallel",
                "1",
                "--no-score",
                "--fake-cmd",
                (
                    'printf \'{"event":"init","conversation_id":"conv-mat-1"}\nRESOURCE_EXHAUSTED\n\' && '
                    'printf "\n# pass1\n" >> bot.py && exit 3'
                ),
            ],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
        )
        self.assertEqual(p1.returncode, 0, p1.stderr)
        ws = self.tmp / "agy_gemini-helium-xhigh" / "pig" / "training" / "a1"
        self.assertTrue(
            ws.is_dir(), "Resumable quota workspace should NOT be moved aside"
        )
        self.assertEqual(list(ws.parent.glob("a1.quota-*")), [])

        # Clear cooldown marker (simulating quota reset) and run Pass 2
        q_marker = self.tmp / "agy_gemini-helium-xhigh" / ".quota_stop"
        if q_marker.exists():
            q_marker.unlink()

        p2 = subprocess.run(
            [
                PY,
                str(REPO_ROOT / "devrun" / "run_matrix.py"),
                "--agents",
                str(roster),
                "--games",
                "pig",
                "--no-wasm",
                "--attempts",
                "1",
                "--runs-dir",
                str(self.tmp),
                "--wall-minutes",
                "10",
                "--parallel",
                "1",
                "--no-score",
                "--fake-cmd",
                'grep -q "pass1" bot.py && printf \'{"step_type":"tool"}\n# pass2\n\' >> bot.py',
            ],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
        )
        self.assertEqual(p2.returncode, 0, p2.stderr)
        rj = json.loads((ws / "run.json").read_text())
        self.assertEqual(rj["status"], "ok")
        self.assertEqual(len(rj["sessions"]), 2)
        self.assertIn("pass1", (ws / "bot.py").read_text())
        self.assertIn("pass2", (ws / "bot.py").read_text())


if __name__ == "__main__":
    unittest.main()
