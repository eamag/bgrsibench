"""Unit tests for common.isolation: backend selection (fail closed), the unsafe passthrough,
describe() recording, and the run_dev/run_matrix CLI plumbing."""

from __future__ import annotations

import contextlib
import io
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

from common import isolation, sandbox
from common.isolation import (
    ContainerBackend,
    IsolationBackend,
    IsolationUnavailable,
    NoneBackend,
    SeatbeltBackend,
    select_backend,
)


def _no_seatbelt():
    """Pretend sandbox-exec is absent (e.g. Linux)."""
    return mock.patch.object(sandbox, "is_sandbox_available", return_value=False)


def _seatbelt():
    return mock.patch.object(sandbox, "is_sandbox_available", return_value=True)


def _container(flag: str | None = "1", marker: bool = True):
    """Pretend to be (or not to be) inside the container that container/run.sh starts."""
    env = {} if flag is None else {isolation.ENV_IN_CONTAINER: flag}
    markers = (Path(__file__),) if marker else (REPO_ROOT / "no-such-marker",)

    @contextlib.contextmanager
    def patch():
        with (
            mock.patch.dict(os.environ, env),
            mock.patch.object(isolation, "CONTAINER_MARKERS", markers),
        ):
            if flag is None:
                os.environ.pop(isolation.ENV_IN_CONTAINER, None)
            yield

    return patch()


class IsolationSelectionTests(unittest.TestCase):
    def setUp(self):
        isolation._warned_unsafe = False
        self._env = mock.patch.dict(os.environ, {}, clear=False)
        self._env.__enter__()
        self.addCleanup(self._env.__exit__, None, None, None)
        for var in (
            isolation.ENV_ISOLATION,
            isolation.ENV_UNSAFE,
            isolation.ENV_BOT_NO_SANDBOX,
            isolation.ENV_IN_CONTAINER,
        ):
            os.environ.pop(var, None)

    def test_explicit_seatbelt_when_available(self):
        with _seatbelt():
            backend = select_backend("seatbelt")
        self.assertIsInstance(backend, SeatbeltBackend)
        self.assertEqual(backend.name, "seatbelt")

    def test_explicit_seatbelt_unavailable_raises(self):
        with _no_seatbelt(), self.assertRaises(IsolationUnavailable) as ctx:
            select_backend("seatbelt")
        self.assertIn("sandbox-exec", str(ctx.exception))

    def test_auto_prefers_seatbelt(self):
        with _seatbelt(), _container():
            backend = select_backend()
        self.assertEqual(backend.name, "seatbelt")

    def test_auto_uses_container_only_inside_it(self):
        with _no_seatbelt(), _container():
            self.assertEqual(select_backend("auto").name, "container")

    def test_auto_fails_closed_and_prints_run_sh_command(self):
        with (
            _no_seatbelt(),
            _container(flag=None),
            self.assertRaises(IsolationUnavailable) as ctx,
        ):
            select_backend()
        msg = str(ctx.exception)
        self.assertIn(isolation.container_command(), msg)
        self.assertIn(f"sh {isolation.RUN_SH} python ", msg)
        self.assertIn("--unsafe-no-sandbox", msg)

    def test_auto_falls_back_to_unsafe_only_with_opt_in_and_no_sandbox(self):
        os.environ[isolation.ENV_UNSAFE] = "1"
        with _seatbelt():
            self.assertEqual(select_backend().name, "seatbelt")
        with _no_seatbelt(), _container():
            self.assertEqual(select_backend().name, "container")
        stderr = io.StringIO()
        with _no_seatbelt(), _container(flag=None):
            with contextlib.redirect_stderr(stderr):
                backend = select_backend()
            self.assertEqual(backend.name, "none")
            self.assertTrue(backend.describe()["unsafe"])
            self.assertIn("UNSAFE", stderr.getvalue())
            # an explicitly requested backend never degrades
            for name in ("seatbelt", "container"):
                with self.subTest(name=name), self.assertRaises(IsolationUnavailable):
                    select_backend(name)

    def test_container_needs_both_the_flag_and_the_marker(self):
        for flag, marker in ((None, True), ("0", True), ("1", False)):
            with (
                self.subTest(flag=flag, marker=marker),
                _no_seatbelt(),
                _container(flag=flag, marker=marker),
                self.assertRaises(IsolationUnavailable),
            ):
                select_backend("container")

    def test_container_command_is_relative_to_benchmark_dir(self):
        argv = [
            sys.executable,
            str(REPO_ROOT / "devrun" / "run_dev.py"),
            "--game",
            "a b",
        ]
        with mock.patch.object(sys, "orig_argv", argv):
            cmd = isolation.container_command()
        self.assertEqual(
            cmd, f"sh {isolation.RUN_SH} python devrun/run_dev.py --game 'a b'"
        )

    def test_env_var_selects_backend(self):
        os.environ[isolation.ENV_ISOLATION] = "seatbelt"
        with _seatbelt():
            self.assertEqual(select_backend().name, "seatbelt")

    def test_unknown_backend_raises(self):
        with self.assertRaises(IsolationUnavailable):
            select_backend("tmux")

    def test_requested_is_case_insensitive(self):
        with _seatbelt():
            self.assertEqual(select_backend("SeatBelt").name, "seatbelt")

    def test_none_requires_unsafe_opt_in(self):
        with self.assertRaises(IsolationUnavailable) as ctx:
            select_backend("none")
        self.assertIn("--unsafe-no-sandbox", str(ctx.exception))

    def test_none_with_allow_unsafe_warns_loudly(self):
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            backend = select_backend("none", allow_unsafe=True)
        self.assertIsInstance(backend, NoneBackend)
        self.assertIn("UNSAFE", stderr.getvalue())

    def test_none_with_env_opt_in(self):
        os.environ[isolation.ENV_UNSAFE] = "1"
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            backend = select_backend("none")
        self.assertIsInstance(backend, NoneBackend)
        self.assertIn("UNSAFE", stderr.getvalue())

    def test_unsafe_warning_printed_once_per_process(self):
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            select_backend("none", allow_unsafe=True)
            select_backend("none", allow_unsafe=True)
        self.assertEqual(stderr.getvalue().count("UNSAFE"), 1)

    def test_select_bot_backend_honors_bench_bot_no_sandbox(self):
        os.environ[isolation.ENV_BOT_NO_SANDBOX] = "1"
        stderr = io.StringIO()
        with _seatbelt(), contextlib.redirect_stderr(stderr):
            backend = isolation.select_bot_backend()
        self.assertEqual(backend.name, "none")
        self.assertTrue(backend.describe()["unsafe"])

    def test_select_bot_backend_fails_closed(self):
        with _no_seatbelt(), self.assertRaises(IsolationUnavailable):
            isolation.select_bot_backend()

    def test_describe_current_never_raises(self):
        with _no_seatbelt(), _container(flag=None):
            desc = isolation.describe_current()
        self.assertEqual(desc["backend"], "unavailable")
        self.assertTrue(desc["unsafe"])

    def test_describe_current_records_unsafe_bots(self):
        os.environ[isolation.ENV_BOT_NO_SANDBOX] = "1"
        with _seatbelt():
            desc = isolation.describe_current()
        self.assertTrue(desc["unsafe"])
        self.assertEqual(desc["backend"], "none")


class DescribeTests(unittest.TestCase):
    def test_none_backend_describe(self):
        with mock.patch("common.isolation.platform.system", return_value="Linux"):
            desc = NoneBackend().describe()
        self.assertEqual(desc["backend"], "none")
        self.assertTrue(desc["unsafe"])
        self.assertEqual(desc["platform"], "linux")

    def test_seatbelt_backend_describe(self):
        with mock.patch("common.isolation.platform.system", return_value="Darwin"):
            desc = SeatbeltBackend().describe()
        self.assertEqual(desc["backend"], "seatbelt")
        self.assertFalse(desc["unsafe"])
        self.assertEqual(desc["platform"], "darwin")
        self.assertIn("profile_sha256", desc)
        self.assertEqual(len(desc["profile_sha256"]), 64)

    def test_container_backend_describe(self):
        with (
            _container(),
            mock.patch("common.isolation.platform.system", return_value="Linux"),
        ):
            desc = ContainerBackend().describe()
        self.assertEqual(desc["backend"], "container")
        self.assertFalse(desc["unsafe"])
        self.assertEqual(desc["scope"], "whole-run")
        self.assertIs(desc["bot_isolation"], False)

    def test_container_backend_wraps_nothing(self):
        backend = ContainerBackend()
        cmd = ["python", "bot.py"]
        self.assertEqual(backend.wrap_agent_command(cmd, workspace=None), cmd)
        self.assertEqual(
            backend.wrap_bot_command(cmd, submission_dir=None, tmp_dir=None), cmd
        )
        self.assertEqual(backend.wrap_isolated_bot_command(cmd), cmd)
        self.assertEqual(backend.wrap_raw_profile_command(cmd, "(deny default)"), cmd)

    def test_none_backend_passthrough(self):
        backend = NoneBackend()
        cmd = ["python", "bot.py"]
        self.assertEqual(backend.wrap_agent_command(cmd, workspace=None), cmd)
        self.assertEqual(
            backend.wrap_bot_command(cmd, submission_dir=None, tmp_dir=None), cmd
        )
        self.assertEqual(backend.wrap_isolated_bot_command(cmd), cmd)
        self.assertEqual(backend.wrap_raw_profile_command(cmd, "(deny default)"), cmd)

    def test_base_raw_profile_wrap_fails_closed(self):
        with self.assertRaises(IsolationUnavailable):
            IsolationBackend.wrap_raw_profile_command(
                NoneBackend(), ["x"], "(deny default)"
            )


@unittest.skipUnless(sandbox.is_sandbox_available(), "sandbox-exec is not available")
class SeatbeltWrapTests(unittest.TestCase):
    def test_agent_wrap_matches_direct_sandbox_wrap(self):
        backend = SeatbeltBackend()
        ws = REPO_ROOT / "common"
        expected = sandbox.wrap_sandboxed_command(
            ["echo", "hi"],
            repo_root=REPO_ROOT,
            workspace=ws,
            readable_paths=[ws],
            writable_paths=[ws],
            allow_gpu=False,
        )
        got = backend.wrap_agent_command(
            ["echo", "hi"],
            workspace=ws,
            readable_paths=[ws],
            writable_paths=[ws],
            repo_root=REPO_ROOT,
            gpu=False,
        )
        self.assertEqual(got, expected)
        self.assertEqual(got[0], "sandbox-exec")


class RunDevCliTests(unittest.TestCase):
    def test_help_lists_isolation_flags(self):
        out = subprocess.run(
            [sys.executable, str(REPO_ROOT / "devrun" / "run_dev.py"), "--help"],
            capture_output=True,
            text=True,
            cwd=REPO_ROOT,
            check=False,
        )
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("--isolation", out.stdout)
        self.assertIn("--unsafe-no-sandbox", out.stdout)
        self.assertIn("--no-sandbox", out.stdout)

    def test_run_matrix_help_lists_isolation_flags(self):
        out = subprocess.run(
            [sys.executable, str(REPO_ROOT / "devrun" / "run_matrix.py"), "--help"],
            capture_output=True,
            text=True,
            cwd=REPO_ROOT,
            check=False,
        )
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("--isolation", out.stdout)
        self.assertIn("--unsafe-no-sandbox", out.stdout)


class RunShTests(unittest.TestCase):
    """container/run.sh against a fake runtime that records its argv."""

    def _run(self, args, extra_env=None, cwd=REPO_ROOT):
        with tempfile.TemporaryDirectory(dir=REPO_ROOT / "common") as tmp:
            log = Path(tmp) / "argv"
            fake = Path(tmp) / "docker"
            fake.write_text(
                "#!/bin/sh\n"
                'case "$1" in\n'
                "  image) echo sha256:abc ;;\n"
                "  info) case \"$3\" in *NCPU*) echo 4 ;; *) echo '[name=seccomp]' ;; esac ;;\n"
                f'  run) printf \'%s\\n\' "$@" > "{log}" ;;\n'
                "esac\n"
            )
            fake.chmod(0o755)
            env = {
                "PATH": os.environ["PATH"],
                "HOME": os.environ.get("HOME", "/nonexistent"),
                "BENCH_CONTAINER_RUNTIME": str(fake),
                **(extra_env or {}),
            }
            proc = subprocess.run(
                ["sh", str(isolation.RUN_SH), *args],
                capture_output=True,
                text=True,
                env=env,
                cwd=cwd,
                check=False,
            )
            argv = log.read_text().splitlines() if log.is_file() else []
            return proc, argv

    def test_hardening_limits_and_command(self):
        proc, argv = self._run(["python", "x.py", "a b", "$HOME"])
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(argv[-4:], ["python", "x.py", "a b", "$HOME"])
        for flag, value in (
            ("--cap-drop", "ALL"),
            ("--security-opt", "no-new-privileges"),
            ("--memory", "16g"),
            ("--memory-swap", "16g"),
            ("--cpus", "4"),  # clamped to what the daemon has
            ("--user", f"{os.getuid()}:{os.getgid()}"),
            ("-w", str(REPO_ROOT)),
        ):
            self.assertEqual(argv[argv.index(flag) + 1], value, flag)
        self.assertIn("--pids-limit", argv)
        self.assertIn("BENCH_IN_CONTAINER=1", argv)
        repo = str(REPO_ROOT.parent)
        mounts = [argv[i + 1] for i, a in enumerate(argv) if a == "-v"]
        self.assertIn(f"{repo}:{repo}", mounts)
        # nothing from outside, apart from /dev/null over .env files
        for mount in mounts:
            source, target = mount.split(":")[:2]
            self.assertTrue(target.startswith(repo), mount)
            self.assertTrue(source == target or source == "/dev/null", mount)
        self.assertNotIn("docker.sock", " ".join(argv))

    def test_keys_are_forwarded_by_name_only(self):
        proc, argv = self._run(
            ["true"],
            {
                "ANTHROPIC_API_KEY": "sk-secret-value",
                "BENCH_CONTAINER_ENV": "MY_EXTRA,UNSET_ONE",
                "MY_EXTRA": "extra-secret-value",
                "SSH_AUTH_SOCK": "/run/agent.sock",
            },
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        joined = "\n".join(argv)
        self.assertNotIn("secret-value", joined)
        self.assertNotIn("SSH_AUTH_SOCK", joined)
        self.assertNotIn("UNSET_ONE\n", joined)
        forwarded = [
            argv[i + 1]
            for i, a in enumerate(argv)
            if a == "-e" and "=" not in argv[i + 1]
        ]
        self.assertEqual(forwarded, ["ANTHROPIC_API_KEY", "MY_EXTRA"])
        self.assertIn("BENCH_CONTAINER_FORWARDED=ANTHROPIC_API_KEY MY_EXTRA", argv)

    def test_bad_extra_env_name_is_refused(self):
        proc, argv = self._run(["true"], {"BENCH_CONTAINER_ENV": "A=B"})
        self.assertNotEqual(proc.returncode, 0)
        self.assertEqual(argv, [])

    def test_repo_that_would_expose_home_is_refused(self):
        proc, argv = self._run(["true"], {"HOME": str(REPO_ROOT)})
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("home directory", proc.stderr)
        self.assertEqual(argv, [])


class RunMatrixForwardTests(unittest.TestCase):
    def _runner(self, **kwargs):
        from devrun.run_matrix import MatrixRunner

        defaults = {
            "agents": [{"tool": "fake", "model": "m"}],
            "games": ["pig"],
            "attempts": 1,
            "parallel": 1,
            "runs_dir": REPO_ROOT / "runs",
            "repo_root": REPO_ROOT,
            "python_bin": Path(sys.executable),
            "no_score": True,
        }
        defaults.update(kwargs)
        return MatrixRunner(**defaults)

    def test_isolation_args_default_empty(self):
        self.assertEqual(self._runner()._isolation_args(), [])

    def test_isolation_args_forwarded(self):
        runner = self._runner(unsafe_no_sandbox=True, isolation="seatbelt")
        self.assertEqual(
            runner._isolation_args(), ["--unsafe-no-sandbox", "--isolation", "seatbelt"]
        )

    def test_execute_task_forwards_flags_to_run_dev(self):
        from devrun.run_matrix import slugify_agent

        runner = self._runner(unsafe_no_sandbox=True, isolation="none")
        slug = slugify_agent("fake", "m")
        task = {
            "agent": {"tool": "fake", "model": "m"},
            "agent_slug": slug,
            "game": "pig",
            "attempt": 1,
            "workspace": runner.get_workspace(slug, "pig", 1),
        }
        captured = {}

        def fake_run(cmd, **kwargs):
            captured["cmd"] = cmd
            return subprocess.CompletedProcess(cmd, 1, "", "")

        with mock.patch("devrun.run_matrix.subprocess.run", side_effect=fake_run):
            runner.execute_task(task)
        cmd = captured["cmd"]
        self.assertIn("--unsafe-no-sandbox", cmd)
        self.assertEqual(cmd[cmd.index("--isolation") + 1], "none")
        self.assertNotIn("--no-sandbox", [a for a in cmd if a == "--no-sandbox"])


if __name__ == "__main__":
    unittest.main()
