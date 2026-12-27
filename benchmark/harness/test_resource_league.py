import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from harness.leaderboard import build_game
from harness.league import find_valid_submissions
from harness.test_run_budget import (
    local_guard,
    resource_budget,
    resource_used,
)


class ResourceLeagueTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.runs = Path(self.tmp.name) / "runs"
        self.attempt = (
            self.runs
            / "pi_litert_gemma-4-e2b-coreai-32k"
            / "breakthrough5"
            / "training"
            / "a1"
        )
        self.attempt.mkdir(parents=True)
        (self.attempt / "bot.py").write_text("# test bot\n")
        (self.attempt / "TASK.md").write_text("test\n")
        self.run = {
            "tool": "pi",
            "model": "litert/gemma-4-e2b-coreai-32k",
            "game": "breakthrough5",
            "condition": "training",
            "contract": "v6.1",
            "status": "ok",
            "budget": resource_budget(),
            "budget_used": resource_used(),
            "local_model_guard": local_guard(),
        }
        (self.attempt / "run.json").write_text(json.dumps(self.run))
        audit = {
            "run_json_present": True,
            "valid": True,
            "run_data": self.run,
            "budget": self.run["budget"],
            "budget_used": self.run["budget_used"],
            "contract": "v6.1",
            "file_list": {},
        }
        provenance = {
            "submission_path": str(self.attempt),
            "run_id": "run-test",
            "run_json": {
                "game": "breakthrough5",
                "condition": "training",
                "contract": "v6.1",
                "status": "ok",
            },
            "build_sha256": "build-test",
            "files_sha256": {"bot.py": "file-test"},
        }
        for target, kwargs in (
            ("harness.league.audit_workspace", {"return_value": audit}),
            (
                "harness.league.entrant_identity",
                {"return_value": ("pi_litert", "training", "a1")},
            ),
            ("harness.league.build_provenance", {"return_value": provenance}),
        ):
            patcher = patch(target, **kwargs)
            patcher.start()
            self.addCleanup(patcher.stop)

    def select(self, cap):
        return find_valid_submissions("breakthrough5", self.runs, token_cap_usd=cap)

    def test_measured_local_run_is_eligible_with_evidence(self):
        submissions = self.select("resources")
        self.assertEqual(len(submissions), 1)
        entry = submissions[0]
        self.assertEqual(entry["tool"], "pi")
        self.assertEqual(entry["local_model_guard"]["cpu_s_exact"], 12.5)
        self.assertEqual(entry["budget_used"]["wall_s"], 56.0)
        self.assertEqual(entry["budget"]["resource_accounting"], "v7.3")

    def test_wasm_run_enters_its_module_and_never_bot_py(self):
        self.run["deliverable"] = "wasm"
        self.assertEqual(self.select("resources"), [])
        module = self.attempt / "wasm/agent/breakthrough5/bot/dist/bot.wasm"
        module.parent.mkdir(parents=True)
        module.write_bytes(b"wasm")
        entry = self.select("resources")[0]
        self.assertEqual(entry["path"], str(module.resolve()))
        self.assertEqual(
            list(entry["files_sha256"]), ["wasm/agent/breakthrough5/bot/dist/bot.wasm"]
        )

    def test_old_external_sidecar_is_rejected_only_in_explicit_modes(self):
        self.run["local_model_guard"]["owned_by_runner"] = False
        del self.run["local_model_guard"]["cpu_s_exact"]
        self.assertEqual(self.select("resources"), [])
        self.assertEqual(self.select(0.5), [])
        self.assertEqual(len(self.select(None)), 1)

    def test_missing_resource_measurement_is_not_a_none_bypass(self):
        del self.run["budget_used"]["wall_s"]
        self.assertEqual(self.select("resources"), [])

    def test_dashboard_refit_rechecks_the_local_guard(self):
        entry = self.select("resources")[0]
        sid = entry["id"]
        entry = copy.deepcopy(entry)
        entry["local_model_guard"]["cpu_s_exact"] = None
        league = {
            "game": "breakthrough5",
            "token_cap_usd": "resources",
            "submissions": [sid],
            "submission_metadata": {sid: entry},
            "ratings": {sid: {"bradley_terry": 0.0}},
            "cross_table": {},
        }
        warnings = []
        result = build_game(
            league, ["training"], False, warnings, token_cap_usd="resources"
        )
        self.assertIsNone(result)
        self.assertTrue(
            any("route guard failed" in warning for warning in warnings), warnings
        )


if __name__ == "__main__":
    unittest.main()
