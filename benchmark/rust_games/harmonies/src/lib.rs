//! Harmonies for the benchmark: the owner's rules engine (vendored byte-for-byte from
//! `harmonies/crates/harmonies-engine/src` at commit 618ca29, see README.md) plus the `benchgame::Game`
//! implementation in `bench.rs`. The owner's AI (`src/ai/`) is deliberately not vendored.
//!
//! The vendored files use `crate::<module>` paths, so they are mounted at the crate root with `#[path]`.

#[path = "engine/actions.rs"]
pub mod actions;
#[path = "engine/board.rs"]
pub mod board;
#[path = "engine/cards.rs"]
pub mod cards;
#[path = "engine/geometry.rs"]
pub mod geometry;
#[path = "engine/rules.rs"]
pub mod rules;
#[path = "engine/scoring.rs"]
pub mod scoring;
#[path = "engine/state.rs"]
pub mod state;
#[path = "engine/types.rs"]
pub mod types;

pub mod bench;

pub use actions::{Action, ActionMask, ACTION_SPACE_SIZE};
pub use bench::Harmonies;
pub use rules::{generate_legal_action_mask, step};
pub use scoring::{calculate_score, winners};
pub use state::GameState;
pub use types::{BoardSide, TokenColor};
