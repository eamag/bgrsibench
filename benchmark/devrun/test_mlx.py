"""Unit tests for the local MLX route (mlx/<id>). Everything is mocked: no mlx_lm.server is ever started,
so these tests need no GPU, no model weights and no network."""

import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from devrun.run_dev import (
    MLX_BASE_URL,
    MLX_SERVED_ID,
    build_launch_cmd,
    load_mlx_models,
    mlx_command,
    pi_local_kind,
    pi_mlx_model,
    pi_model_ok,
    resolve_mlx_model_path,
    setup_pi_home,
    wait_for_mlx,
)

HF_MODEL = "mlx-community/gemma-4-12B-it-4bit"


def pop_mlx_env():
    # Call inside a patch.dict context: drop ambient MLX knobs so results are deterministic.
    for key in ("BENCH_MLX_CONFIG", "BENCH_MLX_ADAPTER_PATH", "BENCH_MLX_SERVER"):
        os.environ.pop(key, None)


def write_config(root: Path, models: dict) -> Path:
    path = root / "mlx_config.json"
    path.write_text(json.dumps(models) + "\n")
    return path


def meta(**overrides):
    base = {
        "hf_model": HF_MODEL,
        "name": "Gemma 4 12B 4-bit (MLX)",
        "contextWindow": 32768,
        "maxTokens": 4096,
        "adapter_path": None,
    }
    base.update(overrides)
    return base


class MlxModelParsingTests(unittest.TestCase):
    def test_pi_mlx_model_parsing(self):
        with patch.dict(os.environ):
            pop_mlx_env()
            self.assertEqual(
                pi_mlx_model("mlx/gemma-4-12b-it-4bit"), "gemma-4-12b-it-4bit"
            )
            self.assertEqual(
                pi_mlx_model("mlx/gemma-4-e4b-it-4bit"), "gemma-4-e4b-it-4bit"
            )
            # Effort suffix is stripped, as for every other pi model spec.
            self.assertEqual(
                pi_mlx_model("mlx/gemma-4-12b-it-4bit#high"), "gemma-4-12b-it-4bit"
            )
            self.assertIsNone(pi_mlx_model("mlx/gemma-4-99b-it-4bit"))
            self.assertIsNone(pi_mlx_model("litert/gemma-4-e2b-coreai-32k"))
            self.assertIsNone(pi_mlx_model("openrouter/baidu/ernie-5.5:free"))
            self.assertIsNone(pi_mlx_model("gemma-4-12b-it-4bit"))
            self.assertIsNone(pi_mlx_model(""))

    def test_pi_model_ok_and_local_kind(self):
        with patch.dict(os.environ):
            pop_mlx_env()
            self.assertTrue(pi_model_ok("mlx/gemma-4-12b-it-4bit"))
            self.assertTrue(pi_model_ok("mlx/gemma-4-e4b-it-4bit#xhigh"))
            self.assertTrue(pi_model_ok("litert/gemma-4-e2b-coreai-32k"))
            self.assertTrue(pi_model_ok("openrouter/baidu/ernie-5.5:free"))
            self.assertFalse(pi_model_ok("mlx/nope"))
            self.assertFalse(pi_model_ok("openrouter/baidu/ernie-5.5"))
            self.assertEqual(pi_local_kind("mlx/gemma-4-12b-it-4bit"), "mlx")
            self.assertEqual(pi_local_kind("litert/gemma-4-e2b-coreai-32k"), "litert")
            self.assertIsNone(pi_local_kind("openrouter/baidu/ernie-5.5:free"))


class LoadMlxModelsTests(unittest.TestCase):
    def test_default_catalog(self):
        with patch.dict(os.environ):
            pop_mlx_env()
            models = load_mlx_models()
        self.assertEqual(
            models["gemma-4-12b-it-4bit"],
            {
                "hf_model": "mlx-community/gemma-4-12B-it-4bit",
                "name": "Gemma 4 12B 4-bit (MLX)",
                "contextWindow": 32768,
                "maxTokens": 4096,
                "adapter_path": None,
            },
        )
        self.assertEqual(
            models["gemma-4-e4b-it-4bit"],
            {
                "hf_model": "mlx-community/gemma-4-E4B-it-4bit",
                "name": "Gemma 4 E4B 4-bit (MLX)",
                "contextWindow": 32768,
                "maxTokens": 4096,
                "adapter_path": None,
            },
        )

    def test_env_and_explicit_config_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = write_config(Path(tmp), {"custom-1": meta(name="Custom")})
            with patch.dict(os.environ, {"BENCH_MLX_CONFIG": str(config)}):
                self.assertEqual(sorted(load_mlx_models()), ["custom-1"])
            self.assertEqual(load_mlx_models(config)["custom-1"]["name"], "Custom")


class ResolveMlxModelPathTests(unittest.TestCase):
    def test_newest_snapshot_wins(self):
        with tempfile.TemporaryDirectory() as tmp:
            hub = Path(tmp)
            snaps = hub / "models--mlx-community--gemma-4-12B-it-4bit" / "snapshots"
            old, new = snaps / "aaa-old", snaps / "bbb-new"
            old.mkdir(parents=True)
            new.mkdir()
            (snaps / "a-file-not-a-dir").write_text("x")
            os.utime(old, (1_000_000, 1_000_000))
            os.utime(new, (2_000_000, 2_000_000))
            self.assertEqual(resolve_mlx_model_path(HF_MODEL, hub), str(new))

    def test_fallbacks(self):
        with tempfile.TemporaryDirectory() as tmp:
            hub = Path(tmp)  # empty cache: the hf id passes through untouched
            self.assertEqual(resolve_mlx_model_path(HF_MODEL, hub), HF_MODEL)
            self.assertEqual(
                resolve_mlx_model_path("mlx-community/nope-1bit", hub),
                "mlx-community/nope-1bit",
            )
            self.assertEqual(
                resolve_mlx_model_path("/some/local/path", hub), "/some/local/path"
            )
            self.assertEqual(resolve_mlx_model_path("local-dir", hub), "local-dir")


class MlxCommandTests(unittest.TestCase):
    def command(self, root: Path, models: dict, **kwargs):
        config = write_config(root, models)
        with patch.dict(os.environ):
            pop_mlx_env()
            extra = kwargs.pop("env", {})
            os.environ.update(extra)
            return mlx_command("test-model", 23456, config_path=config, **kwargs)

    def test_basic_argv_without_adapter(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cmd = self.command(
                root,
                {"test-model": meta(maxTokens=2048)},
                env={
                    "BENCH_MLX_SERVER": "/tmp/fake-mlx_lm.server",
                    "HUGGINGFACE_HUB_CACHE": str(root / "empty-hub"),
                },
            )
            self.assertEqual(
                cmd,
                [
                    "/tmp/fake-mlx_lm.server",
                    "--model",
                    HF_MODEL,
                    "--host",
                    "127.0.0.1",
                    "--port",
                    "23456",
                    "--max-tokens",
                    "2048",
                ],
            )

    def test_cached_snapshot_path_is_the_model_arg(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            hub = root / "hub"
            snap = (
                hub
                / "models--mlx-community--gemma-4-12B-it-4bit"
                / "snapshots"
                / "cafe1234"
            )
            snap.mkdir(parents=True)
            cmd = self.command(
                root,
                {"test-model": meta()},
                env={
                    "BENCH_MLX_SERVER": "/tmp/fake-mlx_lm.server",
                    "HUGGINGFACE_HUB_CACHE": str(hub),
                },
            )
            self.assertEqual(cmd[cmd.index("--model") + 1], str(snap))

    def test_adapter_precedence(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            env = {
                "BENCH_MLX_SERVER": "/tmp/fake-mlx_lm.server",
                "HUGGINGFACE_HUB_CACHE": str(root / "empty-hub"),
            }
            # Config adapter_path is used when neither arg nor env is set.
            cmd = self.command(
                root,
                {"test-model": meta(adapter_path="/cfg/adapter")},
                env=env,
            )
            self.assertEqual(cmd[cmd.index("--adapter-path") + 1], "/cfg/adapter")
            # Env beats config; explicit arg beats env.
            cmd = self.command(
                root,
                {"test-model": meta(adapter_path="/cfg/adapter")},
                env={**env, "BENCH_MLX_ADAPTER_PATH": "/env/adapter"},
            )
            self.assertEqual(cmd[cmd.index("--adapter-path") + 1], "/env/adapter")
            cmd = self.command(
                root,
                {"test-model": meta(adapter_path="/cfg/adapter")},
                env={**env, "BENCH_MLX_ADAPTER_PATH": "/env/adapter"},
                adapter_path="/explicit/adapter",
            )
            self.assertEqual(cmd[cmd.index("--adapter-path") + 1], "/explicit/adapter")
            # No adapter anywhere: flag absent.
            cmd = self.command(root, {"test-model": meta()}, env=env)
            self.assertNotIn("--adapter-path", cmd)

    def test_unknown_model_id_raises(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = write_config(Path(tmp), {"known": meta()})
            with patch.dict(os.environ):
                pop_mlx_env()
                with self.assertRaises(ValueError):
                    mlx_command("nope", 1234, config_path=config)


class WaitForMlxTests(unittest.TestCase):
    def test_readiness_wait_samples_startup_on_every_poll(self):
        proc = Mock()
        proc.poll.return_value = None
        polls = []
        with (
            patch(
                "devrun.run_dev.mlx_server_models",
                side_effect=[None, [HF_MODEL]],
            ),
            patch("devrun.run_dev.time.sleep"),
        ):
            listed = wait_for_mlx(
                proc, "http://127.0.0.1:1234/v1", on_poll=lambda: polls.append(1)
            )
        self.assertEqual(listed, [HF_MODEL])
        self.assertEqual(len(polls), 2)

    def test_early_exit_when_the_server_dies(self):
        proc = Mock()
        proc.poll.return_value = 1
        polls = []
        with (
            patch("devrun.run_dev.mlx_server_models", return_value=None),
            patch("devrun.run_dev.time.sleep"),
        ):
            listed = wait_for_mlx(
                proc,
                "http://127.0.0.1:1234/v1",
                on_poll=lambda: polls.append(1),
            )
        self.assertIsNone(listed)
        self.assertEqual(len(polls), 1)


class SetupPiHomeMlxTests(unittest.TestCase):
    def make_home(self, root: Path) -> Path:
        home = root / "home"
        (home / ".pi" / "agent").mkdir(parents=True)
        tool_home = root / "tool"
        tool_home.mkdir()
        return home, tool_home

    def test_pi_home_for_mlx_model(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ):
            pop_mlx_env()
            home, tool_home = self.make_home(Path(tmp))
            url = "http://127.0.0.1:23457/v1"
            with patch("devrun.run_dev.Path.home", return_value=home):
                # mlx_base_url is the 4th parameter; the 3rd stays litert's (positional compat).
                setup_pi_home(tool_home, "mlx/gemma-4-12b-it-4bit", None, url)
            models = json.loads((tool_home / "models.json").read_text())
            settings = json.loads((tool_home / "settings.json").read_text())
            provider = models["providers"]["mlx"]
            self.assertEqual(provider["baseUrl"], url)
            self.assertEqual(provider["api"], "openai-completions")
            self.assertEqual(provider["apiKey"], "local-mlx")
            self.assertEqual(len(provider["models"]), 1)
            entry = provider["models"][0]
            self.assertEqual(entry["id"], MLX_SERVED_ID)
            self.assertEqual(entry["name"], "Gemma 4 12B 4-bit (MLX)")
            self.assertEqual(entry["contextWindow"], 32768)
            self.assertEqual(entry["maxTokens"], 4096)
            self.assertEqual(
                entry["cost"],
                {"input": 0, "output": 0, "cacheRead": 0, "cacheWrite": 0},
            )
            self.assertEqual(settings["defaultProvider"], "mlx")
            self.assertEqual(settings["defaultModel"], MLX_SERVED_ID)
            # No OpenRouter login is copied for a local run.
            self.assertEqual((tool_home / "auth.json").read_text(), "{}\n")

    def test_pi_home_for_mlx_model_with_effort_and_default_url(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ):
            pop_mlx_env()
            home, tool_home = self.make_home(Path(tmp))
            with patch("devrun.run_dev.Path.home", return_value=home):
                setup_pi_home(tool_home, "mlx/gemma-4-e4b-it-4bit#high")
            models = json.loads((tool_home / "models.json").read_text())
            settings = json.loads((tool_home / "settings.json").read_text())
            self.assertEqual(models["providers"]["mlx"]["baseUrl"], MLX_BASE_URL)
            self.assertEqual(
                models["providers"]["mlx"]["models"][0]["name"],
                "Gemma 4 E4B 4-bit (MLX)",
            )
            self.assertEqual(settings["defaultModel"], MLX_SERVED_ID)


class LaunchCmdTests(unittest.TestCase):
    def test_pi_launch_cmd_points_at_the_served_alias(self):
        with patch.dict(os.environ):
            pop_mlx_env()
            cmd = build_launch_cmd("pi", "mlx/gemma-4-12b-it-4bit#high", 60)
            self.assertEqual(cmd[cmd.index("--model") + 1], f"mlx/{MLX_SERVED_ID}")
            self.assertEqual(cmd[cmd.index("--thinking") + 1], "high")


class DryRunTests(unittest.TestCase):
    def test_run_dev_dry_run_starts_no_server(self):
        from devrun.run_dev import main as run_dev_main

        argv = [
            "run_dev.py",
            "--tool",
            "pi",
            "--model",
            "mlx/gemma-4-12b-it-4bit",
            "--game",
            "backgammon",
            "--attempt",
            "1",
            "--dry-run",
        ]
        out = io.StringIO()
        with (
            patch.dict(os.environ),
            patch.object(sys, "argv", argv),
            patch(
                "devrun.run_dev.subprocess.Popen",
                side_effect=AssertionError("dry-run must not spawn a server"),
            ),
            contextlib.redirect_stdout(out),
        ):
            pop_mlx_env()
            rc = run_dev_main()
        self.assertEqual(rc, 0)
        self.assertIn(f"--model mlx/{MLX_SERVED_ID}", out.getvalue())


if __name__ == "__main__":
    unittest.main()
