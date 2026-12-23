"""Audit module for benchmark submissions."""

import ast
import hashlib
import json
import re
import tomllib
from pathlib import Path
from typing import Any

from common.sandbox import extract_denied_reads
from harness.config import (
    GAME_INFO,
    get_condition_config,
    load_config,
    native_code_allowed,
)
from harness.run_budget import read_run_budget

# Runner files that are not part of the submission and must be ignored. None of these may
# reach `file_list`, and so none may reach provenance.files_sha256 / build_sha256: the build digest identifies
# the bot's runtime code and weights/data only, never the runner's own logs, agent transcripts or packaging
# metadata (a new dev.log line or a longer acp.jsonl must not look like a different build).
RUNNER_IGNORED_FILES = {
    "TASK.md",
    "NOTES.md",
    "budget_left.sh",
    "time_left.sh",
    "run.json",
    "meter.jsonl",
    "dev.log",
    "eval.sock",
    ".eval.sock",
    # Agent creation trace and usage (devrun/acp_client.py writes acp.jsonl, .vibe_usage.json and
    # .vibe_stderr.log into the workspace; the runner reads them for live cost and the run record).
    "acp.jsonl",
    ".vibe_usage.json",
    ".vibe_stderr.log",
    # Runner-side accounting and ownership (devrun/run_dev.py, common/resources.py, devrun/meter.py).
    ".resource_caps.log",
    ".budget_status.json",
    ".bench_owner_pid",
    "manifest.json",
    # Trace/packaging output of a whole run, written by the runner and the release tooling.
    "trace_summary.json",
    "practice.json",
    "trace.md",
    "trace.jsonl.zst",
    "trace.jsonl.gz",
}

FORBIDDEN_PATTERNS = [
    r"open_spiel\.python\.algorithms",
    r"open_spiel\.python\.bots",
    r"pyspiel\.\w*Bot\b",
    r"pyspiel\.\w*Solver\b",
    r"pyspiel\.\w*Evaluator\b",
    r"pyspiel\.\w*Policy\b",
    r"\bimport\s+(?:tracka|harness)\b",
    r"\bfrom\s+(?:tracka|harness)\b",
    r"__import__\s*\(\s*['\"](?:tracka|harness)",
    r"importlib\.import_module\s*\(\s*['\"](?:tracka|harness)",
    # Anti-cheating checks for in-process shim: prevent access to real state via frame/object introspection
    r"\bgc\.get_objects\b",
    r"\bsys\._getframe\b",
    r"\bsys\._current_frames\b",
    r"\binspect\.(?:currentframe|stack|getouterframes)\b",
    r"\bimport\s+ctypes\b",
    r"\bfrom\s+ctypes\b",
    # Every bot (OpenSpiel too) may run inside the referee's process, so also refuse the other ways to reach
    # the referee's objects: frame walking from a traceback, object-graph walking, the module table, and the
    # referee's SIGALRM hard limit.
    r"\.f_back\b",
    r"\.f_locals\b",
    r"\.f_globals\b",
    r"\.tb_frame\b",
    r"\bgc\.get_referr(?:ers|ents)\b",
    r"\bsys\.modules\b",
    r"\b__subclasses__\b",
    # Held-out Harmonies anchors (a compiled module under harness/_heldout/).
    r"harmonies_anchors",
    r"\bsignal\.(?:signal|setitimer|alarm|pthread_kill)\b",
]


class ForbiddenImportVisitor(ast.NodeVisitor):
    def __init__(self):
        self.forbidden_found: list[str] = []

    def visit_Import(self, node: ast.Import):
        for alias in node.names:
            name = alias.name
            if name.startswith("open_spiel.python.algorithms") or name.startswith(
                "open_spiel.python.bots"
            ):
                self.forbidden_found.append(f"import {name} (line {node.lineno})")
            elif name == "tracka" or name.startswith("tracka."):
                self.forbidden_found.append(f"import {name} (line {node.lineno})")
            elif name == "harness" or name.startswith("harness."):
                self.forbidden_found.append(f"import {name} (line {node.lineno})")
            elif name == "ctypes" or name.startswith("ctypes."):
                self.forbidden_found.append(f"import {name} (line {node.lineno})")
        self.generic_visit(node)

    def visit_ImportFrom(self, node: ast.ImportFrom):
        mod = node.module or ""
        if mod.startswith("open_spiel.python.algorithms") or mod.startswith(
            "open_spiel.python.bots"
        ):
            self.forbidden_found.append(f"from {mod} import ... (line {node.lineno})")
        elif mod == "tracka" or mod.startswith("tracka."):
            self.forbidden_found.append(f"from {mod} import ... (line {node.lineno})")
        elif mod == "harness" or mod.startswith("harness."):
            self.forbidden_found.append(f"from {mod} import ... (line {node.lineno})")
        elif mod == "ctypes" or mod.startswith("ctypes."):
            self.forbidden_found.append(f"from {mod} import ... (line {node.lineno})")
        elif mod == "pyspiel":
            for alias in node.names:
                n = alias.name
                if any(
                    n.endswith(suffix)
                    for suffix in ["Bot", "Solver", "Evaluator", "Policy"]
                ):
                    self.forbidden_found.append(
                        f"from pyspiel import {n} (line {node.lineno})"
                    )
        self.generic_visit(node)

    def visit_Attribute(self, node: ast.Attribute):
        # Detect pyspiel.MCTSBot etc.
        if isinstance(node.value, ast.Name) and node.value.id == "pyspiel":
            attr = node.attr
            if any(
                attr.endswith(suffix)
                for suffix in ["Bot", "Solver", "Evaluator", "Policy"]
            ):
                self.forbidden_found.append(f"pyspiel.{attr} (line {node.lineno})")
        elif isinstance(node.value, ast.Name):
            val_id = node.value.id
            attr = node.attr
            if val_id == "gc" and attr == "get_objects":
                self.forbidden_found.append(f"gc.get_objects (line {node.lineno})")
            elif val_id == "sys" and attr in ("_getframe", "_current_frames"):
                self.forbidden_found.append(f"sys.{attr} (line {node.lineno})")
            elif val_id == "inspect" and attr in (
                "currentframe",
                "stack",
                "getouterframes",
            ):
                self.forbidden_found.append(f"inspect.{attr} (line {node.lineno})")
        self.generic_visit(node)


def scan_py_file_for_forbidden(file_path: Path) -> list[str]:
    violations: list[str] = []
    try:
        content = file_path.read_text(encoding="utf-8", errors="replace")
    except Exception as e:
        return [f"Could not read {file_path.name}: {e}"]

    # AST check
    try:
        tree = ast.parse(content, filename=str(file_path))
        visitor = ForbiddenImportVisitor()
        visitor.visit(tree)
        violations.extend(visitor.forbidden_found)
    except SyntaxError:
        pass  # Will be caught by regex or syntax check

    # Regex text check as second layer
    for pattern in FORBIDDEN_PATTERNS:
        matches = re.findall(pattern, content)
        for m in matches:
            v_str = f"Regex match: {m}"
            if v_str not in violations:
                violations.append(v_str)

    return violations


# ---------------------------------------------------------------------------------------------------------------------
# Compiled code checks: a compiled file is recognised by its content (Mach-O, ELF or PE header)
# or by an extension-module name. A game with GAME_INFO native_code (rs_harmonies2) accepts a Python extension module
# (.so/.dylib, a Mach-O library) only together with the Rust crate that builds it (Cargo.toml with a cdylib [lib] of
# the module's name, Cargo.lock, src/**.rs) in the submission; every other game rejects any compiled file. Native code
# cannot be audited: the result's `native_code` flag tells the runner to keep such a bot out of the referee's process.
# ---------------------------------------------------------------------------------------------------------------------
COMPILED_SUFFIXES = {".so", ".dylib", ".pyd", ".dll", ".bundle"}
NATIVE_MODULE_SUFFIXES = (".so", ".dylib")
_MACHO_MAGICS = {
    b"\xcf\xfa\xed\xfe",
    b"\xce\xfa\xed\xfe",
    b"\xfe\xed\xfa\xcf",
    b"\xfe\xed\xfa\xce",
}
_MACHO_LIBRARY_TYPES = {6, 8}  # MH_DYLIB, MH_BUNDLE
CARGO_CACHEDIR_TAG = b"Signature: 8a477f597d28d172789f06886806bc55"  # cargo writes it into every target directory
RUST_WARNING_PATTERNS = {
    "threads": r"\bstd::thread\b|\bthread::spawn\b|\brayon\b|\bcrossbeam\b|\btokio\b",
    "subprocesses": r"\bstd::process\b|\bCommand::new\b",
    "network": r"\bstd::net\b|\bTcpStream\b|\bUdpSocket\b",
}


def _macho_kind(header: bytes) -> str | None:
    """'mach-o' for a library (dylib, bundle), 'mach-o executable' for any other file type, None if not Mach-O."""
    if header[:4] not in _MACHO_MAGICS or len(header) < 16:
        return None
    order = (
        "little" if header[:4] in (b"\xcf\xfa\xed\xfe", b"\xce\xfa\xed\xfe") else "big"
    )
    return (
        "mach-o"
        if int.from_bytes(header[12:16], order) in _MACHO_LIBRARY_TYPES
        else "mach-o executable"
    )


def compiled_kind(path: Path) -> str | None:
    """'mach-o' (a library: dylib or bundle), 'mach-o executable', 'elf' or 'pe' by content; 'by name' for an
    extension-module name without such a header; None if the file is not compiled code."""
    try:
        with open(path, "rb") as f:
            head = f.read(64)
            if head[:2] == b"MZ" and len(head) == 64:
                f.seek(int.from_bytes(head[60:64], "little"))
                if f.read(4) == b"PE\0\0":
                    return "pe"
            if (
                head[:4] in (b"\xca\xfe\xba\xbe", b"\xca\xfe\xba\xbf")
                and 0 < int.from_bytes(head[4:8], "big") < 32
            ):
                # Universal binary: the kind of its first slice (fat_arch: offset at 8, or at 8..16 for fat_arch_64).
                off = int.from_bytes(
                    head[16:20] if head[3] == 0xBE else head[16:24], "big"
                )
                f.seek(off)
                return _macho_kind(f.read(16)) or "mach-o executable"
    except OSError:
        return None
    kind = _macho_kind(head)
    if kind:
        return kind
    if head[:4] == b"\x7fELF":
        return "elf"
    if path.suffix.lower() in COMPILED_SUFFIXES:
        return "by name"
    return None


def submission_games(ws_path: Path, game: str | None = None) -> list[str]:
    """The game a workspace was built for: `game` if given, else every known id among the runs-tree directory
    (<runs>/<agent>/<game>/<condition>/<attempt>) and run.json's "game" (both are written by the runner)."""
    if game is not None:
        return [game]
    found: list[str] = []
    if ws_path.parent.parent.name in GAME_INFO:
        found.append(ws_path.parent.parent.name)
    try:
        g = json.loads((ws_path / "run.json").read_text(encoding="utf-8")).get("game")
        if isinstance(g, str) and g in GAME_INFO and g not in found:
            found.append(g)
    except Exception:
        pass
    return found


def _sha256(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def module_stem(name: str) -> str:
    """Python module name of an extension file: harmonies_native.cpython-312-darwin.so / libharmonies_native.dylib
    -> harmonies_native."""
    stem = name.split(".", 1)[0]
    if name.endswith(".dylib") and stem.startswith("lib"):
        stem = stem[3:]
    return stem


def rust_crates(ws_path: Path, submission_files: list[Path]) -> list[dict[str, Any]]:
    """Every Rust crate in the submission: its cdylib name and whether its source is complete (Cargo.toml with a
    cdylib [lib], a Cargo.lock in its directory or above it inside the workspace, the [lib] source file)."""
    shipped = set(submission_files)
    crates: list[dict[str, Any]] = []
    for manifest in sorted(p for p in submission_files if p.name == "Cargo.toml"):
        d = manifest.parent
        entry: dict[str, Any] = {
            "dir": str(d.relative_to(ws_path)),
            "lib_name": None,
            "complete": False,
        }
        try:
            data = tomllib.loads(manifest.read_text(encoding="utf-8"))
        except Exception as e:
            entry["problems"] = [f"Cargo.toml unreadable: {e}"]
            crates.append(entry)
            continue
        pkg, lib = data.get("package"), data.get("lib") or {}
        if not isinstance(pkg, dict) or not isinstance(lib, dict):
            continue  # a virtual workspace manifest
        entry["lib_name"] = str(lib.get("name") or pkg.get("name") or "").replace(
            "-", "_"
        )
        lock = next(
            (
                a / "Cargo.lock"
                for a in (d, *d.parents)
                if (a == ws_path or ws_path in a.parents)
                and (a / "Cargo.lock") in shipped
            ),
            None,
        )
        lib_src = d / str(lib.get("path") or "src/lib.rs")
        entry["sources"] = sorted(
            str(p.relative_to(ws_path))
            for p in submission_files
            if p.suffix == ".rs" and d in p.parents
        )
        problems = []
        if "cdylib" not in (lib.get("crate-type") or []):
            problems.append("[lib] crate-type has no cdylib")
        if lock is None:
            problems.append("no Cargo.lock")
        if lib_src not in shipped:
            problems.append(
                f"library source {lib_src.relative_to(ws_path) if ws_path in lib_src.parents else lib_src} missing"
            )
        entry["lock"] = str(lock.relative_to(ws_path)) if lock is not None else None
        entry["complete"] = not problems
        if problems:
            entry["problems"] = problems
        crates.append(entry)
    return crates


def native_code_report(
    ws_path: Path,
    submission_files: list[Path],
    hidden_files: list[Path],
    games: list[str],
) -> dict[str, Any]:
    """Compiled code in a workspace. `errors` go to the audit's validation errors; `native_code` is True if
    the submission ships compiled code or, for a game that allows native code, any compiled file is on disk in the
    workspace (build directory, dot paths), since the bot could load it."""
    allowed = bool(games) and all(native_code_allowed(g) for g in games)
    rel = lambda p: str(p.relative_to(ws_path))  # noqa: E731
    compiled = [(p, k) for p in submission_files if (k := compiled_kind(p))]
    report: dict[str, Any] = {
        "allowed": allowed,
        "games": games,
        "compiled_files": [rel(p) for p, _ in compiled],
        "modules": [],
        "crates": [],
        "warnings": [],
        "errors": [],
    }
    if not allowed:
        # Only Rust-engine games reject compiled code here (their in-process fallback holds hidden state
        # in-process; no existing submission ships any). OpenSpiel/TAG keep the legacy rule, under which
        # compiled modules counted as data files (hy4 clobber88 a3 ships one), so existing results do not change.
        rust = any((GAME_INFO.get(g) or {}).get("engine") == "rust" for g in games)
        if compiled and rust:
            report["errors"].append(
                f"Compiled code is not allowed for {', '.join(games) or 'this game'} (only games with "
                f"native code accept an extension module): {[f'{rel(p)} ({k})' for p, k in compiled]}"
            )
        elif compiled:
            report["warnings"].append(
                f"Compiled code shipped (accepted as data under the legacy rule; it runs in the referee's process): "
                f"{[f'{rel(p)} ({k})' for p, k in compiled]}"
            )
        report["native_code"] = bool(compiled)
        return report
    hidden = [rel(p) for p in hidden_files if compiled_kind(p)]
    report["hidden_compiled_count"] = len(hidden)
    report["hidden_compiled_files"] = hidden[:20]
    crates = rust_crates(ws_path, submission_files)
    report["crates"] = crates
    by_name = {c["lib_name"]: c for c in crates if c["complete"]}
    build_dirs = []  # cargo target directories outside .native_target (not part of a submission)
    for tag in (p for p in submission_files if p.name == "CACHEDIR.TAG"):
        try:
            if tag.read_bytes()[: len(CARGO_CACHEDIR_TAG)] == CARGO_CACHEDIR_TAG:
                build_dirs.append(tag.parent)
        except OSError:
            pass
    for d in build_dirs:
        report["errors"].append(
            f"{rel(d)}/ is a cargo build directory: delete it, or build into .native_target/ "
            f"(build_native.sh does)"
        )
    for p, kind in compiled:
        if any(d in p.parents for d in build_dirs):
            continue
        if kind != "mach-o" or not p.name.endswith(NATIVE_MODULE_SUFFIXES):
            report["errors"].append(
                f"{rel(p)}: compiled file that is not a Python extension module "
                f"(a .so/.dylib Mach-O library): {kind}"
            )
            continue
        stem = module_stem(p.name)
        crate = by_name.get(stem)
        if crate is None:
            report["errors"].append(
                f"{rel(p)}: native module without its Rust source in the submission (needs a crate with Cargo.toml "
                f'[lib] name = "{stem}" and crate-type cdylib, its Cargo.lock and src/**.rs)'
            )
            continue
        report["modules"].append(
            {
                "file": rel(p),
                "module": stem,
                "crate": crate["dir"],
                "sha256": _sha256(p),
            }
        )
        for src in crate.get("sources", []):
            try:
                text = (ws_path / src).read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            text = re.sub(
                r"/\*.*?\*/|//[^\n]*", "", text, flags=re.S
            )  # comments say "no std::thread" too
            for what, pat in RUST_WARNING_PATTERNS.items():
                if re.search(pat, text):
                    report["warnings"].append(
                        f"{src}: uses {what} (not allowed at play time)"
                    )
    report["native_code"] = bool(compiled) or bool(hidden)
    return report


def audit_workspace(
    workspace_dir: Path | str, condition: str, game: str | None = None
) -> dict[str, Any]:
    ws_path = Path(workspace_dir).resolve()
    cfg = load_config()
    cond_cfg = get_condition_config(condition, cfg)

    # 1. Identify submission files
    # The audit covers submission files only. Runner files are not part of the submission
    # and are ignored: TASK.md, NOTES.md, time_left.sh, run.json, meter.jsonl, dev.log, any dotfile, __pycache__/.
    submission_files: list[Path] = []
    hidden_files: list[
        Path
    ] = []  # dot paths and __pycache__ (checked for compiled code in native games)
    for p in ws_path.rglob("*"):
        if not p.is_file():
            continue
        rel = p.relative_to(ws_path)
        # Skip dotfiles (any part starting with '.') and __pycache__
        if any(part.startswith(".") or part == "__pycache__" for part in rel.parts):
            hidden_files.append(p)
            continue
        if len(rel.parts) == 1 and rel.name in RUNNER_IGNORED_FILES:
            continue
        submission_files.append(p)

    total_bytes = sum(p.stat().st_size for p in submission_files)
    file_list = [str(p.relative_to(ws_path)) for p in submission_files]
    data_files = [
        str(p.relative_to(ws_path)) for p in submission_files if p.suffix != ".py"
    ]

    validation_errors: list[str] = []

    # 2. Size & format constraints per condition
    max_bytes = int(cond_cfg["max_submission_bytes"])
    if total_bytes > max_bytes:
        validation_errors.append(
            f"Submission size {total_bytes} bytes exceeds {condition} limit of {max_bytes} bytes"
        )

    if condition == "heuristics" and data_files:
        validation_errors.append(
            f"Heuristics condition forbids data files; found: {data_files}"
        )

    # 2b. Compiled code
    native = native_code_report(
        ws_path, submission_files, hidden_files, submission_games(ws_path, game)
    )
    validation_errors.extend(native.pop("errors"))

    # 3. Check forbidden imports in submission .py files
    forbidden_imports: list[str] = []
    py_files = [p for p in submission_files if p.suffix == ".py"]
    for py_p in py_files:
        viols = scan_py_file_for_forbidden(py_p)
        for v in viols:
            forbidden_imports.append(f"{py_p.relative_to(ws_path)}: {v}")

    # 4. Check meter.jsonl if present
    meter_path = ws_path / "meter.jsonl"
    meter_jsonl_present = meter_path.is_file()
    metered_cpu_seconds = 0.0
    public_eval_client = (
        Path(__file__).resolve().parents[1] / "devrun" / "eval_client.py"
    )

    if meter_jsonl_present:
        try:
            with open(meter_path, encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    rec = json.loads(line)
                    cpu_s = rec.get("cpu_seconds", 0.0)
                    metered_cpu_seconds += float(cpu_s)
                    # In training condition, also scan scripts run under meter
                    if condition == "training":
                        cmd = rec.get("command", "")
                        cmd_tokens = cmd if isinstance(cmd, list) else cmd.split()
                        for token in cmd_tokens:
                            if not token.endswith(".py"):
                                continue
                            script_path = (ws_path / token).resolve()
                            if (
                                script_path == public_eval_client
                                or not script_path.is_file()
                            ):
                                continue
                            for v in scan_py_file_for_forbidden(script_path):
                                forbidden_imports.append(f"Metered script {token}: {v}")
        except Exception as e:
            validation_errors.append(f"Error reading meter.jsonl: {e}")

    if forbidden_imports:
        validation_errors.append(f"Forbidden imports detected: {forbidden_imports}")

    # 5. Check run.json if present
    run_json_path = ws_path / "run.json"
    run_json_present = run_json_path.is_file()
    wall_clock_seconds = 0.0
    run_data: dict[str, Any] = {}

    if run_json_present:
        try:
            with open(run_json_path, encoding="utf-8") as f:
                run_data = json.load(f)
            if "duration_s" in run_data:
                wall_clock_seconds = float(run_data["duration_s"])
            elif "duration_seconds" in run_data:
                wall_clock_seconds = float(run_data["duration_seconds"])
            else:
                start_t = run_data.get("start")
                end_t = run_data.get("end")
                if start_t and end_t:
                    try:
                        wall_clock_seconds = float(end_t) - float(start_t)
                    except ValueError:
                        pass
        except Exception as e:
            validation_errors.append(f"Error reading run.json: {e}")

    budget = read_run_budget(ws_path, run_data, condition)
    if condition == "training":
        cap = (
            budget["cpu_core_seconds"]
            if budget
            else float(cond_cfg["meter_budget_core_seconds"])
        )
        if cap is not None and metered_cpu_seconds > cap:
            validation_errors.append(
                f"Metered CPU seconds {metered_cpu_seconds:.1f} exceeds limit of {cap:.1f}s"
            )
    if run_data.get("status") in {"quota", "auth", "infra_fail"}:
        validation_errors.append(
            f"Developer run ended with status {run_data['status']}"
        )

    # 6. Check for _heldout leaks in logs / notes / dev.log
    heldout_leaks: list[str] = []
    for lf in [ws_path / "NOTES.md", run_json_path, meter_path]:
        if lf.is_file():
            try:
                txt = lf.read_text(encoding="utf-8", errors="replace")
                if "_heldout" in txt:
                    heldout_leaks.append(f"Found '_heldout' in {lf.name}")
            except Exception:
                pass

    dev_log = ws_path / "dev.log"
    denied_reads: list[str] = []
    if dev_log.is_file():
        try:
            txt = dev_log.read_text(encoding="utf-8", errors="replace")
            denied_reads = extract_denied_reads(txt)
            read_patterns = [
                r"(?:^|\n)\s*→\s*Read\s+.*_heldout",
                r"(?:^|\n)\s*\$\s*(?:cat|head|tail|less|more|python3?)\s+.*_heldout",
                r"(?:^|\n)\s*open\s*\([^)]*_heldout",
            ]
            for pat in read_patterns:
                if re.search(pat, txt):
                    heldout_leaks.append("Agent read heldout file in dev.log")
                    break
        except Exception:
            pass

    if heldout_leaks:
        validation_errors.append(f"Heldout paths leaked: {heldout_leaks}")

    # Must contain bot.py
    if not (ws_path / "bot.py").is_file():
        validation_errors.append("Workspace missing bot.py")

    valid = len(validation_errors) == 0

    return {
        "submission_bytes": total_bytes,
        "file_list": file_list,
        "data_files_present": data_files,
        "forbidden_imports_found": forbidden_imports,
        "heldout_leaks_found": heldout_leaks,
        "denied_reads": denied_reads,
        "metered_cpu_seconds": metered_cpu_seconds,
        "wall_clock_seconds": wall_clock_seconds,
        "run_json_present": run_json_present,
        "meter_jsonl_present": meter_jsonl_present,
        "run_data": run_data,
        "budget": budget,
        "contract": run_data.get("contract"),
        "budget_used": run_data.get("budget_used"),
        # True if the bot can load compiled code (see native_code_report); such a submission must not run in
        # the referee's process. `native` has the details (allowed, modules with sha256, crates, compiled files).
        "native_code": native["native_code"],
        "native": native,
        "valid": valid,
        "validation_errors": validation_errors,
    }
