import shutil
import tempfile
import unittest
from pathlib import Path

from arena import play
from devrun import wasm_target


class WasmTargetTest(unittest.TestCase):
    def test_prepare_writes_skeleton_and_samples(self):
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp).resolve()
            wasm_target.prepare(workspace, "backgammon")
            bot = wasm_target.bot_dir(workspace, "backgammon")
            self.assertTrue((bot / "src" / "lib.rs").is_file())
            samples = (workspace / "wasm" / "observation_samples.txt").read_text()
            self.assertIn("obs.legal", samples)

    @unittest.skipUnless(shutil.which("cargo"), "needs cargo")
    def test_starter_builds_and_is_recognised(self):
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp).resolve()
            wasm_target.prepare(workspace, "breakthrough")
            wasm_target.build_starter(workspace, "breakthrough")
            bot = wasm_target.bot_dir(workspace, "breakthrough")
            self.assertTrue((bot / "dist" / "bot.wasm").is_file())
            self.assertTrue(wasm_target.is_starter(workspace, "breakthrough"))
            (bot / "src" / "lib.rs").write_text("// edited")
            self.assertFalse(wasm_target.is_starter(workspace, "breakthrough"))

    def test_tag_games_are_refused(self):
        with self.assertRaises(play.ArenaError):
            play.game_entry("loveletter")

    def test_long_views_are_cut_to_their_shape(self):
        self.assertEqual(
            wasm_target._shrink({"a": [1, 2, 3, 4, 5]}), {"a": [1, 2, 3, "... 2 more"]}
        )

    def test_native_code_games_keep_the_runner_cargo_settings(self):
        workspace = Path("/w")
        self.assertIn("CARGO_HOME", wasm_target.env(workspace, native_code=False))
        self.assertNotIn("CARGO_HOME", wasm_target.env(workspace, native_code=True))


if __name__ == "__main__":
    unittest.main()
