"""Results record the isolation of bot/referee processes, and never mix sandboxed and unsandboxed ones."""

from __future__ import annotations

import json
import tempfile
import unittest
from dataclasses import asdict
from pathlib import Path
from unittest import mock

from common import isolation
from devrun import run_dev, run_matrix
from harness import isolation_record, league, score
from harness.engine import MatchResult, seed_key_fingerprint
from harness.games import get_adapter
from harness.league_checkpoints import LeagueCheckpoints

SAFE = {"backend": "seatbelt", "unsafe": False}
UNSAFE = {"backend": "none", "unsafe": True}
SWITCHES = dict.fromkeys(isolation_record.OPERATOR_VARS, "1")


class OperatorSwitches(unittest.TestCase):
    def test_agents_do_not_inherit_them(self):
        env = run_dev.agent_base_env({**SWITCHES, "BENCH_MAX_CORES": "6"})
        self.assertEqual(env, {"BENCH_MAX_CORES": "6"})

    def test_bot_hosts_do_not_inherit_them(self):
        from harness import match_worker

        with (
            mock.patch.dict("os.environ", {isolation.ENV_BOT_NO_SANDBOX: "1"}),
            tempfile.TemporaryDirectory() as tmp,
        ):
            _, env = match_worker._bot_host_command(
                get_adapter("clobber"), "baseline:random", "a", {}, None, Path(tmp)
            )
        self.assertFalse(set(env) & set(isolation_record.OPERATOR_VARS))


class Records(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)

    def test_summary_has_the_record(self):
        result = MatchResult("clobber", "a", "b", 0, 1, isolation=UNSAFE)
        self.assertEqual(result.summary()["isolation"], UNSAFE)

    def league_file(self, name: str, record: dict | None) -> Path:
        data = {
            "game": "clobber",
            "submission_metadata": {
                "x": {"build_sha256": "1" * 64},
                "y": {"build_sha256": "2" * 64},
            },
            "pair_outcomes": {"x||y": [1.0, 0.0]},
            "cross_table": {
                "x": {"y": {"games": 2, "wins": 1.0}},
                "y": {"x": {"games": 2, "wins": 1.0}},
            },
            "match_diagnostics": [{"a": "x", "b": "y"}],
        }
        if record is not None:
            data["isolation"] = record
        path = self.tmp / f"{name}.json"
        path.write_text(json.dumps(data))
        return path

    def test_reuse_does_not_mix(self):
        for name, record, unsafe, reused in (
            ("legacy", None, False, True),
            ("safe", SAFE, False, True),
            ("unsafe-into-safe", UNSAFE, False, False),
            ("legacy-into-unsafe", None, True, False),
            ("unsafe", UNSAFE, True, True),
        ):
            with self.subTest(name):
                index = league._load_reuse_index(
                    [self.league_file(name, record)], "clobber", 2, unsafe=unsafe
                )
                self.assertEqual(bool(index), reused)

    def test_checkpoints_do_not_mix(self):
        result = MatchResult(
            "clobber",
            "a",
            "b",
            1,
            1,
            scores_a=[1.0],
            returns_a=[1.0],
            returns_b=[-1.0],
            seed_key_fingerprint=seed_key_fingerprint(),
        )
        data = asdict(result)
        del data["isolation"]
        legacy, unsafe = self.tmp / "legacy.json", self.tmp / "unsafe.json"
        legacy.write_text(json.dumps(data))
        unsafe.write_text(json.dumps({**data, "isolation": UNSAFE}))
        with mock.patch.object(isolation_record, "current", return_value=SAFE):
            load = LeagueCheckpoints.load
            self.assertIsNotNone(load(legacy, "clobber", "a", "b", 1, 1))
            self.assertIsNone(load(unsafe, "clobber", "a", "b", 1, 1))
        with mock.patch.object(isolation_record, "current", return_value=UNSAFE):
            self.assertIsNone(load(legacy, "clobber", "a", "b", 1, 1))
            self.assertIsNotNone(load(unsafe, "clobber", "a", "b", 1, 1))

    def test_score_overwrite_does_not_mix(self):
        prov = {"files_sha256": {"bot.py": "1"}, "submission_path": "ws"}
        out = self.tmp / "a1.json"
        out.write_text(json.dumps(prov))  # legacy: sandboxed
        score.check_overwrite(out, prov, False, SAFE)
        with self.assertRaises(score.OverwriteRefused):
            score.check_overwrite(out, prov, False, UNSAFE)
        score.check_overwrite(out, prov, True, UNSAFE)
        out.write_text(json.dumps({**prov, "isolation": UNSAFE}))
        with self.assertRaises(score.OverwriteRefused):
            score.check_overwrite(out, prov, False, SAFE)

    def test_matrix_forwards_isolation_to_score_and_reports_failure(self):
        runner = run_matrix.MatrixRunner(
            [], [], 1, 1, self.tmp, self.tmp, Path("python"), unsafe_no_sandbox=True
        )
        failed = mock.Mock(returncode=1, stderr="boom")
        with (
            mock.patch.object(run_matrix.subprocess, "run", return_value=failed) as run,
            mock.patch("sys.stderr") as stderr,
        ):
            runner.score_workspace(Path("score.py"), self.tmp, "agent", "clobber", 1)
        self.assertIn("--unsafe-no-sandbox", run.call_args.args[0])
        printed = "".join(str(c.args[0]) for c in stderr.write.call_args_list)
        self.assertIn("FAILED (exit 1)", printed)
        self.assertIn("boom", printed)


class SessionHistory(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.log = Path(tmp.name) / "_isolation_a1.json"

    def test_legacy_runs(self):
        records = run_dev.prior_session_isolation
        self.assertEqual(records({}, self.log), [{"unsafe": False}])
        self.assertEqual(
            records({"sandboxed": False, "sessions": [{}]}, self.log),
            [{"unsafe": True}],
        )
        self.assertFalse(run_dev.isolation_differs({"unsafe": False}, SAFE))
        self.assertTrue(run_dev.isolation_differs({"unsafe": False}, UNSAFE))

    def test_an_interrupted_session_is_remembered(self):
        self.log.write_text(json.dumps([UNSAFE]))
        self.assertIn(UNSAFE, run_dev.prior_session_isolation({}, self.log))


if __name__ == "__main__":
    unittest.main()
