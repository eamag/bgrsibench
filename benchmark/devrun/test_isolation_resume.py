"""--resume under a different isolation is refused, and one unsafe session makes the whole run unsafe."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from common.sandbox import is_sandbox_available
from harness.isolation_record import without_operator_vars

REPO_ROOT = Path(__file__).resolve().parents[1]
QUOTA = (
    'printf \'{"event":"init","conversation_id":"c1"}\n'
    "AGY_ERROR: RESOURCE_EXHAUSTED\n' && exit 3"
)


@unittest.skipUnless(is_sandbox_available(), "needs a sandbox to resume into")
class ResumeIsolation(unittest.TestCase):
    def setUp(self):
        runs = REPO_ROOT / "runs"
        runs.mkdir(exist_ok=True)
        self.tmp = Path(tempfile.mkdtemp(prefix="_test_isolation_", dir=runs))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.ws = self.tmp / "agy_gemini-helium-xhigh" / "amazons" / "training" / "a1"

    def run_dev(self, fake_cmd: str, *flags: str) -> subprocess.CompletedProcess:
        cmd = [sys.executable, str(REPO_ROOT / "devrun" / "run_dev.py")]
        cmd += ["--tool", "agy", "--model", "gemini-helium-xhigh", "--game", "amazons"]
        cmd += ["--attempt", "1", "--runs-dir", str(self.tmp), "--wall-minutes", "10"]
        return subprocess.run(
            [*cmd, "--fake-cmd", fake_cmd, *flags],
            cwd=REPO_ROOT,
            env=without_operator_vars(os.environ),
            capture_output=True,
            text=True,
            check=False,
        )

    def record(self) -> dict:
        return json.loads((self.ws / "run.json").read_text())

    def test_unsafe_run_is_not_resumed_sandboxed(self):
        first = self.run_dev(QUOTA, "--unsafe-no-sandbox")
        self.assertEqual(first.returncode, 0, first.stderr)
        before = (self.ws / "run.json").read_text()

        refused = self.run_dev("true", "--resume")
        self.assertEqual(refused.returncode, 2, refused.stderr)
        self.assertIn("ISOLATION CHANGED", refused.stderr)
        self.assertEqual((self.ws / "run.json").read_text(), before)

        # Interrupted before run.json: the log beside the workspace still remembers.
        (self.ws / "run.json").unlink()
        self.assertEqual(self.run_dev("true", "--resume").returncode, 2)

    def test_one_unsafe_session_marks_the_run(self):
        self.assertEqual(self.run_dev(QUOTA).returncode, 0)
        self.assertFalse(self.record()["isolation"]["unsafe"])
        second = self.run_dev("true", "--resume", "--unsafe-no-sandbox")
        self.assertEqual(second.returncode, 0, second.stderr)
        record = self.record()
        self.assertTrue(record["isolation"]["unsafe"])
        self.assertFalse(record["sandboxed"])
        self.assertEqual(
            [s["isolation"]["unsafe"] for s in record["sessions"]], [False, True]
        )


if __name__ == "__main__":
    unittest.main()
