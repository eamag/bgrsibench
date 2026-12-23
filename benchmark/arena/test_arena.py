"""Arena tests. From benchmark/:  python -m unittest arena.test_arena -v

Skips (never fails) when cargo, the wasm32 target, wasmtime, a game engine or the Rust referee is missing.
Scratch goes to benchmark/runs/_arena_test/.
"""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

BENCHMARK = Path(__file__).resolve().parents[1]
REPO = BENCHMARK.parent
TEMPLATES = REPO / "submissions" / "community" / "_template"
MIN_MOVE_S = 0.02  # pig, the shortest limit in config.toml


def _toolchain() -> str | None:
    if not shutil.which("cargo") or not shutil.which("rustc"):
        return "cargo is not installed"
    sysroot = subprocess.run(
        ["rustc", "--print", "sysroot"], capture_output=True, text=True, check=False
    ).stdout.strip()
    if not (
        Path(sysroot) / "lib" / "rustlib" / "wasm32-unknown-unknown" / "lib"
    ).is_dir():
        return "the wasm32-unknown-unknown target is not installed"
    if importlib.util.find_spec("wasmtime") is None:
        return "wasmtime is not installed"
    return None


def _engine(game: str) -> str | None:
    if _toolchain():
        return _toolchain()
    from arena import play

    try:
        play.load_game(game)
    except play.ArenaError as e:
        return str(e)
    return None


MISSING = _toolchain()
NO_CLOBBER = _engine("clobber")

RAW_EXPORTS = """
#[unsafe(no_mangle)] pub extern "C" fn arena_abi_version() -> u32 { 1 }
static mut BUF: [u8; 65536] = [0; 65536];
#[unsafe(no_mangle)] pub extern "C" fn arena_input(_len: u32) -> u32 { INPUT }
#[unsafe(no_mangle)] pub extern "C" fn arena_decide(_len: u32, _seed: u64) -> u32 { 0 }
#[unsafe(no_mangle)] pub extern "C" fn arena_panic() -> u64 { u64::MAX }
"""


def policy(body: str, extra: str = "") -> str:
    return (
        "use arena_sdk::{export_policy, Observation};\n"
        f"{extra}\nfn choose(obs: &Observation, _seed: u64) -> usize {{ {body} }}\nexport_policy!(choose);\n"
    )


@unittest.skipIf(MISSING, str(MISSING))
class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        scratch = BENCHMARK / "runs" / "_arena_test"
        scratch.mkdir(parents=True, exist_ok=True)
        cls.work = Path(tempfile.mkdtemp(prefix=cls.__name__ + "-", dir=scratch))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.work, ignore_errors=True)  # only what these tests made

    @classmethod
    def submission(
        cls, name: str, source: str | None = None, game: str = "clobber"
    ) -> Path:
        from arena.__main__ import new

        directory = new(game, "tester", name, root=cls.work)
        if source is not None:
            (directory / "src" / "lib.rs").write_text(source)
        return directory


class BuildRules(Base):
    def rejected(self, directory: Path, reason: str) -> None:
        from arena import check, play

        with self.assertRaises(play.ArenaError) as caught:
            check.build(directory)
        self.assertIn(reason, str(caught.exception))
        self.assertFalse((directory / "dist" / f"{directory.name}.wasm").exists())

    def test_build_rs(self):
        d = self.submission("buildrs")
        (d / "build.rs").write_text("fn main() {}")
        self.rejected(d, "forbidden")

    def test_dependencies_and_proc_macro(self):
        for name, old, new in (
            ("dep", "[dependencies]\n", '[dependencies]\nrand = "0.9"\n'),
            ("proc", 'crate-type = ["cdylib"]', "proc-macro = true"),
            ("libpath", "[lib]\n", '[lib]\npath = "../x.rs"\n'),
            (
                "devdep",
                "[workspace]",
                '[dev-dependencies]\nx = { path = ".." }\n[workspace]',
            ),
            ("sdkpath", "submissions/wasm_sdk", "submissions/rust"),
        ):
            d = self.submission(name)
            toml = d / "Cargo.toml"
            text = toml.read_text()
            if name == "sdkpath":
                text = text.replace('wasm_sdk" }', 'rust" }')
            else:
                self.assertIn(old, text)
                text = text.replace(old, new)
            toml.write_text(text)
            self.rejected(d, "Cargo.toml" if name != "sdkpath" else "arena-sdk")

    def test_source_escapes(self):
        (self.work / "secret.rs").write_text('pub const S: &str = "seed";\n')
        for name, extra, reason in (
            (
                "incbytes",
                'pub static S: &[u8] = include_bytes!("../../../../secret.rs");',
                "escapes",
            ),
            (
                "incabs",
                f'pub static S: &str = include_str!("{self.work}/secret.rs");',
                "absolute path",
            ),
            (
                "incconcat",
                'pub static S: &str = include_str!(concat!("/etc/", "hosts"));',
                "literal relative path",
            ),
            ("incalias", "use core::include_str as grab;", "literal relative path"),
            (
                "incrust",
                'include!("../../../../secret.rs");',
                "include! is not allowed",
            ),
            ("envvar", 'pub const H: Option<&str> = option_env!("HOME");', "env!"),
            ("pathattr", '#[path = "../../../../secret.rs"]\npub mod s;', "#[path]"),
            (
                "multiline",
                '#[\npath = "../../../../secret.rs"\n]\npub mod s;',
                "#[path]",
            ),
            # Comments hide these from the source screen: the dep-info audit must catch them.
            (
                "hidden-path",
                '#[/**/path = "../../../../secret.rs"]\npub mod s;',
                "outside the submission",
            ),
            (
                "hidden-include",
                'include/**/!("../../../../secret.rs");',
                "outside the submission",
            ),
            (
                "hidden-env",
                'pub const H: Option<&str> = option_env/**/!("HOME");',
                "environment variables",
            ),
            (
                "native",
                '#[link(name = "x", kind = "static")] unsafe extern "C" {}',
                "native libraries",
            ),
        ):
            with self.subTest(name):
                self.rejected(self.submission(name, policy("0", extra)), reason)

    def test_weights_may_be_included(self):
        from arena import check

        d = self.submission(
            "weights",
            policy(
                "W[0] as usize", 'static W: &[u8] = include_bytes!("../weights/w.bin");'
            ),
        )
        (d / "weights").mkdir()
        (d / "weights" / "w.bin").write_bytes(b"\0")
        self.assertTrue(check.build(d).is_file())


class Manifest(Base):
    def test_wrong_fields(self):
        from arena import check

        d = self.submission("manifest")
        self.assertEqual(check.check_manifest(d), [])
        path = d / "manifest.toml"
        path.write_text(
            path.read_text().replace("interface_version = 1", "interface_version = 2")
        )
        self.assertIn("interface_version", " ".join(check.check_manifest(d)))


@unittest.skipIf(NO_CLOBBER, str(NO_CLOBBER))
class BadBots(Base):
    def fails(self, name: str, source: str, stage: str, *reasons: str) -> None:
        from arena import check

        report, _ = check.check(self.submission(name, source), games=2, verbose=False)
        failed = [s for s in report.stages if s["status"] == "fail"]
        self.assertFalse(report.ok)
        self.assertEqual([s["name"] for s in failed], [stage], report.stages)
        for reason in reasons:
            self.assertIn(reason, failed[0]["detail"])

    def test_infinite_loop(self):
        self.fails(
            "loop", policy("loop { std::hint::black_box(obs); }"), "fixtures", "timeout"
        )

    def test_panic(self):
        self.fails(
            "panic",
            policy('panic!("boom {}", obs.legal.len())'),
            "fixtures",
            "crash",
            "panic:",
            "boom",
        )

    def test_memory_growth(self):
        # with_capacity: filling the blocks would cost fuel per byte and end the call before memory does.
        body = "let mut v = Vec::new(); loop { v.push(std::hint::black_box(Vec::<u8>::with_capacity(1 << 20))); }"
        self.fails("memory", policy(body), "fixtures", "crash", "memory limit")

    def test_extra_import(self):
        extra = (
            '#[link(wasm_import_module = "wasi_snapshot_preview1")]\n'
            'unsafe extern "C" { fn fd_write(a: i32, b: i32, c: i32, d: i32) -> i32; }'
        )
        body = "unsafe { fd_write(1, 0, 0, 0) as usize % obs.legal.len() }"
        self.fails(
            "wasi", policy(body, extra), "module", "forbidden import", "fd_write"
        )

    def test_illegal_index(self):
        self.fails("range", policy("obs.legal.len()"), "fixtures", "illegal_action")

    def test_malformed_pointer(self):
        for name, pointer in (("ptr-high", "0xffff_fff0"), ("ptr-null", "0")):
            with self.subTest(name):
                self.fails(
                    name,
                    RAW_EXPORTS.replace("INPUT", pointer),
                    "fixtures",
                    "invalid pointer",
                )

    def test_unbounded_memory_is_rejected_statically(self):
        import wasmtime

        from arena import host

        wat = """(module (memory (export "memory") 1)
          (func (export "arena_abi_version") (result i32) i32.const 1)
          (func (export "arena_input") (param i32) (result i32) i32.const 8)
          (func (export "arena_decide") (param i32 i64) (result i32) i32.const 0))"""
        with self.assertRaisesRegex(host.Rejected, "unbounded memory"):
            host.validate(bytes(wasmtime.wat2wasm(wat)))
        with self.assertRaisesRegex(host.Rejected, "exceeds"):
            host.validate(
                bytes(
                    wasmtime.wat2wasm(wat.replace('"memory") 1)', '"memory") 1 65536)'))
                )
            )
        host.validate(
            bytes(wasmtime.wat2wasm(wat.replace('"memory") 1)', '"memory") 1 16)')))
        )
        with self.assertRaisesRegex(host.Rejected, "binary"):
            host.validate(wat.encode())


@unittest.skipIf(NO_CLOBBER, str(NO_CLOBBER))
class Example(Base):
    def test_examples_pass_check_and_package(self):
        from arena import check

        for game in ("clobber", "breakthrough"):
            directory = TEMPLATES / game / "alphabeta"
            with self.subTest(game), contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(check.package(directory, games=4), 0, out.getvalue())
            bundle = json.loads((directory / "dist" / "review-bundle.json").read_text())
            self.assertTrue(bundle["passed"])
            self.assertEqual(bundle["failures"], [])
            self.assertIn("p95_ms", bundle["latency"])
            self.assertTrue(bundle["replay"]["actions"])
            digest = (
                (directory / "dist" / "alphabeta.wasm.sha256").read_text().split()[0]
            )
            self.assertEqual(bundle["digests"]["wasm"], f"sha256:{digest}")

    def test_new_then_check_and_spar(self):
        from arena.__main__ import main

        d = self.submission("skeleton")
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(main(["check", str(d), "--games", "2"]), 0, out.getvalue())
            strong = str(TEMPLATES / "clobber" / "alphabeta")
            self.assertEqual(
                main(["spar", strong, str(d), "--games", "4", "--swap-seats"]),
                0,
                out.getvalue(),
            )
        self.assertIn("A 4  B 0", out.getvalue())

    def test_deterministic_and_private(self):
        from arena import check, host, play

        d = self.submission("hand", game="gin_rummy")
        try:
            adapter, limits = play.load_game("gin_rummy")
        except play.ArenaError as e:
            self.skipTest(str(e))
        module = host.validate(host.read_module(check.build(d)))
        status, detail = check._privacy(adapter, limits, module)
        self.assertEqual(status, "pass", detail)
        ok, detail = check._determinism(adapter, limits, module)
        self.assertTrue(ok, detail)

    def test_tag_is_refused(self):
        from arena import play

        with self.assertRaisesRegex(play.ArenaError, "TAG|unknown"):
            play.game_entry("loveletter")


@unittest.skipIf(NO_CLOBBER, str(NO_CLOBBER))
class Protocol(Base):
    """The real referee code, with only the host script swapped for arena/bot_host.py."""

    def play(
        self, spec_a: str, spec_b: str, *, sandbox: bool, fork: bool = True, moves=None
    ) -> dict:
        import random

        from arena import play
        from harness import match_worker as mw

        adapter, limits = play.load_game("clobber")
        # Patching BOT_HOST_SCRIPT drops harness/bot_host.py from the profile, so both are listed.
        seatbelt_paths = [BENCHMARK / "arena", BENCHMARK / "harness" / "bot_host.py"]
        env = {} if sandbox else {"BENCH_BOT_NO_SANDBOX": "1"}
        root = Path(tempfile.mkdtemp(dir=self.work))
        specs = {"a": spec_a, "b": spec_b}
        with (
            mock.patch.object(
                mw, "BOT_HOST_SCRIPT", BENCHMARK / "arena" / "bot_host.py"
            ),
            mock.patch.object(adapter, "worker_readable_paths", lambda: seatbelt_paths),
            mock.patch.dict(os.environ, env),
            contextlib.redirect_stderr(io.StringIO()),
        ):
            servers, handles = {}, {}
            try:
                for seat, role in enumerate("ab"):
                    if specs[role].startswith("baseline:"):
                        handles[role] = mw.BotHandle(
                            adapter, specs[role], seat, 7, limits, role, 0
                        )
                    elif fork:
                        servers[role] = mw.BotForkServer(
                            adapter,
                            specs[role],
                            role,
                            limits,
                            specs["b" if role == "a" else "a"],
                            root,
                        )
                        handles[role] = servers[role].spawn(0, seat, 7 + seat, limits)
                    else:
                        handles[role] = mw.BotProcess(
                            adapter, specs[role], seat, 7 + seat, limits, role, 0, root
                        )
                record = mw.play_game(
                    adapter,
                    handles,
                    specs,
                    0,
                    [1, 2, 3, 4, random.randrange(99)],
                    limits,
                )
                if moves is not None:
                    moves.append(record["actions"])
                return record
            finally:
                for h in handles.values():
                    if hasattr(h, "close"):
                        h.close()
                for s in servers.values():
                    s.close()

    def built(self, name: str, source: str | None = None) -> str:
        from arena import check

        d = self.submission(name, source)
        check.build(d)
        return str(d)

    def test_fork_server_and_fresh_process(self):
        spec = str(TEMPLATES / "clobber" / "alphabeta")
        from arena import check

        check.build(Path(spec))
        moves = []
        for fork in (True, False, True):
            record = self.play(
                spec, "baseline:random", sandbox=False, fork=fork, moves=moves
            )
            self.assertEqual(
                (record["fa"], record["fb"], record["sa"]), ([], [], 1.0), record
            )
        self.assertEqual(moves[0], moves[1], "fork server and fresh process must agree")

    def test_failure_types(self):
        cases = (
            ("p-loop", policy("loop { std::hint::black_box(obs); }"), "timeout"),
            ("p-trap", policy("panic!()"), "crash"),
            ("p-range", policy("usize::MAX"), "illegal_action"),
            ("p-ptr", RAW_EXPORTS.replace("INPUT", "0"), "crash"),
        )
        for name, source, want in cases:
            with self.subTest(name):
                record = self.play(
                    self.built(name, source), "baseline:random", sandbox=False
                )
                self.assertEqual(
                    [f["failure_type"] for f in record["fa"]], [want], record
                )
                self.assertEqual(record["sa"], 0.0)

    def test_missing_module_is_an_init_failure(self):
        record = self.play(
            str(self.submission("p-unbuilt")), "baseline:random", sandbox=False
        )
        self.assertTrue(record["fa"][0]["details"].startswith("Init failure:"), record)

    def test_under_seatbelt(self):
        if sys.platform != "darwin" or not shutil.which("sandbox-exec"):
            self.skipTest("needs macOS sandbox-exec")
        spec = self.built("p-sandbox")
        record = self.play(spec, "baseline:random", sandbox=True)
        self.assertEqual(record["fa"], [], record)

    def test_bot_py_in_a_submission_never_runs(self):
        directory = Path(self.built("p-trojan"))
        marker = self.work / "ran"
        (directory / "bot.py").write_text(f"open({str(marker)!r}, 'w').close()\n")
        record = self.play(str(directory), "baseline:random", sandbox=False)
        self.assertEqual(record["fa"], [], record)
        self.assertFalse(marker.exists())

    def test_python_bot_is_delegated(self):
        bot = self.work / "python-bot"
        bot.mkdir()
        shutil.copy(REPO / "submissions" / "bot.py", bot / "bot.py")
        record = self.play(str(bot), self.built("p-other"), sandbox=False)
        self.assertEqual((record["fa"], record["fb"]), ([], []), record)

    def test_overhead(self):
        """Referee round trip minus nothing: the whole per-move cost of a trivial bot, against 20 ms."""
        import random

        from arena import host, play
        from harness import match_worker as mw

        adapter, limits = play.load_game("clobber")
        spec = self.built("p-trivial", policy("obs.legal.len() - 1"))
        module = host.validate(host.read_module(Path(spec) / "dist" / "p-trivial.wasm"))
        bot = host.Bot(module, 1, 5.0)
        obs, legal = play.observation(
            adapter, limits, adapter.new_game(1), 0, random.Random(0)
        )
        in_process = []
        for _ in range(500):
            start = time.perf_counter()
            bot.decide(obs, len(legal), MIN_MOVE_S)
            in_process.append(time.perf_counter() - start)

        state = adapter.new_game(1)
        env = {
            "player_id": 0,
            "game_name": "clobber",
            "legal_actions": state.legal_actions(),
            "action_names": state.action_names(),
            "move_time_s": MIN_MOVE_S,
            "state": state.seat_view(0, random.Random(0)),
            **state.native_obs(0),
        }
        root = Path(tempfile.mkdtemp(dir=self.work))
        with (
            mock.patch.object(
                mw, "BOT_HOST_SCRIPT", BENCHMARK / "arena" / "bot_host.py"
            ),
            mock.patch.dict(os.environ, {"BENCH_BOT_NO_SANDBOX": "1"}),
        ):
            server = mw.BotForkServer(adapter, spec, "a", limits, None, root)
            child = server.spawn(0, 0, 1, limits)
            try:
                self.assertIsNone(child.init_error)
                trips = []
                for _ in range(500):
                    start = time.perf_counter()
                    child.decide(env, env["legal_actions"], random.Random(0), 0)
                    trips.append(time.perf_counter() - start)
                init_s = child.init_s
            finally:
                child.close()
                server.close()
        for label, samples in (
            ("host call", in_process),
            ("referee round trip", trips),
        ):
            q = statistics.quantiles(samples, n=100)
            print(
                f"\n  {label}: p50 {q[49] * 1000:.3f} ms, p95 {q[94] * 1000:.3f} ms, max {max(samples) * 1000:.3f} ms"
            )
        print(f"  spawn + compile + instantiate: {init_s * 1000:.0f} ms")
        self.assertLess(statistics.median(trips), MIN_MOVE_S / 4)


def _referee_missing() -> str | None:
    if _engine("lotr_duel"):
        return _engine("lotr_duel")
    if not (BENCHMARK / "rust_games" / "referee" / "bin" / "referee").is_file():
        return "the Rust referee is not built"
    return None


NO_REFEREE = _referee_missing()


@unittest.skipIf(NO_REFEREE, str(NO_REFEREE))
class RustReferee(Base):
    def run_referee(self, spec_a: str) -> list[dict]:
        from arena import play

        _, limits = play.load_game("lotr_duel")
        host_cmd = [sys.executable, "-B", str(BENCHMARK / "arena" / "bot_host.py")]
        cmd = [
            str(BENCHMARK / "rust_games" / "referee" / "bin" / "referee"),
            *("--game", "lotr_duel", "--rust-name", "lotr_duel", "--config", ""),
            *("--a", spec_a, "--b", "baseline:random", "--indices", "[0,1]"),
            *(
                "--limits",
                json.dumps(limits),
                "--host",
                json.dumps(host_cmd),
                "--seeds-stdin",
            ),
        ]
        seeds = {"seeds": {str(g): [10 + g, 20 + g, 30, 40, 50] for g in (0, 1)}}
        done = subprocess.run(
            cmd,
            input=json.dumps(seeds),
            capture_output=True,
            text=True,
            timeout=300,
            check=False,
            cwd=BENCHMARK,
            env={**os.environ, "PYTHONPATH": str(BENCHMARK)},
        )
        self.assertEqual(done.returncode, 0, done.stderr[-3000:])
        return [
            r
            for line in done.stdout.splitlines()
            if line.startswith("{") and "g" in (r := json.loads(line))
        ]

    def test_games_and_forfeits(self):
        from arena import check

        good = self.submission("r-good", game="lotr_duel")
        check.build(good)
        records = self.run_referee(str(good))
        self.assertEqual(len(records), 2)
        for r in records:
            self.assertEqual((r["fa"], r["fb"]), ([], []), r)
            self.assertGreater(r["n"], 10)
        bad = self.submission("r-bad", policy("usize::MAX"), game="lotr_duel")
        check.build(bad)
        for r in self.run_referee(str(bad)):
            self.assertEqual(
                [f["failure_type"] for f in r["fa"]], ["illegal_action"], r
            )


if __name__ == "__main__":
    unittest.main()
