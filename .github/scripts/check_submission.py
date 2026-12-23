"""Validate community bot submission pull requests.

Reads ``git diff --name-status`` output from stdin and enforces the submission
rules for ``submissions/community/<handle>/<game>/<bot>/`` directories.

Usage:
    git diff --name-status origin/main...HEAD | python check_submission.py

Exit code 0 means the diff is a valid submission. Exit code 1 prints every
violation to stderr.
"""

from __future__ import annotations

import os
import re
import stat
import sys
import tomllib
from pathlib import Path

# --- Limits -----------------------------------------------------------------

MAX_WEIGHT_FILE_BYTES = 20 * 1024 * 1024  # 20 MB per weights file
MAX_WEIGHT_TOTAL_BYTES = 50 * 1024 * 1024  # 50 MB total weights per submission
MAX_ANY_FILE_BYTES = 25 * 1024 * 1024  # 25 MB hard cap on any single file

# --- Allowed file patterns (relative to the bot directory) -------------------
#
# Each entry is (regex, description, required).  A changed file inside a bot
# directory must match at least one allowed pattern.

ALLOWED_PATTERNS: list[tuple[str, str, bool]] = [
    (r"^Cargo\.toml$", "Cargo.toml", False),
    (r"^Cargo\.lock$", "Cargo.lock", True),
    (r"^src/.*\.rs$", "Rust source under src/", False),
    (r"^manifest\.toml$", "manifest.toml", True),
    (r"^README\.md$", "README.md", False),
    (r"^LICENSE($|\.)", "LICENSE file", False),
    (r"^weights/.+$", "weights/ file", False),
]

# --- Forbidden file names (relative to the bot directory) --------------------

FORBIDDEN_NAMES = {
    "build.rs": "build scripts execute arbitrary code at build time",
    "rust-toolchain": "toolchain overrides are not allowed",
    "rust-toolchain.toml": "toolchain overrides are not allowed",
}

FORBIDDEN_DIRS = {
    ".cargo": "cargo config can redirect builds and inject code",
}

COMMUNITY_PREFIX = "submissions/community/"


# --- Helpers -----------------------------------------------------------------


def load_game_ids(repo_root: Path) -> set[str]:
    """Return the set of valid game identifiers from submissions/games.toml."""
    games_toml = repo_root / "submissions" / "games.toml"
    if not games_toml.is_file():
        return set()
    try:
        with games_toml.open("rb") as f:
            data = tomllib.load(f)
    except (tomllib.TOMLDecodeError, OSError):
        return set()
    # Top-level keys that are tables (i.e. [game_id] sections) are valid ids.
    return {k for k, v in data.items() if isinstance(v, dict)}


def parse_name_status(line: str) -> tuple[str, str, str | None] | None:
    """Parse one line of `git diff --name-status` output.

    Returns (status, path, old_path) where old_path is only set for renames.
    Returns None for empty/unparseable lines.
    """
    line = line.rstrip("\n")
    if not line:
        return None
    parts = line.split("\t")
    if len(parts) < 2:
        return None
    status = parts[0]
    if status.startswith(("R", "C")):
        if len(parts) < 3:
            return None
        return (status[0], parts[2], parts[1])  # new path, old path
    return (status, parts[1], None)


def split_submission_path(path: str) -> tuple[str, str, str, str] | None:
    """Split a path into (handle, game_id, bot_name, relative_file).

    Returns None if the path does not match
    submissions/community/<handle>/<game>/<bot>/<file...>
    """
    if not path.startswith(COMMUNITY_PREFIX):
        return None
    rest = path[len(COMMUNITY_PREFIX) :]
    parts = rest.split("/", 3)
    if len(parts) < 4:
        return None
    handle, game_id, bot_name, rel_file = parts
    if not handle or not game_id or not bot_name or not rel_file:
        return None
    return (handle, game_id, bot_name, rel_file)


def is_allowed_file(rel_path: str) -> tuple[bool, str]:
    """Check whether a relative file path inside a bot dir is allowed.

    Returns (allowed, reason).
    """

    # Check forbidden names first.
    name = rel_path.split("/")[-1]
    if name in FORBIDDEN_NAMES:
        return (False, f"forbidden file '{name}': {FORBIDDEN_NAMES[name]}")

    # Check forbidden directories.
    first_component = rel_path.split("/")[0]
    if first_component in FORBIDDEN_DIRS:
        return (
            False,
            f"forbidden directory '{first_component}/': {FORBIDDEN_DIRS[first_component]}",
        )

    # Check against allowed patterns.
    for pattern, desc, _required in ALLOWED_PATTERNS:
        if re.match(pattern, rel_path):
            return (True, desc)

    return (False, f"file '{rel_path}' is not in the allowed set")


def check_file_on_disk(repo_root: Path, path: str) -> list[str]:
    """Check a file on disk for size, executable bit, and symlink violations.

    Returns a list of error strings (empty if OK).
    """
    errors: list[str] = []
    full_path = repo_root / path

    if not full_path.exists() and not full_path.is_symlink():
        # File was deleted; nothing to check on disk.
        return errors

    if full_path.is_symlink():
        errors.append(f"{path}: symlinks are not allowed in submissions")
        return errors

    try:
        st = full_path.stat()
    except OSError as e:
        errors.append(f"{path}: cannot stat file: {e}")
        return errors

    # Executable bit check.
    if st.st_mode & (stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH):
        errors.append(
            f"{path}: executable bit is set; submitted files must not be executable"
        )

    # Size checks.
    size = st.st_size
    if size > MAX_ANY_FILE_BYTES:
        errors.append(
            f"{path}: file is {size} bytes, exceeds hard cap of {MAX_ANY_FILE_BYTES} bytes"
        )

    return errors


# --- Main validation ---------------------------------------------------------


def validate(repo_root: Path, diff_lines: list[str]) -> list[str]:
    """Validate all name-status lines. Returns a list of error strings."""
    errors: list[str] = []
    game_ids = load_game_ids(repo_root)

    if not game_ids:
        errors.append(
            "cannot load game ids from submissions/games.toml; "
            "is the file present and valid TOML?"
        )
        return errors

    handles_seen: set[str] = set()
    entries: list[tuple[str, str, str | None]] = []

    for line in diff_lines:
        parsed = parse_name_status(line)
        if parsed is None:
            continue
        entries.append(parsed)

    if not entries:
        errors.append("no changed files found in diff; is this a submission PR?")
        return errors

    # Track weights totals per bot directory.
    weights_totals: dict[str, int] = {}
    required_files: dict[str, set[str]] = {}  # bot_dir -> set of required files seen

    for status, path, old_path in entries:
        # 1. No path traversal.
        if ".." in path.split("/"):
            errors.append(f"{path}: path contains '..' which is forbidden")
            continue

        # 2. Renames are forbidden entirely.
        if status == "R":
            errors.append(
                f"{path}: renames are not allowed in submission PRs "
                f"(renamed from {old_path})"
            )
            continue

        # 3. Copies are forbidden.
        if status == "C":
            errors.append(f"{path}: copied files are not allowed in submission PRs")
            continue

        # 4. Path must be under submissions/community/.
        if not path.startswith(COMMUNITY_PREFIX):
            errors.append(
                f"{path}: changes outside {COMMUNITY_PREFIX} are not allowed "
                "in a submission PR"
            )
            continue

        # 5. Split into handle/game/bot/file.
        split = split_submission_path(path)
        if split is None:
            errors.append(
                f"{path}: expected format "
                "submissions/community/<handle>/<game>/<bot>/<file>"
            )
            continue

        handle, game_id, bot_name, rel_file = split
        handles_seen.add(handle)
        bot_dir = f"{COMMUNITY_PREFIX}{handle}/{game_id}/{bot_name}"

        # 6. Game id must exist in games.toml.
        if game_id not in game_ids:
            errors.append(
                f"{path}: unknown game_id '{game_id}'; "
                f"valid ids are: {', '.join(sorted(game_ids))}"
            )
            continue

        # 7. Deletions: only allowed within your own handle's directory.
        #    (We enforce one-handle-per-PR below, so any deletion in this PR
        #    is within the submitter's own handle.)
        if status == "D":
            # Deletions are allowed within your own directory.
            continue

        # 8. Check the file is in the allowed set.
        allowed, reason = is_allowed_file(rel_file)
        if not allowed:
            errors.append(f"{path}: {reason}")
            continue

        # 9. Track required files.
        if bot_dir not in required_files:
            required_files[bot_dir] = set()
        if rel_file == "Cargo.lock":
            required_files[bot_dir].add("Cargo.lock")
        elif rel_file == "manifest.toml":
            required_files[bot_dir].add("manifest.toml")

        # 10. On-disk checks for added/modified files.
        if status in ("A", "M"):
            disk_errors = check_file_on_disk(repo_root, path)
            errors.extend(disk_errors)

            # 11. Weights size tracking.
            if rel_file.startswith("weights/"):
                full_path = repo_root / path
                if full_path.exists() and not full_path.is_symlink():
                    try:
                        size = full_path.stat().st_size
                    except OSError:
                        size = 0
                    if size > MAX_WEIGHT_FILE_BYTES:
                        errors.append(
                            f"{path}: weights file is {size} bytes, "
                            f"exceeds per-file limit of {MAX_WEIGHT_FILE_BYTES} bytes"
                        )
                    weights_totals[bot_dir] = weights_totals.get(bot_dir, 0) + size

    # 12. One handle per PR.
    if len(handles_seen) > 1:
        errors.append(
            f"multiple handles in one PR: {', '.join(sorted(handles_seen))}; "
            "each PR must touch exactly one handle directory"
        )

    # 13. Check weights totals.
    for bot_dir, total in weights_totals.items():
        if total > MAX_WEIGHT_TOTAL_BYTES:
            errors.append(
                f"{bot_dir}/weights/: total {total} bytes exceeds "
                f"limit of {MAX_WEIGHT_TOTAL_BYTES} bytes"
            )

    # 14. Check required files are present for each bot dir being added.
    #     Only enforce for bot dirs that have at least one Added file (new submissions).
    added_bot_dirs: set[str] = set()
    for status, path, _old in entries:
        if status == "A":
            split = split_submission_path(path)
            if split:
                handle, game_id, bot_name, _rel = split
                added_bot_dirs.add(f"{COMMUNITY_PREFIX}{handle}/{game_id}/{bot_name}")

    for bot_dir in added_bot_dirs:
        seen = required_files.get(bot_dir, set())
        missing = {"Cargo.lock", "manifest.toml"} - seen
        if missing:
            errors.append(
                f"{bot_dir}/: missing required file(s): {', '.join(sorted(missing))}"
            )

    return errors


def main() -> int:
    # Repo root is the directory containing .github/ (two levels up from here).
    script_path = Path(__file__).resolve()
    repo_root = script_path.parents[2]

    # Allow override via env for testing.
    root_env = os.environ.get("SUBMISSION_REPO_ROOT")
    if root_env:
        repo_root = Path(root_env).resolve()

    diff_lines = sys.stdin.read().splitlines()
    errors = validate(repo_root, diff_lines)

    if errors:
        print("Submission validation failed:", file=sys.stderr)
        for e in errors:
            print(f"  ERROR: {e}", file=sys.stderr)
        return 1

    print("Submission validation passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
