//! Native Rust rules engine for the four-seat base game of Dune: Imperium (themed "Ashen Concord").
//!
//! Built test-first against the pinned engine ("the oracle"): the WASM engine reached through
//! `rust_games/dune_imperium/bridge.cjs` is the previous implementation, and every rules chunk lands
//! with tests that (a) validate on the oracle and (b) go red on the native engine until implemented.
//! The oracle's data pack lives in `data/oracle_sweep/` (see `tools/sweep_oracle.cjs`); fixture raw
//! states with full hidden information are the ground truth for setup and mechanics.
//!
//! Benchmark shape mirrors the pinned engine: two external agent seats (0, 1); seats 2 and 3 are
//! built-in engine seats. Decisions are only made at the external seats. The Poison Snooper commit
//! keeps the bridge-reserved id `0x80000000`. The action space includes that id.

pub mod bench;
pub mod data;
pub mod obs;
pub mod phases;
pub mod rules;
pub mod state;
pub mod types;

pub use bench::DuneNative;

/// The bridge-reserved action id for committing the Poison Snooper two-step decision.
pub const SNOOPER_COMMIT_ID: u32 = 0x8000_0000;

/// One past the highest action id.
pub const ACTION_SPACE_SIZE: u32 = SNOOPER_COMMIT_ID + 1;
