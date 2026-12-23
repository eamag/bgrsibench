"""Community bot arena: Rust bots compiled to WASM, run in wasmtime under hard limits. See README.md."""

from pathlib import Path


def wasm_path(spec: str) -> Path | None:
    """The module behind a player spec, or None when the spec is not a WASM bot (Python bot, baseline).

    A directory with manifest.toml and Cargo.toml is a community submission: it only ever runs as WASM, so a
    bot.py placed in it is never executed."""
    if spec.startswith("baseline:"):
        return None
    p = Path(spec)
    if p.suffix == ".wasm":
        return p.resolve()
    if p.is_dir() and (p / "manifest.toml").is_file() and (p / "Cargo.toml").is_file():
        p = p.resolve()
        return p / "dist" / f"{p.name}.wasm"
    return None
