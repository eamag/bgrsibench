"""Unit and integration tests for common.resources: accounting, policy, caps, and run_sandboxed."""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, call, patch

import common.resources as resources
from common.resources import (
    DEFAULT_POLICY,
    GpuLog,
    ProcLedger,
    ResourceCaps,
    Sampler,
    _ps_seconds,
    apply_resource_env,
    kill_pids,
    resolve_caps,
    run_sandboxed,
)
from common.sandbox import is_sandbox_available

_FIXTURE_PARENT = Path(__file__).resolve().parents[1]


def _member(pid: int, start: int, role: str = "agent", cli: bool = False):
    return SimpleNamespace(pid=pid, start=start, role=role, cli=cli)


class ResolveCapsTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory(
            prefix=".tmp_resources_test_", dir=_FIXTURE_PARENT
        )
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.policy = self.base / "caps.toml"
        self.policy.write_text(
            "[defaults]\n"
            "max_cores = 6\n"
            "mem_cap_gb = 8\n"
            "\n"
            "[[rule]]\n"
            'runs_dir = "sq_*"\n'
            "min_attempt = 2\n"
            "max_cores = 4\n"
            "mem_cap_gb = 6\n"
            "\n"
            "[[rule]]\n"
            'runs_path = "*/custom/runs"\n'
            "min_attempt = 1\n"
            "max_cores = 3\n"
            "mem_cap_gb = 5\n"
        )

    def test_rule_matches_attempt_threshold_and_falls_back_to_defaults(self) -> None:
        runs_dir = str(self.base / "sq_20261123_t1")
        self.assertEqual(
            resolve_caps(runs_dir, 1, None, None, policy=self.policy),
            (6.0, 8.0, "caps.toml defaults"),
        )
        self.assertEqual(
            resolve_caps(runs_dir, 2, None, None, policy=self.policy),
            (4.0, 6.0, "caps.toml rule 1 (sq_*)"),
        )

    def test_path_rule_matches_resolved_runs_dir(self) -> None:
        runs_dir = str(self.base / "custom" / "runs")
        self.assertEqual(
            resolve_caps(runs_dir, 1, None, None, policy=self.policy),
            (3.0, 5.0, "caps.toml rule 2 (*/custom/runs)"),
        )

    def test_partial_flags_override_only_their_own_dimension(self) -> None:
        runs_dir = str(self.base / "custom" / "runs")
        self.assertEqual(
            resolve_caps(runs_dir, 1, 2.5, None, policy=self.policy),
            (2.5, 5.0, "command-line flags + caps.toml rule 2 (*/custom/runs)"),
        )
        self.assertEqual(
            resolve_caps(runs_dir, 1, None, 3.0, policy=self.policy),
            (3.0, 3.0, "command-line flags + caps.toml rule 2 (*/custom/runs)"),
        )
        # Explicit 0 disables that cap cleanly without clearing the other dimension.
        self.assertEqual(
            resolve_caps(runs_dir, 1, 0, None, policy=self.policy),
            (None, 5.0, "command-line flags + caps.toml rule 2 (*/custom/runs)"),
        )
        self.assertEqual(
            resolve_caps(runs_dir, 1, 2.0, 4.0, policy=self.policy),
            (2.0, 4.0, "command-line flags"),
        )

    def test_missing_policy_gives_no_caps(self) -> None:
        self.assertEqual(
            resolve_caps(
                str(self.base / "other"),
                1,
                None,
                None,
                policy=self.base / "missing.toml",
            ),
            (None, None, None),
        )

    def test_shipped_policy_provides_clean_defaults(self) -> None:
        self.assertTrue(DEFAULT_POLICY.is_file())
        max_cores, mem_cap_gb, source = resolve_caps(
            str(self.base / "runs"), 1, None, None
        )
        self.assertEqual((max_cores, mem_cap_gb), (6.0, 16.0))
        self.assertIn("resource_caps.toml", source)


class ApplyResourceEnvTests(unittest.TestCase):
    def test_sets_thread_limits_and_lowers_cargo_jobs(self) -> None:
        env = {"CARGO_BUILD_JOBS": "8", "KEEP": "1"}
        out = apply_resource_env(env, max_cores=6, mem_cap_gb=8)
        self.assertIs(out, env)
        self.assertEqual(env["BENCH_MAX_CORES"], "6")
        self.assertEqual(env["BENCH_MEM_CAP_GB"], "8")
        self.assertEqual(env["CARGO_BUILD_JOBS"], "6")
        self.assertEqual(env["KEEP"], "1")
        for key in (
            "OMP_NUM_THREADS",
            "OPENBLAS_NUM_THREADS",
            "MKL_NUM_THREADS",
            "VECLIB_MAXIMUM_THREADS",
            "NUMEXPR_MAX_THREADS",
            "RAYON_NUM_THREADS",
        ):
            self.assertEqual(env[key], "6", key)

    def test_handles_bad_cargo_jobs_and_gpu_flag(self) -> None:
        env = {"CARGO_BUILD_JOBS": "not-a-number"}
        apply_resource_env(env, max_cores=4, mem_cap_gb=None, allow_gpu=False)
        self.assertEqual(env["CARGO_BUILD_JOBS"], "4")
        self.assertEqual(env["BENCH_ALLOW_GPU"], "0")
        self.assertNotIn("BENCH_MEM_CAP_GB", env)

    def test_keeps_lower_cargo_jobs_and_noop_without_caps(self) -> None:
        env = {"CARGO_BUILD_JOBS": "2"}
        apply_resource_env(env, max_cores=6, mem_cap_gb=None)
        self.assertEqual(env["CARGO_BUILD_JOBS"], "2")
        self.assertNotIn("BENCH_MEM_CAP_GB", env)

        plain = {"A": "b"}
        apply_resource_env(plain, None, None)
        self.assertEqual(plain, {"A": "b"})


class GpuLogTests(unittest.TestCase):
    def test_sample_filters_pids_and_keeps_peak(self) -> None:
        log = GpuLog()
        batches = [
            ({(10, "c1"): ("train", 1.5), (99, "c2"): ("other", 5.0)}, 0.02),
            ({(10, "c1"): ("train", 2.25), (10, "c3"): ("train", 0.5)}, 0.03),
        ]
        with patch.object(resources, "ioreg_gpu_clients", side_effect=batches):
            log.sample({10})
            log.sample({10})
        self.assertAlmostEqual(log.seconds(), 2.75)
        self.assertAlmostEqual(log.helper_cpu, 0.05)
        self.assertEqual(log.samples, 2)
        self.assertEqual(log.errors, 0)
        summary = log.summary()
        self.assertAlmostEqual(summary["gpu_s"], 2.75)
        self.assertEqual(summary["processes"], 1)
        self.assertEqual(summary["by_name"], {"train": 2.75})

    def test_sample_counts_errors(self) -> None:
        log = GpuLog()
        with patch.object(
            resources, "ioreg_gpu_clients", side_effect=RuntimeError("no ioreg")
        ):
            log.sample({1})
        self.assertEqual(log.errors, 1)
        self.assertEqual(log.samples, 0)
        self.assertEqual(log.seconds(), 0.0)

    def test_ioreg_gpu_clients_parses_clients(self) -> None:
        text = (
            "+-o AGXDeviceUserClient  <class AGXDeviceUserClient, id 0x100000abc>\n"
            "  {\n"
            '    "IOUserClientCreator" = "pid 123, python3.11"\n'
            '    "accumulatedGPUTime"=1500000000\n'
            "  }\n"
            "+-o AGXDeviceUserClient  <class AGXDeviceUserClient, id 0x100000def>\n"
            "  {\n"
            '    "accumulatedGPUTime"=2500000000, "accumulatedGPUTime"=500000000\n'
            '    "IOUserClientCreator" = "pid 456, MetalApp"\n'
            "  }\n"
        )
        with patch.object(resources, "run_helper", return_value=(text, 0.07)) as run:
            clients, cpu = resources.ioreg_gpu_clients()
        run.assert_called_once_with(
            ["ioreg", "-r", "-c", "AGXDeviceUserClient", "-l", "-w0"]
        )
        self.assertAlmostEqual(cpu, 0.07)
        self.assertEqual(clients[(123, "0x100000abc")], ("python3.11", 1.5))
        self.assertEqual(clients[(456, "0x100000def")], ("MetalApp", 3.0))

    def test_ioreg_gpu_clients_falls_back_to_full_tree(self) -> None:
        full = (
            "+-o AGXDeviceUserClient  <class AGXDeviceUserClient, id 0x1>\n"
            '  "IOUserClientCreator" = "pid 7, proc"\n'
            '  "accumulatedGPUTime"=1000000000\n'
        )
        with patch.object(
            resources, "run_helper", side_effect=[("", 0.01), (full, 0.02)]
        ) as run:
            clients, cpu = resources.ioreg_gpu_clients()
        self.assertEqual(run.call_count, 2)
        self.assertEqual(run.call_args_list[1].args[0], ["ioreg", "-l", "-w0"])
        self.assertAlmostEqual(cpu, 0.03)
        self.assertEqual(clients, {(7, "0x1"): ("proc", 1.0)})


class ResourceCapsTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory(prefix=".tmp_caps_test_", dir=_FIXTURE_PARENT)
        self.addCleanup(tmp.cleanup)
        self.log_path = Path(tmp.name) / "caps.log"

    def _caps(self, max_cores=None, mem_cap_gb=None) -> ResourceCaps:
        caps = ResourceCaps(max_cores, mem_cap_gb, self.log_path)
        caps.done = MagicMock()
        caps.done.wait.return_value = False
        return caps

    def test_set_members_excludes_cli(self) -> None:
        caps = self._caps()
        caps.set_members(
            [
                _member(1, 10, "agent", cli=True),
                _member(2, 20, "agent"),
                _member(3, 30, "server"),
            ]
        )
        self.assertEqual(caps.members, {(2, 20): "m", (3, 30): "s"})
        self.assertEqual(caps.roles, {(2, 20): "agent", (3, 30): "server"})

    def test_memory_over_cap_kills_largest_member_job(self) -> None:
        caps = self._caps(max_cores=None, mem_cap_gb=1.0)
        caps.set_members([_member(200, 7), _member(300, 8, "server")])
        caps.prev = {(200, 7): 0.0, (300, 8): 0.0}
        caps.t_prev = 100.0
        usage = {
            200: (0.0, 2 * 2**30, 7),
            300: (0.0, 5 * 2**30, 8),
        }
        proc = MagicMock()
        proc.cmdline.return_value = ["python", "train.py"]
        monotonic = patch.object(resources.time, "monotonic", return_value=101.0)
        with (
            patch.object(
                resources, "proc_usage", side_effect=lambda pid: usage.get(pid)
            ),
            monotonic,
            patch.object(caps, "_alive", return_value=True),
            patch.object(caps, "_job_root", return_value=200),
            patch.object(caps, "_kill_tree", return_value=[200, 201]) as kill_tree,
            patch("psutil.Process", return_value=proc),
        ):
            caps._tick()
        self.assertEqual(len(caps.kills), 1)
        ev = caps.kills[0]
        self.assertEqual(ev["pid"], 200)
        self.assertEqual(ev["job_root"], 200)
        self.assertEqual(ev["processes_killed"], 2)
        self.assertEqual(ev["process_gb"], 2.0)
        self.assertEqual(ev["total_gb"], 7.0)
        self.assertIn("python train.py", ev["cmd"])
        kill_tree.assert_called_once_with(200)
        self.assertAlmostEqual(caps.peak_mem_gb, 7.0)
        self.assertAlmostEqual(caps.peak_mem_gb_by_role["agent"], 2.0)
        self.assertAlmostEqual(caps.peak_mem_gb_by_role["server"], 5.0)

        caps.done.wait.reset_mock()
        with (
            patch.object(
                resources, "proc_usage", side_effect=lambda pid: usage.get(pid)
            ),
            patch.object(resources.time, "monotonic", return_value=101.5),
        ):
            caps._tick()
        self.assertEqual(len(caps.kills), 1)

    def test_memory_cap_spares_servers_and_under_cap(self) -> None:
        caps = self._caps(max_cores=None, mem_cap_gb=1.0)
        caps.set_members([_member(300, 8, "server")])
        caps.prev = {(300, 8): 0.0}
        caps.t_prev = 100.0
        usage = {300: (0.0, 5 * 2**30, 8)}
        with (
            patch.object(
                resources, "proc_usage", side_effect=lambda pid: usage.get(pid)
            ),
            patch.object(resources.time, "monotonic", return_value=101.0),
        ):
            caps._tick()
        self.assertEqual(caps.kills, [])
        self.assertAlmostEqual(caps.peak_mem_gb, 5.0)

        low = self._caps(max_cores=None, mem_cap_gb=1.0)
        low.set_members([_member(200, 7)])
        low.prev = {(200, 7): 0.0}
        low.t_prev = 100.0
        usage = {200: (0.0, 0.5 * 2**30, 7)}
        with (
            patch.object(
                resources, "proc_usage", side_effect=lambda pid: usage.get(pid)
            ),
            patch.object(resources.time, "monotonic", return_value=101.0),
        ):
            low._tick()
        self.assertEqual(low.kills, [])
        self.assertAlmostEqual(low.peak_mem_gb, 0.5)

    def test_core_over_cap_duty_cycles_members(self) -> None:
        caps = self._caps(max_cores=2.0)
        caps.set_members([_member(200, 7), _member(300, 8, "server")])
        key_m, key_s = (200, 7), (300, 8)
        caps.prev = {key_m: 0.0, key_s: 0.0}
        caps.t_prev = 100.0
        usage = {200: (4.0, 100, 7), 300: (0.0, 100, 8)}
        with (
            patch.object(
                resources, "proc_usage", side_effect=lambda pid: usage.get(pid)
            ),
            patch.object(resources.time, "monotonic", return_value=101.0),
            patch.object(caps, "_signal") as sig,
        ):
            caps._tick()
        self.assertEqual(caps.throttle_episodes, 1)
        self.assertEqual(caps.throttled_ticks, 1)
        self.assertAlmostEqual(caps.frac, 0.75)
        self.assertEqual(
            sig.call_args_list,
            [
                call([key_m], signal.SIGSTOP),
                call([key_m], signal.SIGCONT),
            ],
        )
        self.assertEqual(caps.stopped, set())

    def test_core_under_cap_does_not_throttle(self) -> None:
        caps = self._caps(max_cores=2.0)
        caps.set_members([_member(200, 7)])
        caps.prev = {(200, 7): 0.0}
        caps.t_prev = 100.0
        usage = {200: (0.5, 100, 7)}
        with (
            patch.object(
                resources, "proc_usage", side_effect=lambda pid: usage.get(pid)
            ),
            patch.object(resources.time, "monotonic", return_value=101.0),
            patch.object(caps, "_signal") as sig,
        ):
            caps._tick()
        self.assertEqual(caps.throttle_episodes, 0)
        self.assertEqual(caps.throttled_ticks, 0)
        self.assertEqual(caps.frac, 1.0)
        sig.assert_not_called()

    def test_summary_reports_metrics_and_roles(self) -> None:
        caps = ResourceCaps(4.0, 8.0, self.log_path)
        caps.throttled_ticks = 4
        caps.throttle_episodes = 2
        caps.peak_cores = 3.456
        caps.peak_mem_gb = 1.234
        caps.peak_mem_gb_by_role = {"agent": 0.9, "server": 0.334}
        caps.kills = [{"pid": 1}]
        summary = caps.summary()
        self.assertEqual(summary["max_cores"], 4.0)
        self.assertEqual(summary["mem_cap_gb"], 8.0)
        self.assertAlmostEqual(summary["throttled_s"], 1.0)
        self.assertEqual(summary["throttle_episodes"], 2)
        self.assertAlmostEqual(summary["peak_cores_2s"], 3.46)
        self.assertAlmostEqual(summary["peak_mem_gb"], 1.23)
        self.assertAlmostEqual(summary["peak_mem_gb_by_role"]["agent"], 0.9)
        self.assertAlmostEqual(summary["peak_mem_gb_by_role"]["server"], 0.33)
        self.assertEqual(summary["mem_kills"], [{"pid": 1}])


@unittest.skipUnless(resources._libproc is not None, "macOS libproc required")
class ProcLedgerTests(unittest.TestCase):
    def _run_busy(self, cli_root: bool) -> ProcLedger:
        tmp = tempfile.TemporaryDirectory(
            prefix=".tmp_ledger_test_", dir=_FIXTURE_PARENT
        )
        self.addCleanup(tmp.cleanup)
        ws = Path(tmp.name).resolve()
        marker = ("TEST_LEDGER_RUN_ID", f"ledger-{cli_root}")
        ledger = ProcLedger(ws, marker)
        proc = subprocess.Popen(
            [
                sys.executable,
                "-c",
                "import time\nt=time.process_time()\n"
                "while time.process_time()-t < 0.25: pass",
            ],
            cwd=str(ws),
            env={**os.environ, marker[0]: marker[1]},
            start_new_session=True,
        )
        try:
            ledger.add_root(proc.pid, "agent", cli_root=cli_root)
            deadline = time.time() + 10
            while not resources.proc_exited(proc.pid) and time.time() < deadline:
                time.sleep(0.02)
            self.assertTrue(resources.proc_exited(proc.pid), "busy child did not exit")
            ledger.sample(scan=True)
            proc.wait(timeout=5)
            ledger.sample(scan=True)
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()
        return ledger

    def test_tracks_root_cpu(self) -> None:
        ledger = self._run_busy(cli_root=False)
        self.assertGreater(ledger.total, 0.05)
        summary = ledger.summary()
        self.assertIn("agent", summary["by_role_s"])
        self.assertGreater(summary["by_role_s"]["agent"], 0.05)
        self.assertEqual(summary["escaped_processes"], 0)

    def test_excludes_cli_root_own_cpu(self) -> None:
        ledger = self._run_busy(cli_root=True)
        self.assertEqual(ledger.total, 0.0)
        summary = ledger.summary()
        self.assertGreaterEqual(summary["agent_cli_own_cpu_s"], 0.1)


@unittest.skipUnless(
    is_sandbox_available() and resources._libproc is not None,
    "macOS sandbox-exec and libproc required",
)
class RunSandboxedIntegrationTests(unittest.TestCase):
    def test_enforces_live_memory_cap_in_sandbox(self) -> None:
        tmp = tempfile.TemporaryDirectory(prefix=".tmp_run_sb_", dir=_FIXTURE_PARENT)
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name).resolve()
        ws = base / "ws"
        ws.mkdir()
        script = ws / "eat_mem.py"
        # Touch ~120 MB of real anonymous pages and hold so ResourceCaps detects & kills it.
        script.write_text(
            "import time\n"
            "buf = bytearray(120 * 1024 * 1024)\n"
            "for i in range(0, len(buf), 4096): buf[i] = 1\n"
            "time.sleep(10)\n",
            encoding="utf-8",
        )
        venv_root = Path(sys.executable).absolute().parent.parent
        res = run_sandboxed(
            [sys.executable, str(script)],
            workspace=ws,
            repo_root=base,
            readable_paths=[venv_root],
            mem_cap_gb=0.05,  # ~51 MB physical footprint cap
            wall_timeout_s=10.0,
            allow_gpu=False,
        )
        self.assertEqual(
            res.status, "mem_killed", f"got status={res.status} stderr={res.stderr}"
        )
        self.assertGreaterEqual(len(res.caps_summary["mem_kills"]), 1)
        self.assertGreater(res.peak_mem_gb, 0.05)


class HelperTests(unittest.TestCase):
    def test_ps_seconds(self) -> None:
        self.assertEqual(_ps_seconds("00:10"), 10.0)
        self.assertAlmostEqual(_ps_seconds("01:02:03.5"), 3723.5)
        self.assertEqual(_ps_seconds("1-00:00:00"), 86400.0)

    def test_sampler_interval(self) -> None:
        sampler = Sampler(1.0)
        with patch.object(
            resources.time, "monotonic", side_effect=[0.5, 0.9, 1.5, 1.6]
        ):
            self.assertFalse(sampler.due())
            self.assertFalse(sampler.due())
            self.assertTrue(sampler.due())
            self.assertFalse(sampler.due())

    def test_kill_pids_kills_process_and_ignores_missing_pid(self) -> None:
        proc = subprocess.Popen(["sleep", "30"])
        try:
            kill_pids([proc.pid])
            self.assertEqual(proc.wait(timeout=5), -signal.SIGKILL)
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()
        kill_pids([999_999_999])


if __name__ == "__main__":
    unittest.main()
