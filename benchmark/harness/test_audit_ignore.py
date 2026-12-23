"""A build digest must cover the bot and its data only, never the runner's own files.

`audit_workspace(...)["file_list"]` is the only input to the build hashes: harness/provenance.py hashes exactly
the audited submission files, and harness/score.py and harness/league.py hand it that list. A file audit.py keeps
out of `file_list` is therefore invisible to `files_sha256` / `build_sha256`, so a build identity survives a
longer agent transcript (acp.jsonl), a new runner log line (dev.log), fresh CPU/GPU accounting
(.resource_caps.log, .budget_status.json) and trace/packaging output (trace_summary.json, trace.jsonl.*,
manifest.json), while a change to bot.py or to a shipped weight file is a different build.
"""

import json
import shutil
import tempfile
import unittest
from pathlib import Path

from harness.audit import RUNNER_IGNORED_FILES, audit_workspace
from harness.provenance import build_sha256, files_sha256

BOT_SOURCE = '"""Starter bot: play the first legal move."""\n\n\ndef policy(state, player):\n    return state.moves()[0]\n'

# Everything the runner writes into a workspace around the submission. Names starting with a dot are hidden
# paths the runner owns; the rest are named in audit.RUNNER_IGNORED_FILES (both rules are exercised below).
RUNNER_METADATA = {
    # Agent creation trace and usage (devrun/acp_client.py, devrun/run_dev.py).
    "acp.jsonl": '{"jsonrpc": "2.0", "id": 1, "method": "session/prompt"}\n',
    ".vibe_usage.json": '{"promptTokens": 120, "completionTokens": 40, "events": 2}\n',
    ".vibe_stderr.log": "vibe-acp: listening\n",
    # Runner-side accounting and process ownership (common/resources.py, devrun/meter.py, run_dev.py).
    ".resource_caps.log": "1.0 cores=0.12 mem=0.21\n",
    ".budget_status.json": '{"cpu_used_s": 0.0, "token_cap_usd": null}\n',
    ".bench_owner_pid": "4242\n",
    "manifest.json": '{"tool": "vibe", "condition": "training"}\n',
    # Trace and packaging output of a whole run.
    "trace_summary.json": '{"events": 2, "wall_s": 3.0}\n',
    "trace.jsonl.zst": "zstd-compressed trace\n",
    "trace.jsonl.gz": "gzip-compressed trace\n",
    # The runner files docs/CONTRACT.md has always excluded.
    "dev.log": "agent transcript\n",
    "meter.jsonl": '{"cpu_seconds": 0.0}\n',
    "TASK.md": "# task\n",
    "NOTES.md": "notes\n",
    "budget_left.sh": "#!/bin/sh\nexit 0\n",
    "time_left.sh": "#!/bin/sh\nexit 0\n",
}

RUN_JSON = {
    "agent": "vibe_mistral-5-0-flash_max",
    "game": "amazons8",
    "condition": "training",
    "attempt": 1,
    "status": "ok",
    "duration_s": 3.0,
    "budget": {"wall_seconds": 1800, "cpu_core_seconds": 3600},
}


def build_identity(workspace: Path) -> tuple[dict[str, str], str | None]:
    """(files_sha256, build_sha256) of a workspace, exactly as score.py and league.py compute them."""
    audit = audit_workspace(workspace, "training")
    files = files_sha256(workspace, audit["file_list"])
    return files, build_sha256(files)


class AuditIgnoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.mkdtemp(prefix="audit_ignore_")
        self.ws = (
            Path(self._tmp)
            / "vibe_mistral-5-0-flash_max"
            / "amazons8"
            / "training"
            / "a1"
        )
        (self.ws / "weights").mkdir(parents=True)
        (self.ws / "bot.py").write_text(BOT_SOURCE, encoding="utf-8")
        (self.ws / "weights" / "weights.bin").write_bytes(b"\x00\x01weights")
        for name, content in RUNNER_METADATA.items():
            (self.ws / name).write_text(content, encoding="utf-8")
        (self.ws / "run.json").write_text(json.dumps(RUN_JSON) + "\n", encoding="utf-8")

    def tearDown(self) -> None:
        shutil.rmtree(self._tmp, ignore_errors=True)

    def test_the_build_covers_bot_code_and_weights_only(self) -> None:
        files, digest = build_identity(self.ws)
        self.assertEqual(sorted(files), ["bot.py", "weights/weights.bin"])
        self.assertIsNotNone(digest)
        for name in RUNNER_METADATA:
            self.assertNotIn(name, files)
        self.assertNotIn("run.json", files)

    def test_runner_metadata_names_are_declared_ignored(self) -> None:
        # Dot-prefixed names are excluded by path, and the others by name; either way audit.py must not hash them.
        for name in RUNNER_METADATA:
            if name.startswith("."):
                continue
            self.assertIn(name, RUNNER_IGNORED_FILES)
        for name in (
            "acp.jsonl",
            "manifest.json",
            "trace_summary.json",
            "trace.jsonl.zst",
            "trace.jsonl.gz",
            ".vibe_usage.json",
            ".vibe_stderr.log",
            ".resource_caps.log",
            ".budget_status.json",
            ".bench_owner_pid",
        ):
            self.assertIn(name, RUNNER_IGNORED_FILES)

    def test_editing_runner_metadata_does_not_change_the_build(self) -> None:
        files_before, digest_before = build_identity(self.ws)
        for name in RUNNER_METADATA:
            with self.subTest(name=name):
                path = self.ws / name
                path.write_text(
                    path.read_text(encoding="utf-8")
                    + "another line of runner output\n",
                    encoding="utf-8",
                )
                files, digest = build_identity(self.ws)
                self.assertEqual(files, files_before)
                self.assertEqual(digest, digest_before)

    def test_removing_and_re_creating_runner_metadata_does_not_change_the_build(
        self,
    ) -> None:
        files_before, digest_before = build_identity(self.ws)
        for name, content in RUNNER_METADATA.items():
            with self.subTest(name=name):
                path = self.ws / name
                path.unlink()
                self.assertEqual(build_identity(self.ws), (files_before, digest_before))
                path.write_text(content, encoding="utf-8")
                self.assertEqual(build_identity(self.ws), (files_before, digest_before))

    def test_run_json_edits_do_not_change_the_build(self) -> None:
        _, digest_before = build_identity(self.ws)
        run_json = self.ws / "run.json"
        run_json.write_text(
            json.dumps({**RUN_JSON, "duration_s": 99.0}), encoding="utf-8"
        )
        self.assertEqual(build_identity(self.ws)[1], digest_before)
        run_json.unlink()
        self.assertEqual(build_identity(self.ws)[1], digest_before)

    def test_bot_edit_changes_the_build(self) -> None:
        files_before, digest_before = build_identity(self.ws)
        (self.ws / "bot.py").write_text(
            BOT_SOURCE
            + "\n\ndef policy(state, player):  # a different build\n    return state.moves()[-1]\n",
            encoding="utf-8",
        )
        files, digest = build_identity(self.ws)
        self.assertEqual(sorted(files), sorted(files_before))
        self.assertNotEqual(files["bot.py"], files_before["bot.py"])
        self.assertNotEqual(digest, digest_before)

    def test_weight_edit_changes_the_build(self) -> None:
        files_before, digest_before = build_identity(self.ws)
        (self.ws / "weights" / "weights.bin").write_bytes(b"\x00\x01weights v2")
        files, digest = build_identity(self.ws)
        self.assertEqual(sorted(files), sorted(files_before))
        self.assertNotEqual(
            files["weights/weights.bin"], files_before["weights/weights.bin"]
        )
        self.assertNotEqual(digest, digest_before)

    def test_a_new_weight_file_changes_the_build(self) -> None:
        _, digest_before = build_identity(self.ws)
        (self.ws / "weights" / "extra.bin").write_bytes(b"\x02more weights")
        self.assertNotEqual(build_identity(self.ws)[1], digest_before)


if __name__ == "__main__":
    unittest.main()
