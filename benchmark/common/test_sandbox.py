"""Regression tests for common.sandbox isolation, GPU/Metal support, and GPU blocking."""

from __future__ import annotations

import os
import shutil
import socket
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from common.sandbox import (
    build_bot_profile,
    build_sandbox_profile,
    is_sandbox_available,
    wrap_isolated_bot_command,
    wrap_sandboxed_command,
)

# Fixtures stay outside shared temp locations, which sandbox profiles deny.
_FIXTURE_PARENT = Path(__file__).resolve().parents[1] / "runs" / "_sandbox_test"
_TEST_ENV = {"PATH": "/usr/bin:/bin", "LC_ALL": "C"}


@unittest.skipUnless(is_sandbox_available(), "sandbox-exec is not available")
class SeatbeltSandboxTests(unittest.TestCase):
    def setUp(self) -> None:
        _FIXTURE_PARENT.mkdir(parents=True, exist_ok=True)
        tmp = tempfile.TemporaryDirectory(
            prefix=".tmp_sandbox_test_", dir=_FIXTURE_PARENT
        )
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.repo = self.base / "repo"
        self.ws = self.repo / "workspace"
        self.sibling = self.repo / "sibling"
        self.readable_dir = self.repo / "readable"

        self.ws.mkdir(parents=True)
        self.sibling.mkdir()
        self.readable_dir.mkdir()

        self.ws_file = self._make_file(self.ws / "owned.txt", "workspace-data")
        self.ws_denied = self._make_file(
            self.ws / "secret.txt", "denied-workspace-data"
        )
        self.sibling_file = self._make_file(self.sibling / "secret.txt", "sibling-data")
        self.readable_keep = self._make_file(
            self.readable_dir / "keep.txt", "keep-data"
        )
        self.readable_denied = self._make_file(
            self.readable_dir / "denied.txt", "denied-readable-data"
        )
        self.protected_dir = self.base / "toolchain"
        self.protected_dir.mkdir()
        self.protected_file = self._make_file(
            self.protected_dir / "config.txt", "protected-data"
        )

        self.own_dir = self.repo / "own_bot"
        self.own_submission = self._make_file(self.own_dir / "bot.py", "OWN")
        self.opp_dir = self.base / "opponent_bot"
        self.opp_submission = self._make_file(self.opp_dir / "bot.py", "OPPONENT")
        self.own_tmp = self.base / "tmp" / "bot_a"
        self.own_tmp.mkdir(parents=True)
        self.opp_tmp = self.base / "tmp" / "bot_b"
        self.opp_tmp.mkdir()
        self.opp_tmp_file = self._make_file(self.opp_tmp / "state.txt", "OPPONENT_TMP")

    @staticmethod
    def _make_file(path: Path, text: str) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def _run(self, wrapped: list[str]) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            wrapped,
            cwd=self.base,
            env=_TEST_ENV,
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )

    def _run_env(
        self, wrapped: list[str], env: dict[str, str]
    ) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            wrapped,
            cwd=self.ws,
            env=env,
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )

    @staticmethod
    def _write_cmd(path: Path, text: str = "written") -> list[str]:
        return ["/bin/sh", "-c", 'printf "%s" "$2" > "$1"', "sh", str(path), text]

    def _normal(self, cmd: list[str], **kwargs) -> list[str]:
        return wrap_sandboxed_command(
            cmd, repo_root=self.repo, workspace=self.ws, **kwargs
        )

    def _assert_bot_isolated(self, wrap) -> None:
        read_own = self._run(wrap(["/bin/cat", str(self.own_submission)]))
        self.assertEqual(read_own.returncode, 0, read_own.stderr)
        self.assertEqual(read_own.stdout, "OWN")

        own_out = self.own_tmp / "out.txt"
        write_own = self._run(wrap(self._write_cmd(own_out)))
        self.assertEqual(write_own.returncode, 0, write_own.stderr)
        self.assertEqual(own_out.read_text(encoding="utf-8"), "written")

        write_devnull = self._run(wrap(self._write_cmd(Path("/dev/null"))))
        self.assertEqual(write_devnull.returncode, 0, write_devnull.stderr)

        outside_out = self.base / "outside.txt"
        write_outside = self._run(wrap(self._write_cmd(outside_out)))
        self.assertNotEqual(write_outside.returncode, 0)
        self.assertFalse(outside_out.exists())

        write_opp_tmp = self._run(wrap(self._write_cmd(self.opp_tmp / "x.txt")))
        self.assertNotEqual(write_opp_tmp.returncode, 0)
        self.assertFalse((self.opp_tmp / "x.txt").exists())

        read_opp = self._run(wrap(["/bin/cat", str(self.opp_submission)]))
        self.assertNotEqual(read_opp.returncode, 0)

        read_opp_tmp = self._run(wrap(["/bin/cat", str(self.opp_tmp_file)]))
        self.assertNotEqual(read_opp_tmp.returncode, 0)

    def test_workspace_read_write_and_repo_sibling_isolation(self) -> None:
        read_ws = self._run(self._normal(["/bin/cat", str(self.ws_file)]))
        self.assertEqual(read_ws.returncode, 0, read_ws.stderr)
        self.assertEqual(read_ws.stdout, "workspace-data")

        ws_new = self.ws / "new.txt"
        write_ws = self._run(self._normal(self._write_cmd(ws_new)))
        self.assertEqual(write_ws.returncode, 0, write_ws.stderr)
        self.assertEqual(ws_new.read_text(encoding="utf-8"), "written")

        read_sibling = self._run(self._normal(["/bin/cat", str(self.sibling_file)]))
        self.assertNotEqual(read_sibling.returncode, 0)

        sibling_new = self.sibling / "new.txt"
        write_sibling = self._run(self._normal(self._write_cmd(sibling_new)))
        self.assertNotEqual(write_sibling.returncode, 0)
        self.assertFalse(sibling_new.exists())

    def test_nested_checkout_cannot_read_parent_research(self) -> None:
        if not self.repo.is_relative_to(Path.home().resolve()):
            self.skipTest("Fixture is outside the home project tree")
        research = self._make_file(self.base / "private" / "data.txt", "private")
        self.assertNotEqual(
            self._run(self._normal(["/bin/cat", str(research)])).returncode, 0
        )
        self.assertNotEqual(
            self._run(self._normal(self._write_cmd(research))).returncode, 0
        )

    def test_listed_sibling_is_readable_but_not_writable(self) -> None:
        read_sibling = self._run(
            self._normal(
                ["/bin/cat", str(self.sibling_file)], readable_paths=[self.sibling]
            )
        )
        self.assertEqual(read_sibling.returncode, 0, read_sibling.stderr)
        self.assertEqual(read_sibling.stdout, "sibling-data")

        sibling_new = self.sibling / "new.txt"
        write_sibling = self._run(
            self._normal(self._write_cmd(sibling_new), readable_paths=[self.sibling])
        )
        self.assertNotEqual(write_sibling.returncode, 0)
        self.assertFalse(sibling_new.exists())

    def test_write_protected_path_is_readable_but_not_writable(self) -> None:
        read_protected = self._run(
            self._normal(
                ["/bin/cat", str(self.protected_file)],
                readable_paths=[self.protected_dir],
                write_protected_paths=[self.protected_dir],
            )
        )
        self.assertEqual(read_protected.returncode, 0, read_protected.stderr)
        self.assertEqual(read_protected.stdout, "protected-data")

        protected_new = self.protected_dir / "new.txt"
        write_protected = self._run(
            self._normal(
                self._write_cmd(protected_new),
                readable_paths=[self.protected_dir],
                write_protected_paths=[self.protected_dir],
            )
        )
        self.assertNotEqual(write_protected.returncode, 0)
        self.assertFalse(protected_new.exists())

    def test_deny_read_wins_under_workspace_parent(self) -> None:
        denied = self._run(
            self._normal(
                ["/bin/cat", str(self.ws_denied)],
                deny_read_paths=[self.ws_denied],
            )
        )
        self.assertNotEqual(
            denied.returncode, 0, "deny_read_paths lost to workspace allow"
        )

    def test_deny_read_wins_under_explicit_readable_parent(self) -> None:
        denied = self._run(
            self._normal(
                ["/bin/cat", str(self.readable_denied)],
                readable_paths=[self.readable_dir],
                deny_read_paths=[self.readable_denied],
            )
        )
        self.assertNotEqual(
            denied.returncode, 0, "deny_read_paths lost to readable allow"
        )

        kept = self._run(
            self._normal(
                ["/bin/cat", str(self.readable_keep)],
                readable_paths=[self.readable_dir],
                deny_read_paths=[self.readable_denied],
            )
        )
        self.assertEqual(kept.returncode, 0, kept.stderr)
        self.assertEqual(kept.stdout, "keep-data")

    def test_isolated_bot_private_tmp_and_opponent_isolation(self) -> None:
        def wrap(cmd: list[str]) -> list[str]:
            return wrap_isolated_bot_command(
                cmd,
                repo_root=self.repo,
                readable_paths=[self.own_dir],
                listable_dirs=None,
                tmp_dir=self.own_tmp,
                denied_read_paths=[self.opp_dir, self.opp_tmp],
            )

        self._assert_bot_isolated(wrap)

    def test_native_bot_private_tmp_and_opponent_isolation(self) -> None:
        def wrap(cmd: list[str]) -> list[str]:
            profile = build_bot_profile(
                repo_root=self.repo,
                readable_paths=[self.own_dir],
                listable_dirs=None,
                deny_read_paths=[self.opp_dir, self.opp_tmp],
                tmp_dir=self.own_tmp,
            )
            return ["sandbox-exec", "-p", profile] + cmd

        self._assert_bot_isolated(wrap)

    def test_metal_mps_compute_runs_cleanly_in_workspace_and_bot_sandbox(self) -> None:
        try:
            import torch
        except ImportError as e:
            self.skipTest(f"torch not installed: {e}")
        if not torch.backends.mps.is_available():
            self.skipTest("torch MPS is not available")
        script = self.ws / "mps_check.py"
        script.write_text(
            "import torch\n"
            "assert torch.backends.mps.is_available()\n"
            "x = torch.randn(2, 3, 32, 32, device='mps', requires_grad=True)\n"
            "conv = torch.nn.Conv2d(3, 8, 3, padding=1).to('mps')\n"
            "loss = conv(x).square().mean()\n"
            "loss.backward()\n"
            "torch.mps.synchronize()\n"
            "print('MPS_OK', tuple(x.grad.shape))\n",
            encoding="utf-8",
        )
        env = {
            "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
            "HOME": os.environ.get("HOME", str(Path.home())),
            "TMPDIR": str(self.ws) + "/",
            "LC_ALL": "C",
        }
        venv_root = Path(sys.executable).absolute().parent.parent

        # Workspace profile with allow_gpu=True
        wrapped = wrap_sandboxed_command(
            [sys.executable, str(script)],
            repo_root=self.repo,
            workspace=self.ws,
            readable_paths=[venv_root],
            allow_gpu=True,
        )
        res = self._run_env(wrapped, env)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertIn("MPS_OK", res.stdout)
        self.assertNotIn("Error creating directory", res.stderr)

        # Strict bot profile (global file-write* denied) with allow_gpu=True must also run cleanly
        bot_wrapped = wrap_isolated_bot_command(
            [sys.executable, str(script)],
            repo_root=self.repo,
            readable_paths=[self.ws, venv_root],
            listable_dirs=None,
            tmp_dir=self.own_tmp,
            allow_gpu=True,
        )
        res_bot = self._run_env(bot_wrapped, env)
        self.assertEqual(res_bot.returncode, 0, res_bot.stdout + res_bot.stderr)
        self.assertIn("MPS_OK", res_bot.stdout)
        self.assertNotIn("Error creating directory", res_bot.stderr)

    def test_allow_gpu_false_blocks_metal_mps(self) -> None:
        try:
            import torch
        except ImportError as e:
            self.skipTest(f"torch not installed: {e}")
        if not torch.backends.mps.is_available():
            self.skipTest("torch MPS is not available")
        script = self.ws / "mps_deny_check.py"
        script.write_text(
            "import torch\nprint('MPS_AVAIL', torch.backends.mps.is_available())\n",
            encoding="utf-8",
        )
        env = {
            "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
            "HOME": os.environ.get("HOME", str(Path.home())),
            "TMPDIR": str(self.ws) + "/",
            "LC_ALL": "C",
        }
        venv_root = Path(sys.executable).absolute().parent.parent
        wrapped = wrap_sandboxed_command(
            [sys.executable, str(script)],
            repo_root=self.repo,
            workspace=self.ws,
            readable_paths=[venv_root],
            allow_gpu=False,
        )
        res = self._run_env(wrapped, env)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertIn("MPS_AVAIL False", res.stdout)


class ProfileTextTests(unittest.TestCase):
    """Checks on the generated text (no sandbox-exec needed)."""

    def setUp(self) -> None:
        self.repo = _FIXTURE_PARENT / "text_repo"
        self.ws = self.repo / "ws"
        self.home = Path.home().resolve()

    def test_writes_and_home_reads_are_default_deny(self) -> None:
        profile = build_sandbox_profile(repo_root=self.repo, workspace=self.ws)
        lines = profile.splitlines()
        self.assertLess(
            lines.index("(deny file-write*)"),
            lines.index(f'(allow file-write* (subpath "{self.ws}"))'),
        )
        self.assertLess(
            lines.index(f'(deny file-read* (subpath "{self.home}"))'),
            lines.index(f'(allow file-read* (subpath "{self.ws}"))'),
        )
        for name in (".claude", ".ssh", ".aws"):
            self.assertNotIn(f'(allow file-read* (subpath "{self.home / name}', profile)

    def test_writable_path_outside_repo_is_allowed(self) -> None:
        outside = self.home / "elsewhere"
        profile = build_sandbox_profile(
            repo_root=self.repo, workspace=self.ws, writable_paths=[outside]
        )
        self.assertIn(f'(allow file-write* (subpath "{outside}"))', profile)

    def test_secret_denies_follow_every_allow(self) -> None:
        profile = build_sandbox_profile(
            repo_root=self.repo, readable_paths=[self.home / ".config"]
        )
        key_dir = self.home / ".config" / "boardgamersibench"
        self.assertGreater(
            profile.index(f'(deny file-read* (subpath "{key_dir}"))'),
            profile.rindex("(allow file-read* "),
        )

    def test_agent_only_rules(self) -> None:
        agent = wrap_sandboxed_command(["true"], repo_root=self.repo, workspace=self.ws)
        referee = wrap_sandboxed_command(["true"], repo_root=self.repo)
        self.assertIn("(deny network-outbound (remote unix-socket))", agent[2])
        self.assertEqual(agent[3], "/usr/bin/env")
        self.assertNotIn("unix-socket", referee[2])
        self.assertEqual(referee[3:], ["true"])

    def test_bot_profile_denies_network_and_process_info(self) -> None:
        profile = build_bot_profile(repo_root=self.repo, tmp_dir=self.ws)
        for rule in ("(deny network*)", "(deny process-info*)", "(deny lsopen)"):
            self.assertIn(rule, profile)
        self.assertNotIn(".gitconfig", profile)

    def test_only_the_agent_has_network(self) -> None:
        referee = build_sandbox_profile(repo_root=self.repo)
        agent = wrap_sandboxed_command(["true"], repo_root=self.repo, workspace=self.ws)
        self.assertIn("(deny network*)", referee)
        self.assertNotIn("(deny network*)", agent[2])

    def test_keychain_is_writable_only_for_keychain_clis(self) -> None:
        keychains = f'(allow file-write* (subpath "{self.home}/Library/Keychains"))'
        for program, expected in (("claude", True), ("codex", False), ("sh", False)):
            wrapped = wrap_sandboxed_command(
                [program], repo_root=self.repo, workspace=self.ws
            )
            self.assertEqual(keychains in wrapped[2], expected, program)


@unittest.skipUnless(is_sandbox_available(), "sandbox-exec is not available")
class AgentProfileRunTests(unittest.TestCase):
    """Real sandbox-exec runs of the agent profile, with directories under $HOME outside the checkout."""

    def setUp(self) -> None:
        _FIXTURE_PARENT.mkdir(parents=True, exist_ok=True)
        inside = tempfile.TemporaryDirectory(prefix="agent_", dir=_FIXTURE_PARENT)
        self.addCleanup(inside.cleanup)
        outside = tempfile.TemporaryDirectory(
            prefix=".bench_sandbox_test_", dir=Path.home()
        )
        self.addCleanup(outside.cleanup)
        self.repo = Path(inside.name).resolve() / "repo"
        self.ws = self.repo / "ws"
        (self.ws / ".tmp").mkdir(parents=True)
        self.outside = Path(outside.name).resolve()
        self.sentinel = self.outside / "sentinel.txt"
        self.sentinel.write_text("SECRET", encoding="utf-8")
        self.env = {
            "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
            "HOME": str(Path.home()),
            "TMPDIR": str(self.ws / ".tmp") + "/",
            "LC_ALL": "C",
            "CARGO_NET_OFFLINE": "true",
        }

    def _agent(self, cmd: list[str], **kwargs) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            wrap_sandboxed_command(
                cmd, repo_root=self.repo, workspace=self.ws, **kwargs
            ),
            cwd=self.ws,
            env=self.env,
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )

    def _sh(self, script: str, **kwargs) -> subprocess.CompletedProcess[str]:
        return self._agent(["/bin/sh", "-c", script], **kwargs)

    def assertOk(self, res: subprocess.CompletedProcess[str]) -> None:
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)

    def assertDenied(self, res: subprocess.CompletedProcess[str]) -> None:
        self.assertNotEqual(res.returncode, 0, res.stdout)
        self.assertIn("Operation not permitted", res.stdout + res.stderr)

    def test_writes(self) -> None:
        self.assertOk(self._sh("echo x > owned && echo x > /dev/null"))
        self.assertDenied(self._sh(f"echo x > '{self.outside}/new'"))
        self.assertFalse((self.outside / "new").exists())
        self.assertOk(
            self._sh(f"echo x > '{self.outside}/new'", writable_paths=[self.outside])
        )
        self.assertEqual((self.outside / "new").read_text(), "x\n")

    def test_writes_outside_home_are_denied(self) -> None:
        shared = Path("/Users/Shared")
        if not os.access(shared, os.W_OK):
            self.skipTest("/Users/Shared is not writable")
        target = shared / f"bench_sandbox_test_{os.getpid()}"
        self.assertDenied(self._sh(f"echo x > '{target}'"))
        self.assertFalse(target.exists())

    def test_home_reads(self) -> None:
        self.assertDenied(self._agent(["/bin/cat", str(self.sentinel)]))
        self.assertDenied(self._agent(["/bin/ls", str(Path.home())]))
        self.assertOk(
            self._agent(["/bin/cat", str(self.sentinel)], readable_paths=[self.outside])
        )

    def test_symlink_and_hardlink_do_not_open_closed_files(self) -> None:
        self.assertDenied(self._sh(f"ln -s '{self.sentinel}' s && cat s"))
        self.assertDenied(self._sh(f"ln '{self.sentinel}' h && cat h"))
        self.assertFalse((self.ws / "h").exists())

    def test_python(self) -> None:
        for exe in ("python3", sys.executable):
            res = self._agent(
                [exe, "-c", "import json, os, sqlite3, ssl; print(os.getcwd())"]
            )
            self.assertOk(res)
            self.assertEqual(res.stdout.strip(), str(self.ws))

    def test_cargo_offline_build(self) -> None:
        if not shutil.which("cargo"):
            self.skipTest("cargo not installed")
        self.assertOk(self._agent(["cargo", "--version"]))
        (self.ws / "crate" / "src").mkdir(parents=True)
        (self.ws / "crate" / "Cargo.toml").write_text(
            '[package]\nname = "tiny"\nversion = "0.1.0"\nedition = "2021"\n[workspace]\n'
        )
        (self.ws / "crate" / "src" / "main.rs").write_text(
            'fn main() { println!("BUILT"); }\n'
        )
        res = self._sh("cd crate && cargo build --offline -q && ./target/debug/tiny")
        self.assertOk(res)
        self.assertIn("BUILT", res.stdout)

    def test_node(self) -> None:
        if not shutil.which("node"):
            self.skipTest("node not installed")
        self.assertOk(self._agent(["node", "--version"]))
        (self.ws / "m.js").write_text(
            "console.log(require('path').basename(__dirname))"
        )
        res = self._agent(["node", "m.js"])
        self.assertOk(res)
        self.assertEqual(res.stdout.strip(), "ws")

    def test_bun(self) -> None:
        if not shutil.which("bun"):
            self.skipTest("bun not installed")
        (self.ws / "m.ts").write_text("console.log('BUN_OK')")
        res = self._agent(["bun", "run", "m.ts"])
        self.assertOk(res)
        self.assertIn("BUN_OK", res.stdout)

    def test_git(self) -> None:
        res = self._sh(
            "git init -q . && git add -A . && "
            "git -c user.name=t -c user.email=t@t commit -q --allow-empty -m m && git status --short"
        )
        self.assertOk(res)

    def test_uv_venv_in_workspace(self) -> None:
        if not shutil.which("uv"):
            self.skipTest("uv not installed")
        self.assertOk(
            self._sh(
                f"uv venv -q --offline -p '{sys.executable}' v && v/bin/python -c 'print(1)'"
            )
        )

    def _unix_server(self, directory: Path) -> socket.socket:
        server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.addCleanup(server.close)
        previous = os.getcwd()
        os.chdir(directory)  # AF_UNIX paths are limited to 103 bytes
        try:
            server.bind("s.sock")
        finally:
            os.chdir(previous)
        server.listen(1)
        return server

    def test_unix_sockets_only_in_writable_paths(self) -> None:
        self._unix_server(self.ws)
        self._unix_server(self.outside)
        code = (
            "import os,socket,sys\n"
            "os.chdir(sys.argv[1])\n"
            "socket.socket(socket.AF_UNIX).connect('s.sock')\n"
        )
        connect = [sys.executable, "-c", code]
        self.assertOk(self._agent([*connect, str(self.ws)]))
        self.assertDenied(
            self._agent([*connect, str(self.outside)], readable_paths=[self.outside])
        )

    def test_listable_dir_does_not_override_deny_read(self) -> None:
        listed = self.repo / "listed"
        listed.mkdir()
        res = self._agent(
            ["/bin/ls", str(listed)], listable_dirs=[listed], deny_read_paths=[listed]
        )
        self.assertDenied(res)

    def test_precedence(self) -> None:
        """The assumption the profile order rests on."""

        def cat(rules: str) -> int:
            return subprocess.run(
                [
                    "sandbox-exec",
                    "-p",
                    f"(version 1)(allow default){rules}",
                    "/bin/cat",
                    str(self.sentinel),
                ],
                capture_output=True,
                timeout=15,
                check=False,
            ).returncode

        f = f'(subpath "{self.outside}")'
        self.assertEqual(cat(f"(deny file-read* {f})(allow file-read* {f})"), 0)
        self.assertNotEqual(cat(f"(allow file-read* {f})(deny file-read* {f})"), 0)
        self.assertEqual(cat(f"(allow file-read-data {f})(deny file-read* {f})"), 0)
        self.assertNotEqual(cat(f"(deny file-read-data {f})(allow file-read* {f})"), 0)

    def test_bot_cannot_write_connect_or_inspect(self) -> None:
        tmp = self.ws / "bot_tmp"
        tmp.mkdir()
        server = socket.create_server(("127.0.0.1", 0))
        self.addCleanup(server.close)
        port = server.getsockname()[1]

        def bot(cmd: list[str]) -> subprocess.CompletedProcess[str]:
            return subprocess.run(
                wrap_isolated_bot_command(
                    cmd,
                    repo_root=self.repo,
                    readable_paths=[self.ws],
                    listable_dirs=None,
                    tmp_dir=tmp,
                ),
                cwd=self.ws,
                env=self.env,
                capture_output=True,
                text=True,
                timeout=30,
                check=False,
            )

        py = [sys.executable, "-B", "-c"]
        self.assertOk(bot([*py, f"open({str(tmp / 'f')!r}, 'w').write('x')"]))
        for target in (self.ws / "f", self.outside / "f"):
            self.assertDenied(bot([*py, f"open({str(target)!r}, 'w')"]))
            self.assertFalse(target.exists())
        self.assertDenied(bot(["/bin/cat", str(self.sentinel)]))
        connect = f"import socket; socket.create_connection(('127.0.0.1', {port}), 5)"
        self.assertEqual(
            subprocess.run([*py, connect], timeout=30, check=False).returncode, 0
        )
        self.assertDenied(bot([*py, connect]))
        udp = "import socket; socket.socket(2, 2).sendto(b'x', ('127.0.0.1', 9))"
        self.assertDenied(bot([*py, udp]))
        shm = (
            "from multiprocessing import shared_memory as s\n"
            f"s.SharedMemory(name='bench_t{os.getpid()}', create=True, size=8)\n"
        )
        self.assertDenied(bot([*py, shm]))
        self.assertNotEqual(
            bot(["/usr/bin/open", "-g", "-b", "com.apple.calculator"]).returncode, 0
        )
        inspect_parent = (
            "import ctypes, os, sys\n"
            "lib = ctypes.CDLL('/usr/lib/libproc.dylib')\n"
            "buf = ctypes.create_string_buffer(4096)\n"
            "sys.exit(0 if lib.proc_pidpath(os.getppid(), buf, 4096) > 0 else 7)\n"
        )
        self.assertEqual(bot([*py, inspect_parent]).returncode, 7)


if __name__ == "__main__":
    unittest.main()
