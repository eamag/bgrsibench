//! `registry`: the one list of registered Rust benchmark games.
//!
//! `benchpy` (the Python extension) and the `referee` (the match runner) both expand
//! `each_rust_game!` with their own callback macro, so a game is registered exactly once, here.
//! Adding a game: one line in this list, plus its Cargo dependency line in `benchpy/Cargo.toml`
//! and `referee/Cargo.toml`, plus the harness entries (`RUST_GAMES` in
//! `harness/config.py` and `[limits.<game_id>]` in `config.toml`).
//!
//! Item shape: `"registry_name" => PythonClass: crate::Type => class_macro?` — the Python class
//! name and the optional class macro are consumed by benchpy; the referee's callback matches and
//! ignores them. The type paths resolve inside the expanding crate, which depends on the game
//! crates; `benchgame` itself only ever sees them as tokens.

/// Expand the registry into `$mac`; `$mac` must accept the item shape above.
#[macro_export]
macro_rules! each_rust_game {
    ($mac:ident) => {
        $mac! {
            "harmonies" => HarmoniesState: harmonies::Harmonies => harmonies_state_class,
            "lotr_duel" => LotrDuelState: lotr_duel::LotrDuel,
            "dune_native" => DuneNativeState: dune_native::DuneNative,
            "poker" => PokerState: poker::Poker,
        }
    };
}
