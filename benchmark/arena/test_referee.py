"""Community bots under the referee and the scorer, and the build's audit failing closed."""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from arena import test_arena as base

BUILD = base.BENCHMARK / "arena" / "build_submission.sh"


class Scored(base.Base):
    @unittest.skipIf(base.NO_CLOBBER, str(base.NO_CLOBBER))
    def test_sandboxed_match_and_league_entry(self):
        from arena import check
        from harness.engine import run_match
        from harness.league import community_submission

        bot = self.submission(
            "scored",
            (base.TEMPLATES / "clobber" / "alphabeta" / "src" / "lib.rs").read_text(),
        )
        with self.assertRaisesRegex(ValueError, "not built"):
            community_submission(bot, "clobber")
        check.build(bot)
        entry = community_submission(bot, "clobber")
        self.assertEqual(entry["id"], "community/tester/scored")
        with self.assertRaisesRegex(ValueError, "not 'breakthrough'"):
            community_submission(bot, "breakthrough")
        result = run_match("clobber", str(bot), "baseline:random", games=2, seed=1)
        self.assertEqual((result.failures_a, result.failures_b), ([], []))
        self.assertIn("unsafe", result.summary()["isolation"])
        with (
            mock.patch.dict(os.environ, {"BENCH_BOT_PROCESS": "0"}),
            self.assertRaisesRegex(RuntimeError, "bot host processes"),
        ):
            run_match("clobber", str(bot), "baseline:random", games=2, seed=1)


class Audit(base.Base):
    """A stand-in cargo, so that both dep-info layouts and a missing one are covered on any toolchain."""

    def build(self, dep_info: str | None) -> subprocess.CompletedProcess:
        bot = self.submission(f"audit{len(list(self.work.rglob('lib.rs')))}")
        shim = Path(tempfile.mkdtemp(dir=self.work))
        script = [
            '#!/bin/sh\nset -eu\nr="$CARGO_TARGET_DIR/wasm32-unknown-unknown/release"'
        ]
        script.append('mkdir -p "$r/build/bot/0/out"\n: >"$r/bot.wasm"')
        if dep_info is not None:
            script.append(f"printf '{dep_info}' >\"$r/build/bot/0/out/bot.d\"")
        cargo = shim / "cargo"
        cargo.write_text("\n".join(script) + "\n")
        cargo.chmod(0o755)
        env = {**os.environ, "PATH": f"{shim}{os.pathsep}{os.environ['PATH']}"}
        if "RUSTUP_HOME" not in env:
            env["RUSTUP_HOME"] = str(Path.home() / ".rustup")
        return subprocess.run(
            [shutil.which("sh"), str(BUILD), str(bot)],
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )

    def test_nested_dep_info(self):
        ok = self.build("src/lib.rs:\\n")
        self.assertEqual(ok.returncode, 0, ok.stderr)
        escaped = self.build("src/lib.rs:\\n/etc/hosts:\\n")
        self.assertIn("outside the submission", escaped.stderr)
        self.assertNotEqual(escaped.returncode, 0)

    def test_no_dep_info_fails(self):
        done = self.build(None)
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("cannot audit", done.stderr)


if __name__ == "__main__":
    unittest.main()
