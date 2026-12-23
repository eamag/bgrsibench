import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from common.resources import ResourceCaps
from devrun.run_dev import (
    litert_command,
    litert_ephemeral_endpoint,
    resolve_run_token_cap,
    setup_pi_home,
    wait_for_litert,
)


class LocalRouteTests(unittest.TestCase):
    def test_new_runs_default_to_resources_and_ignore_config_allowance(self):
        cfg = {"token_cap_input_equiv": 6_000_000, "token_cap_usd": 0.5}
        self.assertEqual(
            resolve_run_token_cap(None, cfg, "model", {}),
            (None, None, "resources"),
        )
        self.assertEqual(
            resolve_run_token_cap("0.25", cfg, "model", {}),
            (0.25, None, "cli_usd"),
        )
        self.assertEqual(
            resolve_run_token_cap("none", cfg, "model", {}),
            (None, None, "cli_usd"),
        )

    def test_litert_command_comes_from_environment(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = Path(tmp) / "config.json"
            config.write_text("{}\n")
            with patch.dict(
                os.environ,
                {
                    "BENCH_LITERT_LM": "/tmp/litert-lm",
                    "BENCH_LITERT_CONFIG": str(config),
                },
            ):
                self.assertEqual(litert_command(), ("/tmp/litert-lm", config))

    def test_ephemeral_endpoint_is_localhost_with_a_port(self):
        url, port = litert_ephemeral_endpoint()
        self.assertGreater(port, 0)
        self.assertEqual(url, f"http://127.0.0.1:{port}/v1")

    def test_readiness_wait_samples_startup_on_every_poll(self):
        proc = Mock()
        proc.poll.return_value = None
        polls = []
        with (
            patch(
                "devrun.run_dev.litert_server_models",
                side_effect=[None, ["gemma-4-e2b-coreai-32k"]],
            ),
            patch("devrun.run_dev.time.sleep"),
        ):
            listed = wait_for_litert(
                proc, "http://127.0.0.1:1234/v1", on_poll=lambda: polls.append(1)
            )
        self.assertEqual(listed, ["gemma-4-e2b-coreai-32k"])
        self.assertEqual(len(polls), 2)

    def test_pi_home_uses_the_runs_owned_endpoint(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            home = root / "home"
            (home / ".pi" / "agent").mkdir(parents=True)
            tool_home = root / "tool"
            tool_home.mkdir()
            url = "http://127.0.0.1:23456/v1"
            with patch("devrun.run_dev.Path.home", return_value=home):
                setup_pi_home(tool_home, "litert/gemma-4-e2b-coreai-32k", url)
            models = json.loads((tool_home / "models.json").read_text())
            settings = json.loads((tool_home / "settings.json").read_text())
            self.assertEqual(models["providers"]["litert"]["baseUrl"], url)
            self.assertEqual(settings["defaultProvider"], "litert")
            self.assertEqual(settings["defaultModel"], "gemma-4-e2b-coreai-32k")
            self.assertEqual((tool_home / "auth.json").read_text(), "{}\n")


class ResourceCapsTests(unittest.TestCase):
    def test_model_server_is_a_member_with_separate_memory_peak(self):
        model = SimpleNamespace(pid=101, start=11, role="model_server", cli=False)
        server = SimpleNamespace(pid=102, start=12, role="server", cli=False)
        caps = ResourceCaps(None, None, Path("unused.log"))
        caps.set_members(iter([model, server]))
        self.assertEqual(caps.members[(101, 11)], "m")
        self.assertEqual(caps.members[(102, 12)], "s")
        self.assertEqual(caps.roles[(101, 11)], "model_server")

        caps.t_prev = 100.0
        caps.prev = {(101, 11): 0.0, (102, 12): 0.0}
        caps.done = Mock()
        caps.done.wait.return_value = True

        def usage(pid):
            if pid == 101:
                return 0.25, 2 * 2**30, 11
            return 0.25, 2**30, 12

        with (
            patch("common.resources.time.monotonic", return_value=100.25),
            patch("common.resources.proc_usage", side_effect=usage),
        ):
            caps._tick()
        self.assertEqual(caps.peak_mem_gb_by_role["model_server"], 2.0)
        self.assertEqual(caps.peak_mem_gb_by_role["server"], 1.0)
        self.assertEqual(caps.peak_mem_gb, 3.0)


if __name__ == "__main__":
    unittest.main()
