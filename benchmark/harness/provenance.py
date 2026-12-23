#!/usr/bin/env python3
"""Build provenance for score files and league entries .

A submission id (`<agent>/<condition>/a<k>`) is a *logical* name: the same id has named several
different physical builds in different `runs*` directories (the inventory found 75 such ids, one
with 82 builds), and score files used to carry neither the workspace path nor a content hash, so a
later batch could silently overwrite an earlier score. Everything written by score.py and league.py
therefore records, for every measured build:

- ``submission_path``: workspace path relative to the repo root;
- ``run_id``: a stable id for the physical build (``<agent>/<game>/<condition>/<attempt>@<build8>``);
- ``run_json``: the identifying fields of the workspace's run.json;
- ``files_sha256``: sha256 of every audited submission file (the mapping league.py has always
  computed for its entrants);
- ``build_sha256``: one digest over that mapping; this, not the id, identifies the build.

The same helpers are used by score.py and league.py so a score file and a league entry for the same
workspace carry byte-identical ``files_sha256`` mappings.
"""

from __future__ import annotations

import hashlib
import json
import os
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent

# run.json fields that identify the run a build came from. `contract` and `protocol` are both kept
# when present (older cohorts wrote one, newer ones the other); `isolation` is absent in older
# records, and some cohorts record the same fact as a `sandboxed` boolean instead, so both are kept.
RUN_JSON_FIELDS = (
    "agent",
    "game",
    "condition",
    "attempt",
    "status",
    "contract",
    "protocol",
    "isolation",
    "sandboxed",
)


def files_sha256(workspace: Path | str, file_list: Iterable[str]) -> dict[str, str]:
    """sha256 of every audited submission file, keyed by its path inside the workspace.

    ``file_list`` is ``audit_workspace(...)["file_list"]``: the submission files only, runner files
    (TASK.md, run.json, meter.jsonl, ...) excluded. league.py has always hashed exactly these files;
    both league.py and score.py now call this function.
    """
    ws = Path(workspace)
    return {
        name: hashlib.sha256((ws / name).read_bytes()).hexdigest()
        for name in sorted(file_list)
    }


def build_sha256(files_sha: Mapping[str, str] | None) -> str | None:
    """One digest for a whole build: sha256 over its sorted (path, file sha256) pairs.

    Returns None when the mapping is missing or empty (a legacy record with no content hash), so
    callers can distinguish "unknown build" from a real hash.
    """
    if not files_sha:
        return None
    h = hashlib.sha256()
    for name in sorted(files_sha):
        h.update(name.encode("utf-8"))
        h.update(b"\0")
        h.update(str(files_sha[name]).encode("ascii"))
        h.update(b"\n")
    return h.hexdigest()


def build_id(files_sha: Mapping[str, str] | None, length: int = 8) -> str | None:
    """First ``length`` hex characters of build_sha256 (used to make entrant ids unique)."""
    sha = build_sha256(files_sha)
    return sha[:length] if sha else None


def submission_relpath(workspace: Path | str) -> str:
    """Workspace path relative to the repo root, POSIX separators.

    Symlinks are not resolved: a run reached through a repo-internal link is reported under the
    path it was invoked with. A workspace outside the repo still gets a relative path (with ``..``)
    so the record never depends on the machine's absolute layout.
    """
    p = Path(os.path.abspath(os.fspath(workspace)))
    try:
        rel = os.path.relpath(p, REPO_ROOT)
    except (
        ValueError
    ):  # different drive (Windows); keep an absolute path rather than fail
        return p.as_posix()
    return Path(rel).as_posix()


def read_run_json(workspace: Path | str) -> dict[str, Any]:
    """Best-effort read of ``<workspace>/run.json``; {} when missing or unreadable."""
    path = Path(workspace) / "run.json"
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8", errors="replace"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def run_json_fields(run_data: Mapping[str, Any] | None) -> dict[str, Any]:
    """The identifying run.json fields, present ones only (no None / empty values)."""
    if not run_data:
        return {}
    out: dict[str, Any] = {}
    for key in RUN_JSON_FIELDS:
        value = run_data.get(key)
        if value is not None and value != "":
            out[key] = value
    return out


def normalize_attempt(value: Any, fallback: str) -> str:
    """'1'/1/'a1' -> 'a1'; anything already non-numeric is kept verbatim."""
    if value is None:
        return fallback
    text = str(value)
    if text.startswith("a"):
        return text
    return f"a{text}"


def entrant_identity(
    workspace: Path | str,
    run_data: Mapping[str, Any] | None,
    agent_fallback: str,
    condition_fallback: str,
    attempt_fallback: str,
) -> tuple[str, str, str]:
    """(agent, condition, attempt) as the run.json declares them, with directory fallbacks.

    run.json wins when present: two physical directories whose run.json claim the same logical run
    must collide on the id so league.py can refuse (or disambiguate with --unique-ids) instead of
    silently treating them as separate entrants.
    """
    data = run_data or {}
    agent = str(data.get("agent") or agent_fallback)
    condition = str(data.get("condition") or condition_fallback)
    attempt = normalize_attempt(data.get("attempt"), attempt_fallback)
    return agent, condition, attempt


def build_provenance(
    workspace: Path | str,
    file_list: Iterable[str],
    run_data: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """The full provenance record written into a score file or a league entrant entry."""
    files_sha = files_sha256(workspace, file_list)
    sha = build_sha256(files_sha)
    fields = run_json_fields(run_data)
    agent = fields.get("agent")
    game = fields.get("game")
    condition = fields.get("condition")
    attempt = fields.get("attempt")
    if agent and game and condition and attempt:
        base = f"{agent}/{game}/{condition}/{normalize_attempt(attempt, str(attempt))}"
    else:
        base = submission_relpath(workspace)
    run_id = f"{base}@{sha[:8]}" if sha else base
    return {
        "submission_path": submission_relpath(workspace),
        "run_id": run_id,
        "run_json": fields,
        "files_sha256": files_sha,
        "build_sha256": sha,
    }
