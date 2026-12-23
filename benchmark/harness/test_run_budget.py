import tempfile
import tomllib
import unittest
from pathlib import Path

from harness.fixed_budget import write_report
from harness.run_budget import (
    check_local_model_guard,
    check_openrouter_guard,
    check_resource_compliance,
    describe_token_cap,
    parse_token_cap,
    read_run_budget,
)


class StarterConfigTests(unittest.TestCase):
    def test_practice_games_use_the_scored_engine_settings(self):
        from harness import CODE_ROOT
        from harness.config import get_game_info, get_game_limits

        manifest = CODE_ROOT.parent / "submissions" / "games.toml"
        for key, entry in tomllib.loads(manifest.read_text()).items():
            with self.subTest(game=key):
                config = get_game_info(key)
                for field in (
                    "engine",
                    "information",
                    "game_string",
                    "rust_name",
                    "rust_config",
                ):
                    if field in entry:
                        self.assertEqual(entry[field], config[field])
                self.assertGreater(get_game_limits(key)["move_time_s"], 0)


def resource_budget():
    return {
        "wall_seconds": 1800,
        "wall_grace_seconds": 60,
        "cpu_core_seconds": 3600,
        "gpu_core_seconds": None,
        "max_cores": 3.0,
        "mem_cap_gb": 6.0,
        "resource_accounting": "v7.3",
        "token_cap_usd": None,
        "token_cap_input_equiv": None,
    }


def resource_used():
    return {
        "wall_s": 56.0,
        "wall_cap_s": 1860.0,
        "wall_enforced_live": True,
        "over_wall_cap": False,
        "cpu_s": 100.0,
        "over_cpu_cap": False,
        "gpu_s": 0.0,
        "gpu": {"method": "ioreg AGXDeviceUserClient accumulatedGPUTime"},
        "gpu_cap_s": None,
        "over_gpu_cap": False,
        "max_cores": 3.0,
        "resource_caps_enforced_live": True,
        "peak_cores_2s": 1.0,
        "mem_cap_gb": 6.0,
        "peak_mem_gb": 3.0,
        "mem_kills": 0,
        "over_mem_cap": False,
        "cost_usd_list": None,
        "tokens": None,
    }


def local_guard():
    return {
        "owned_by_runner": True,
        "server_pid": 1234,
        "base_url": "http://127.0.0.1:19379/v1",
        "model": "gemma-4-e2b-coreai-32k",
        "models_seen": ["litert/gemma-4-e2b-coreai-32k"],
        "models_available": ["gemma-4-e2b-coreai-32k"],
        "models_available_end": ["gemma-4-e2b-coreai-32k"],
        "provider_charged_usd": 0,
        "cpu_s_exact": 12.5,
        "gpu_s_sampled": 2.0,
        "startup": {
            "wall_s": 3.0,
            "cpu_s_ledger": 1.5,
            "gpu_s_sampled": 0.5,
            "peak_mem_gb_by_role": {"model_server": 1.0},
        },
    }


class ResourceComplianceTests(unittest.TestCase):
    def test_resource_filter_is_explicit_and_labelled(self):
        self.assertEqual(parse_token_cap("resources"), "resources")
        self.assertIsNone(parse_token_cap(None))
        self.assertEqual(
            describe_token_cap("resources"),
            ("wall/CPU/memory/GPU resources", "_resources"),
        )

    def test_valid_resource_run_needs_no_token_price(self):
        ok, reason = check_resource_compliance(
            resource_budget(), resource_used(), "v6.1"
        )
        self.assertTrue(ok, reason)

    def test_missing_resource_evidence_fails_closed(self):
        used = resource_used()
        del used["wall_s"]
        ok, reason = check_resource_compliance(resource_budget(), used, "v6.1")
        self.assertFalse(ok)
        self.assertEqual(reason, "missing final wall usage")

    def test_old_uncapped_run_is_not_resource_eligible(self):
        budget = resource_budget()
        budget["resource_accounting"] = None
        ok, reason = check_resource_compliance(budget, resource_used(), "v6.1")
        self.assertFalse(ok)
        self.assertEqual(reason, "not a resource-accounted run")

    def test_token_budget_is_rejected_in_resource_mode(self):
        budget = resource_budget()
        budget["token_cap_usd"] = 0.5
        ok, reason = check_resource_compliance(budget, resource_used(), "v6.1")
        self.assertFalse(ok)
        self.assertEqual(reason, "resource-only run has a token budget")

    def test_over_cpu_and_memory_are_rejected(self):
        for field, value, reason in (
            ("cpu_s", 3601.0, "over CPU cap"),
            ("peak_mem_gb", 6.1, "over memory cap"),
            ("mem_kills", 1, "over memory cap"),
        ):
            with self.subTest(field=field):
                used = resource_used()
                used[field] = value
                ok, got = check_resource_compliance(resource_budget(), used, "v6.1")
                self.assertFalse(ok)
                self.assertEqual(got, reason)

    def test_read_run_budget_preserves_resource_fields(self):
        run = {"budget": resource_budget()}
        with tempfile.TemporaryDirectory() as tmp:
            budget = read_run_budget(Path(tmp), run, "training")
        self.assertEqual(budget["resource_accounting"], "v7.3")
        self.assertEqual(budget["wall_grace_seconds"], 60)
        self.assertEqual(budget["max_cores"], 3.0)
        self.assertEqual(budget["mem_cap_gb"], 6.0)

    def test_fixed_budget_token_report_rejects_resource_mode_explicitly(self):
        with self.assertRaisesRegex(ValueError, "without --budget-minutes"):
            write_report([], None, "training", (30, 60), Path("unused"), "resources")


class RouteGuardTests(unittest.TestCase):
    def test_owned_measured_local_route_is_valid(self):
        ok, reason = check_local_model_guard(local_guard())
        self.assertTrue(ok, reason)

    def test_old_external_sidecar_is_rejected(self):
        guard = local_guard()
        guard["owned_by_runner"] = False
        del guard["cpu_s_exact"]
        ok, reason = check_local_model_guard(guard)
        self.assertFalse(ok)
        self.assertEqual(
            reason, "local sidecar was not owned and measured by the runner"
        )

    def test_local_route_rejects_wrong_model_and_missing_cpu(self):
        for field, value in (
            ("models_seen", ["litert/another-model"]),
            ("cpu_s_exact", None),
            ("gpu_s_sampled", None),
            ("startup", None),
        ):
            with self.subTest(field=field):
                guard = local_guard()
                guard[field] = value
                ok, _ = check_local_model_guard(guard)
                self.assertFalse(ok)

    def test_openrouter_baseline_is_checked(self):
        guard = {
            "account_usage_baseline": 1.0,
            "account_usage_before": 1.0,
            "account_usage_after": 1.0,
            "provider_charged_usd": 0,
        }
        self.assertEqual(check_openrouter_guard(guard), (True, None))
        guard["account_usage_after"] = 1.1
        self.assertFalse(check_openrouter_guard(guard)[0])


if __name__ == "__main__":
    unittest.main()
