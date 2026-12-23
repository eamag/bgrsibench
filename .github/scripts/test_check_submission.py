"""Unit tests for check_submission.py.

Run with:
    python -m unittest .github.scripts.test_check_submission -v
or:
    python .github/scripts/test_check_submission.py
"""

from __future__ import annotations

import stat
import sys
import tempfile
import unittest
from pathlib import Path

# Add the scripts directory to the path so we can import check_submission.
sys.path.insert(0, str(Path(__file__).resolve().parent))

import check_submission as cs


class TestParseNameStatus(unittest.TestCase):
    def test_added(self):
        result = cs.parse_name_status(
            "A\tsubmissions/community/alice/chess/bot1/Cargo.toml"
        )
        self.assertEqual(
            result, ("A", "submissions/community/alice/chess/bot1/Cargo.toml", None)
        )

    def test_modified(self):
        result = cs.parse_name_status(
            "M\tsubmissions/community/alice/chess/bot1/src/main.rs"
        )
        self.assertEqual(
            result, ("M", "submissions/community/alice/chess/bot1/src/main.rs", None)
        )

    def test_deleted(self):
        result = cs.parse_name_status(
            "D\tsubmissions/community/alice/chess/bot1/README.md"
        )
        self.assertEqual(
            result, ("D", "submissions/community/alice/chess/bot1/README.md", None)
        )

    def test_renamed(self):
        result = cs.parse_name_status(
            "R100\tsubmissions/community/alice/chess/bot1/old.rs\tsubmissions/community/alice/chess/bot1/new.rs"
        )
        self.assertEqual(
            result,
            (
                "R",
                "submissions/community/alice/chess/bot1/new.rs",
                "submissions/community/alice/chess/bot1/old.rs",
            ),
        )

    def test_empty_line(self):
        self.assertIsNone(cs.parse_name_status(""))

    def test_no_tab(self):
        self.assertIsNone(cs.parse_name_status("justastring"))


class TestSplitSubmissionPath(unittest.TestCase):
    def test_valid_path(self):
        result = cs.split_submission_path(
            "submissions/community/alice/chess/bot1/src/main.rs"
        )
        self.assertEqual(result, ("alice", "chess", "bot1", "src/main.rs"))

    def test_valid_path_single_file(self):
        result = cs.split_submission_path(
            "submissions/community/alice/chess/bot1/Cargo.toml"
        )
        self.assertEqual(result, ("alice", "chess", "bot1", "Cargo.toml"))

    def test_outside_community(self):
        self.assertIsNone(cs.split_submission_path("submissions/rust/Cargo.toml"))

    def test_too_short(self):
        self.assertIsNone(cs.split_submission_path("submissions/community/alice/chess"))

    def test_empty_handle(self):
        self.assertIsNone(
            cs.split_submission_path("submissions/community//chess/bot1/Cargo.toml")
        )

    def test_empty_file(self):
        self.assertIsNone(
            cs.split_submission_path("submissions/community/alice/chess/bot1/")
        )


class TestIsAllowedFile(unittest.TestCase):
    def test_cargo_toml(self):
        allowed, _ = cs.is_allowed_file("Cargo.toml")
        self.assertTrue(allowed)

    def test_cargo_lock(self):
        allowed, _ = cs.is_allowed_file("Cargo.lock")
        self.assertTrue(allowed)

    def test_src_rs(self):
        allowed, _ = cs.is_allowed_file("src/main.rs")
        self.assertTrue(allowed)

    def test_src_nested_rs(self):
        allowed, _ = cs.is_allowed_file("src/engine/search.rs")
        self.assertTrue(allowed)

    def test_manifest_toml(self):
        allowed, _ = cs.is_allowed_file("manifest.toml")
        self.assertTrue(allowed)

    def test_readme(self):
        allowed, _ = cs.is_allowed_file("README.md")
        self.assertTrue(allowed)

    def test_license(self):
        allowed, _ = cs.is_allowed_file("LICENSE")
        self.assertTrue(allowed)

    def test_license_md(self):
        allowed, _ = cs.is_allowed_file("LICENSE.md")
        self.assertTrue(allowed)

    def test_license_txt(self):
        allowed, _ = cs.is_allowed_file("LICENSE.txt")
        self.assertTrue(allowed)

    def test_weights_file(self):
        allowed, _ = cs.is_allowed_file("weights/model.bin")
        self.assertTrue(allowed)

    def test_weights_nested(self):
        allowed, _ = cs.is_allowed_file("weights/layer1/weights.bin")
        self.assertTrue(allowed)

    def test_forbidden_build_rs(self):
        allowed, reason = cs.is_allowed_file("build.rs")
        self.assertFalse(allowed)
        self.assertIn("build.rs", reason)

    def test_forbidden_cargo_dir(self):
        allowed, reason = cs.is_allowed_file(".cargo/config.toml")
        self.assertFalse(allowed)
        self.assertIn(".cargo", reason)

    def test_forbidden_rust_toolchain(self):
        allowed, reason = cs.is_allowed_file("rust-toolchain")
        self.assertFalse(allowed)
        self.assertIn("rust-toolchain", reason)

    def test_forbidden_rust_toolchain_toml(self):
        allowed, reason = cs.is_allowed_file("rust-toolchain.toml")
        self.assertFalse(allowed)
        self.assertIn("rust-toolchain", reason)

    def test_forbidden_random_file(self):
        allowed, reason = cs.is_allowed_file("secret.txt")
        self.assertFalse(allowed)
        self.assertIn("not in the allowed set", reason)

    def test_forbidden_src_non_rs(self):
        allowed, _ = cs.is_allowed_file("src/main.py")
        self.assertFalse(allowed)

    def test_forbidden_exe(self):
        allowed, _ = cs.is_allowed_file("bot.exe")
        self.assertFalse(allowed)


class TestLoadGameIds(unittest.TestCase):
    def test_loads_valid_toml(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            sub = root / "submissions"
            sub.mkdir()
            (sub / "games.toml").write_text(
                '[chess]\ntitle = "Chess"\n\n[go]\ntitle = "Go"\n'
            )
            ids = cs.load_game_ids(root)
            self.assertEqual(ids, {"chess", "go"})

    def test_missing_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            ids = cs.load_game_ids(Path(tmp))
            self.assertEqual(ids, set())

    def test_invalid_toml(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            sub = root / "submissions"
            sub.mkdir()
            (sub / "games.toml").write_text("not valid toml [[[")
            ids = cs.load_game_ids(root)
            self.assertEqual(ids, set())

    def test_ignores_non_dict_values(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            sub = root / "submissions"
            sub.mkdir()
            (sub / "games.toml").write_text(
                'meta = "hello"\n\n[chess]\ntitle = "Chess"\n'
            )
            ids = cs.load_game_ids(root)
            self.assertEqual(ids, {"chess"})


class TestCheckFileOnDisk(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def _write(self, rel_path: str, content: bytes = b"x", executable: bool = False):
        p = self.root / rel_path
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(content)
        if executable:
            p.chmod(p.stat().st_mode | stat.S_IXUSR)
        return p

    def test_normal_file_ok(self):
        self._write("submissions/community/alice/chess/bot1/Cargo.toml", b"[package]")
        errors = cs.check_file_on_disk(
            self.root, "submissions/community/alice/chess/bot1/Cargo.toml"
        )
        self.assertEqual(errors, [])

    def test_executable_bit(self):
        self._write(
            "submissions/community/alice/chess/bot1/run.sh",
            b"#!/bin/sh",
            executable=True,
        )
        errors = cs.check_file_on_disk(
            self.root, "submissions/community/alice/chess/bot1/run.sh"
        )
        self.assertTrue(any("executable" in e for e in errors))

    def test_symlink(self):
        target = self._write("target.txt", b"x")
        link = self.root / "submissions/community/alice/chess/bot1/link"
        link.parent.mkdir(parents=True, exist_ok=True)
        link.symlink_to(target)
        errors = cs.check_file_on_disk(
            self.root, "submissions/community/alice/chess/bot1/link"
        )
        self.assertTrue(any("symlink" in e for e in errors))

    def test_oversized_file(self):
        big = b"x" * (cs.MAX_ANY_FILE_BYTES + 1)
        self._write("submissions/community/alice/chess/bot1/weights/huge.bin", big)
        errors = cs.check_file_on_disk(
            self.root, "submissions/community/alice/chess/bot1/weights/huge.bin"
        )
        self.assertTrue(any("exceeds hard cap" in e for e in errors))

    def test_nonexistent_file_ok(self):
        # Deleted files won't exist on disk; that's fine.
        errors = cs.check_file_on_disk(
            self.root, "submissions/community/alice/chess/bot1/gone.rs"
        )
        self.assertEqual(errors, [])


class TestValidate(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        sub = self.root / "submissions"
        sub.mkdir()
        (sub / "games.toml").write_text(
            '[chess]\ntitle = "Chess"\n\n[go]\ntitle = "Go"\n\n[backgammon]\ntitle = "Backgammon"\n'
        )

    def tearDown(self):
        self.tmp.cleanup()

    def _write_file(
        self, rel_path: str, content: bytes = b"x", executable: bool = False
    ):
        p = self.root / rel_path
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(content)
        if executable:
            p.chmod(p.stat().st_mode | stat.S_IXUSR)
        return p

    def _valid_diff(self) -> list[str]:
        """A minimal valid submission diff."""
        base = "submissions/community/alice/chess/bot1"
        # Create the files on disk too.
        self._write_file(f"{base}/Cargo.toml", b'[package]\nname="bot1"')
        self._write_file(f"{base}/Cargo.lock", b"# lock")
        self._write_file(f"{base}/manifest.toml", b"[bot]")
        self._write_file(f"{base}/src/main.rs", b"fn main() {}")
        self._write_file(f"{base}/README.md", b"# Bot")
        return [
            f"A\t{base}/Cargo.toml",
            f"A\t{base}/Cargo.lock",
            f"A\t{base}/manifest.toml",
            f"A\t{base}/src/main.rs",
            f"A\t{base}/README.md",
        ]

    def test_valid_submission(self):
        errors = cs.validate(self.root, self._valid_diff())
        self.assertEqual(errors, [])

    def test_path_outside_community(self):
        diff = self._valid_diff() + ["A\tsrc/evil.py"]
        errors = cs.validate(self.root, diff)
        self.assertTrue(any("outside" in e for e in errors))

    def test_path_traversal(self):
        diff = self._valid_diff() + [
            "A\tsubmissions/community/alice/chess/bot1/../../../etc/passwd"
        ]
        errors = cs.validate(self.root, diff)
        self.assertTrue(any(".." in e for e in errors))

    def test_multiple_handles(self):
        self._write_file("submissions/community/bob/chess/bot2/Cargo.toml", b"x")
        self._write_file("submissions/community/bob/chess/bot2/Cargo.lock", b"x")
        self._write_file("submissions/community/bob/chess/bot2/manifest.toml", b"x")
        diff = self._valid_diff() + [
            "A\tsubmissions/community/bob/chess/bot2/Cargo.toml",
            "A\tsubmissions/community/bob/chess/bot2/Cargo.lock",
            "A\tsubmissions/community/bob/chess/bot2/manifest.toml",
        ]
        errors = cs.validate(self.root, diff)
        self.assertTrue(any("multiple handles" in e for e in errors))

    def test_unknown_game_id(self):
        self._write_file("submissions/community/alice/poker/bot1/Cargo.toml", b"x")
        self._write_file("submissions/community/alice/poker/bot1/Cargo.lock", b"x")
        self._write_file("submissions/community/alice/poker/bot1/manifest.toml", b"x")
        diff = [
            "A\tsubmissions/community/alice/poker/bot1/Cargo.toml",
            "A\tsubmissions/community/alice/poker/bot1/Cargo.lock",
            "A\tsubmissions/community/alice/poker/bot1/manifest.toml",
        ]
        errors = cs.validate(self.root, diff)
        self.assertTrue(any("unknown game_id" in e for e in errors))

    def test_forbidden_build_rs(self):
        self._write_file(
            "submissions/community/alice/chess/bot1/build.rs", b"fn main() {}"
        )
        diff = self._valid_diff() + [
            "A\tsubmissions/community/alice/chess/bot1/build.rs"
        ]
        errors = cs.validate(self.root, diff)
        self.assertTrue(any("build.rs" in e for e in errors))

    def test_forbidden_cargo_config(self):
        self._write_file(
            "submissions/community/alice/chess/bot1/.cargo/config.toml", b"x"
        )
        diff = self._valid_diff() + [
            "A\tsubmissions/community/alice/chess/bot1/.cargo/config.toml"
        ]
        errors = cs.validate(self.root, diff)
        self.assertTrue(any(".cargo" in e for e in errors))

    def test_forbidden_rust_toolchain(self):
        self._write_file(
            "submissions/community/alice/chess/bot1/rust-toolchain.toml", b"x"
        )
        diff = self._valid_diff() + [
            "A\tsubmissions/community/alice/chess/bot1/rust-toolchain.toml"
        ]
        errors = cs.validate(self.root, diff)
        self.assertTrue(any("rust-toolchain" in e for e in errors))

    def test_rename_forbidden(self):
        diff = self._valid_diff() + [
            "R100\tsubmissions/community/alice/chess/bot1/old.rs\tsubmissions/community/alice/chess/bot1/src/new.rs"
        ]
        errors = cs.validate(self.root, diff)
        self.assertTrue(any("rename" in e.lower() for e in errors))

    def test_missing_cargo_lock(self):
        base = "submissions/community/alice/chess/bot1"
        self._write_file(f"{base}/Cargo.toml", b"x")
        self._write_file(f"{base}/manifest.toml", b"x")
        diff = [
            f"A\t{base}/Cargo.toml",
            f"A\t{base}/manifest.toml",
        ]
        errors = cs.validate(self.root, diff)
        self.assertTrue(any("Cargo.lock" in e for e in errors))

    def test_missing_manifest(self):
        base = "submissions/community/alice/chess/bot1"
        self._write_file(f"{base}/Cargo.toml", b"x")
        self._write_file(f"{base}/Cargo.lock", b"x")
        diff = [
            f"A\t{base}/Cargo.toml",
            f"A\t{base}/Cargo.lock",
        ]
        errors = cs.validate(self.root, diff)
        self.assertTrue(any("manifest.toml" in e for e in errors))

    def test_disallowed_file_type(self):
        self._write_file("submissions/community/alice/chess/bot1/secret.txt", b"x")
        diff = self._valid_diff() + [
            "A\tsubmissions/community/alice/chess/bot1/secret.txt"
        ]
        errors = cs.validate(self.root, diff)
        self.assertTrue(any("not in the allowed set" in e for e in errors))

    def test_executable_bit_rejected(self):
        base = "submissions/community/alice/chess/bot1"
        self._write_file(f"{base}/src/main.rs", b"fn main() {}", executable=True)
        diff = [
            f"A\t{base}/Cargo.toml",
            f"A\t{base}/Cargo.lock",
            f"A\t{base}/manifest.toml",
            f"A\t{base}/src/main.rs",
        ]
        # Also need the other files on disk.
        self._write_file(f"{base}/Cargo.toml", b"x")
        self._write_file(f"{base}/Cargo.lock", b"x")
        self._write_file(f"{base}/manifest.toml", b"x")
        errors = cs.validate(self.root, diff)
        self.assertTrue(any("executable" in e for e in errors))

    def test_weights_too_large_per_file(self):
        base = "submissions/community/alice/chess/bot1"
        big = b"x" * (cs.MAX_WEIGHT_FILE_BYTES + 1)
        self._write_file(f"{base}/weights/huge.bin", big)
        diff = self._valid_diff() + [f"A\t{base}/weights/huge.bin"]
        errors = cs.validate(self.root, diff)
        self.assertTrue(any("per-file limit" in e for e in errors))

    def test_weights_total_too_large(self):
        base = "submissions/community/alice/chess/bot1"
        # Create 3 files of 20MB each = 60MB total > 50MB limit.
        chunk = b"x" * cs.MAX_WEIGHT_FILE_BYTES
        for i in range(3):
            self._write_file(f"{base}/weights/f{i}.bin", chunk)
        diff = self._valid_diff() + [
            f"A\t{base}/weights/f0.bin",
            f"A\t{base}/weights/f1.bin",
            f"A\t{base}/weights/f2.bin",
        ]
        errors = cs.validate(self.root, diff)
        self.assertTrue(any("total" in e and "exceeds" in e for e in errors))

    def test_deletion_within_own_dir_ok(self):
        diff = self._valid_diff() + [
            "D\tsubmissions/community/alice/chess/bot1/README.md"
        ]
        errors = cs.validate(self.root, diff)
        # Deletions within own dir are allowed; the diff is still valid.
        self.assertEqual(errors, [])

    def test_empty_diff(self):
        errors = cs.validate(self.root, [])
        self.assertTrue(any("no changed files" in e for e in errors))

    def test_modified_existing_file_ok(self):
        base = "submissions/community/alice/chess/bot1"
        self._write_file(
            f"{base}/Cargo.toml", b'[package]\nname="bot1"\nversion="0.2.0"'
        )
        self._write_file(f"{base}/Cargo.lock", b"# lock")
        self._write_file(f"{base}/manifest.toml", b"[bot]")
        self._write_file(f"{base}/src/main.rs", b'fn main() { println!("v2"); }')
        diff = [
            f"M\t{base}/Cargo.toml",
            f"M\t{base}/src/main.rs",
        ]
        errors = cs.validate(self.root, diff)
        self.assertEqual(errors, [])

    def test_too_short_path(self):
        diff = ["A\tsubmissions/community/alice/chess"]
        errors = cs.validate(self.root, diff)
        self.assertTrue(any("expected format" in e for e in errors))


if __name__ == "__main__":
    unittest.main()
