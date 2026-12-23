"""`arena check` and `arena package` for one submission directory <...>/<handle>/<game_id>/<bot>."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import re
import statistics
import subprocess
import time
import tomllib
from importlib.metadata import version
from pathlib import Path

from arena import host, play

BUILD_SCRIPT = Path(__file__).resolve().parent / "build_submission.sh"
MANIFEST_REQUIRED = {
    "slug",
    "version",
    "contributor",
    "game",
    "rules_digest",
    "interface_version",
    "entry_point",
    "source_license",
    "weight_license",
    "method",
    "resource_mode",
    "built_with",
}
MANIFEST_OPTIONAL = {"parent_digest"}
DIGEST = re.compile(r"sha256:[0-9a-f]{64}")
CHECK_SEED = 20261223


def sha256(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


def rules_digest(game: str) -> str:
    """Identifies the rules a bot was written for: the engine's game definition, plus the rules text if any."""
    entry = play.game_entry(game)
    keys = ("engine", "game_string", "rust_name", "rust_config")
    body = json.dumps(
        {"game": game, **{k: entry[k] for k in keys if k in entry}}, sort_keys=True
    ).encode()
    if "rules" in entry:
        rules = play.BENCHMARK / "rust_games" / entry["rules"]
        body += rules.read_bytes() if rules.is_file() else b""
    return sha256(body)


def submission_files(directory: Path) -> list[Path]:
    """Every file in the submission except build output, as relative paths."""
    out = []
    for p in sorted(directory.rglob("*")):
        rel = p.relative_to(directory)
        if rel.parts[0] in ("target", "dist") or rel.name == ".DS_Store":
            continue
        if p.is_symlink() or not p.is_dir():
            out.append(rel)
    return out


def _pr_rules():
    path = play.REPO / ".github" / "scripts" / "check_submission.py"
    spec = importlib.util.spec_from_file_location("check_submission", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def check_files(directory: Path) -> list[str]:
    """The same allowlist and size limits as the pull-request check."""
    rules = _pr_rules()
    errors, weights = [], 0
    for rel in submission_files(directory):
        path = directory / rel
        allowed, reason = rules.is_allowed_file(rel.as_posix())
        if path.is_symlink():
            errors.append(f"{rel}: symlinks are not allowed")
            continue
        if not allowed:
            errors.append(f"{rel}: {reason}")
        st = path.stat()
        if st.st_mode & 0o111:
            errors.append(f"{rel}: executable bit is set")
        if st.st_size > rules.MAX_ANY_FILE_BYTES:
            errors.append(
                f"{rel}: {st.st_size} bytes exceeds {rules.MAX_ANY_FILE_BYTES}"
            )
        if rel.parts[0] == "weights":
            weights += st.st_size
            if st.st_size > rules.MAX_WEIGHT_FILE_BYTES:
                errors.append(
                    f"{rel}: weights file exceeds {rules.MAX_WEIGHT_FILE_BYTES} bytes"
                )
    if weights > rules.MAX_WEIGHT_TOTAL_BYTES:
        errors.append(
            f"weights/: {weights} bytes exceeds {rules.MAX_WEIGHT_TOTAL_BYTES}"
        )
    for name in ("Cargo.toml", "Cargo.lock", "manifest.toml", "src/lib.rs"):
        if not (directory / name).is_file():
            errors.append(f"{name}: missing")
    return errors


def read_manifest(directory: Path) -> dict:
    path = directory / "manifest.toml"
    if not path.is_file() or path.stat().st_size > 16 << 10:
        raise play.ArenaError("manifest.toml is missing or larger than 16 KiB")
    try:
        return tomllib.loads(path.read_text("utf-8"))
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as e:
        raise play.ArenaError(f"manifest.toml: {e}") from e


def check_manifest(directory: Path) -> list[str]:
    handle, game, bot = directory.parts[-3:]
    m = read_manifest(directory)
    errors = [f"missing key {k}" for k in sorted(MANIFEST_REQUIRED - m.keys())]
    errors += [
        f"unknown key {k}"
        for k in sorted(m.keys() - MANIFEST_REQUIRED - MANIFEST_OPTIONAL)
    ]
    if errors:
        return errors

    def expect(ok: bool, message: str) -> None:
        if not ok:
            errors.append(message)

    expect(m["slug"] == bot, f"slug must equal the bot directory name {bot!r}")
    expect(
        m["contributor"] == handle,
        f"contributor must equal the handle directory {handle!r}",
    )
    expect(m["game"] == game, f"game must equal the game directory {game!r}")
    expect(
        bool(re.fullmatch(r"\d+\.\d+\.\d+", str(m["version"]))),
        "version must be MAJOR.MINOR.PATCH",
    )
    expect(
        m["interface_version"] == host.ABI_VERSION,
        f"interface_version must be {host.ABI_VERSION}",
    )
    expect(m["entry_point"] == "src/lib.rs", 'entry_point must be "src/lib.rs"')
    expect(
        m["rules_digest"] == rules_digest(game),
        f"rules_digest must be {rules_digest(game)}",
    )
    for key in ("source_license", "weight_license", "method"):
        expect(
            isinstance(m[key], str) and 0 < len(m[key]) <= 2000,
            f"{key} must be a non-empty string",
        )
    has_weights = any(p.parts[0] == "weights" for p in submission_files(directory))
    if has_weights:
        expect(
            m["weight_license"] != "none",
            "weight_license must name a license when weights/ exists",
        )
    reported = m["built_with"]
    expect(
        isinstance(reported, dict)
        and set(reported) == {"model", "tool"}
        and all(isinstance(v, str) and 0 < len(v) <= 200 for v in reported.values()),
        "[built_with] needs exactly model and tool",
    )
    if "parent_digest" in m:
        expect(
            bool(DIGEST.fullmatch(str(m["parent_digest"]))),
            "parent_digest must be sha256:<64 hex>",
        )
    with open(play.BENCHMARK / "config.toml", "rb") as f:
        conditions = tomllib.load(f)["conditions"]
    mode = m["resource_mode"]
    if mode not in conditions:
        errors.append(f"resource_mode must be one of {', '.join(conditions)}")
    else:
        size = sum(
            (directory / p).stat().st_size
            for p in submission_files(directory)
            if p.parts[0] in ("src", "weights")
        )
        limit = conditions[mode]["max_submission_bytes"]
        expect(
            size <= limit, f"src/ and weights/ are {size} bytes; {mode} allows {limit}"
        )
    return errors


def build(directory: Path) -> Path:
    done = subprocess.run(
        ["sh", str(BUILD_SCRIPT), str(directory)],
        capture_output=True,
        text=True,
        timeout=900,
        errors="replace",
        check=False,
    )
    if done.returncode:
        raise play.ArenaError("build failed:\n" + (done.stdout + done.stderr)[-4000:])
    return directory / "dist" / f"{directory.name}.wasm"


class Report:
    def __init__(self, verbose: bool = True):
        self.verbose = verbose
        self.stages: list[dict] = []

    def add(self, name: str, status: str, detail: str = "") -> bool:
        self.stages.append({"name": name, "status": status, "detail": detail})
        if self.verbose:
            print(
                f"{status.upper():4}  {name}{': ' + detail if detail else ''}",
                flush=True,
            )
        return status != "fail"

    @property
    def ok(self) -> bool:
        return all(s["status"] != "fail" for s in self.stages)


def _fixtures(adapter, limits, module) -> tuple[bool, str]:
    """Positions from random playouts, each given to a fresh instance, so one bad answer is pinned to one input."""
    lines = play.positions(adapter, limits, 3, CHECK_SEED)
    flat = [p for line in lines for p in line]
    picked = flat[:: max(1, len(flat) // 24)]
    picked += [min(flat, key=lambda p: len(p[1])), max(flat, key=lambda p: len(p[1]))]
    player = play.Player("bot", module)
    for n, (obs, legal, _seat) in enumerate(picked):
        try:
            play.Seat(player, CHECK_SEED + n, limits).choose(obs, legal)
        except host.BotFault as e:
            return (
                False,
                f"position {n} ({len(legal)} legal actions): {e.kind}: {e.message}",
            )
    return (
        True,
        f"{len(picked)} positions: legal, no trap, within {limits['move_time_s']}s",
    )


def _determinism(adapter, limits, module) -> tuple[bool, str]:
    line = play.positions(adapter, limits, 1, CHECK_SEED + 100)[0][:12]

    def run() -> list[int]:
        seat = play.Seat(play.Player("bot", module), CHECK_SEED, limits)
        return [seat.choose(obs, legal) for obs, legal, _ in line]

    first, second = run(), run()
    if first != second:
        at = next(i for i, (a, b) in enumerate(zip(first, second)) if a != b)
        return (
            False,
            f"same seed and inputs gave different actions at decision {at}: {first[at]} then {second[at]}",
        )
    return True, f"{len(line)} decisions identical across two instances"


def _privacy(adapter, limits, module) -> tuple[str, str]:
    if adapter.information == "perfect":
        return "skip", "perfect-information game: there is no hidden state"
    pairs = play.indistinguishable_positions(adapter, limits, CHECK_SEED, 12)
    if not pairs:
        return (
            "fail",
            "could not construct two states that differ only in hidden information",
        )
    a = play.Seat(play.Player("bot", module), CHECK_SEED, limits)
    b = play.Seat(play.Player("bot", module), CHECK_SEED, limits)
    same = 0
    for n, (first, second, legal) in enumerate(pairs):
        if first != second:
            continue  # the referee resampled this view from the hidden state; the bot gets different inputs
        same += 1
        if a.choose(first, legal) != b.choose(second, legal):
            return "fail", f"pair {n}: identical observations, different actions"
    if same != len(pairs):
        return (
            "fail",
            f"seat views differ between indistinguishable states ({len(pairs) - same} of {len(pairs)}): referee leak",
        )
    return (
        "pass",
        f"{same} pairs of states differing only in hidden information gave identical inputs and actions",
    )


def run_games(adapter, limits, module, games: int) -> tuple[list[dict], play.Player]:
    bot, rand = play.Player("bot", module), play.Player("random")
    records = []
    for g in range(games):
        players = [bot, rand] if g % 2 == 0 else [rand, bot]
        records.append(
            play.play_game(adapter, limits, players, CHECK_SEED + 1000 + g // 2)
        )
        if records[-1]["failure"]:
            break
    return records, bot


def latency(samples: list[float]) -> dict:
    if not samples:
        return {"decisions": 0}
    cuts = (
        statistics.quantiles(samples, n=100, method="inclusive")
        if len(samples) > 1
        else samples * 99
    )
    return {
        "decisions": len(samples),
        "p50_ms": round(cuts[49] * 1000, 3),
        "p95_ms": round(cuts[94] * 1000, 3),
        "max_ms": round(max(samples) * 1000, 3),
    }


def check(directory: Path, games: int = 4, verbose: bool = True) -> tuple[Report, dict]:
    """Returns the stage report and what `package` needs."""
    directory = directory.resolve()
    report, data = Report(verbose), {}
    if len(directory.parts) < 4 or not directory.is_dir():
        report.add("layout", "fail", f"not a submission directory: {directory}")
        return report, data
    game = directory.parts[-2]
    try:
        play.game_entry(game)
    except play.ArenaError as e:
        report.add("game", "fail", str(e))
        return report, data
    report.add("game", "pass", game)
    errors = check_files(directory)
    if not report.add("files", "fail" if errors else "pass", "; ".join(errors[:20])):
        return report, data
    try:
        errors = check_manifest(directory)
        data["manifest"] = read_manifest(directory)
    except play.ArenaError as e:
        errors = [str(e)]
    if not report.add("manifest", "fail" if errors else "pass", "; ".join(errors)):
        return report, data
    try:
        wasm = build(directory)
    except (play.ArenaError, subprocess.TimeoutExpired) as e:
        report.add("build", "fail", str(e))
        return report, data
    try:
        raw = host.read_module(wasm)
        sizes = host.measure(raw)
        report.add(
            "build",
            "pass",
            f"{sizes['bytes']} bytes, {sizes['code_bytes']} bytes of code",
        )
        start = time.perf_counter()
        module = host.validate(raw)
        compile_s = time.perf_counter() - start
    except host.Rejected as e:
        report.add("module", "fail", str(e))
        return report, data
    data.update(wasm=raw, sizes=sizes, compile_s=round(compile_s, 4))
    report.add(
        "module",
        "pass",
        f"imports and memory bounds ok, compiled in {compile_s * 1000:.0f} ms",
    )
    try:
        adapter, limits = play.load_game(game)
    except play.ArenaError as e:
        report.add("engine", "fail", str(e))
        return report, data
    data["limits"] = limits
    if compile_s > float(limits.get("init_time_s", 5.0)):
        report.add("compile time", "fail", f"{compile_s:.2f}s exceeds init_time_s")
        return report, data
    try:
        ok, detail = _fixtures(adapter, limits, module)
        if not report.add("fixtures", "pass" if ok else "fail", detail):
            return report, data
        ok, detail = _determinism(adapter, limits, module)
        report.add("determinism", "pass" if ok else "fail", detail)
        report.add("private information", *_privacy(adapter, limits, module))
    except host.BotFault as e:
        report.add("replay of positions", "fail", f"{e.kind}: {e.message}")
        return report, data
    records, player = run_games(adapter, limits, module, games)
    data.update(
        records=records,
        latency=latency(player.latencies),
        max_fuel=max(player.fuel, default=0),
    )
    failed = [
        r["failure"]
        for r in records
        if r["failure"] and r["failure"]["player"] == "bot"
    ]
    if failed:
        f = failed[0]
        report.add(
            "games", "fail", f"{f['failure_type']} at move {f['move']}: {f['details']}"
        )
    else:
        points = sum(r["outcome"][r["players"].index("bot")] for r in records)
        lat = data["latency"]
        report.add(
            "games",
            "pass",
            f"{points:g}/{len(records)} points against random, p50 {lat.get('p50_ms')} ms, p95 {lat.get('p95_ms')} ms",
        )
    return report, data


def package(directory: Path, games: int = 10) -> int:
    directory = directory.resolve()
    report, data = check(directory, games)
    sdk = play.REPO / "submissions" / "wasm_sdk"
    bundle = {
        "schema": 1,
        "passed": report.ok,
        "submission": "/".join(directory.parts[-3:]),
        "manifest": data.get("manifest"),
        "interface_version": host.ABI_VERSION,
        "stages": report.stages,
    }
    if "wasm" in data:
        bundle.update(
            digests={
                "wasm": sha256(data["wasm"]),
                "sdk": sha256(
                    (sdk / "Cargo.toml").read_bytes()
                    + (sdk / "src" / "lib.rs").read_bytes()
                ),
                "files": {
                    p.as_posix(): sha256((directory / p).read_bytes())
                    for p in submission_files(directory)
                },
            },
            module=data["sizes"],
            compile_s=data["compile_s"],
        )
    if "records" in data:
        bundle.update(
            move_time_s=data["limits"]["move_time_s"],
            latency=data["latency"],
            max_fuel_per_decision=data["max_fuel"],
            failures=[r["failure"] for r in data["records"] if r["failure"]],
            games=[
                {k: r[k] for k in ("seed", "players", "outcome")}
                for r in data["records"]
            ],
            replay=data["records"][0],
        )
    bundle["host"] = {
        "wasmtime": version("wasmtime"),
        "fuel_per_second": host.FUEL_PER_SECOND,
    }
    out = directory / "dist" / "review-bundle.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(bundle, indent=1) + "\n")
    print(f"wrote {out}")
    return 0 if report.ok else 1
