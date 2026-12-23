//! `harmonies_tools`: fast, rules-derived position statistics for Harmonies, for bots written in Rust or (via
//! `benchpy.HarmoniesState`) in Python. Everything is derived from the rules crate (`harmonies`): scoring,
//! stacking legality and habitat matching are the engine's own. Statistics only, no weights: how to combine them
//! is the bot's business.
//!
//! | Function | Returns |
//! |---|---|
//! | [`score_breakdown`]`(state, player)` | per-category points, the engine's `calculate_score` |
//! | [`card_progress`]`(state, player, include_market)` | per card: cubes, next-cube points, tokens missing for one more habitat, the best incomplete placements |
//! | [`cube_options`]`(state, player)` | every legal cube placement (action id) and the points it adds |
//! | [`features`]`(state, player)` | `[f32; N_FEATURES]`, names in [`feature_names`], meanings in [`feature_docs`] |
//! | [`turn_outcomes`]`(state, depot)` | every distinct board after taking a depot and placing its tokens: actions, score, features |
//!
//! Habitat matching: a card's habitat may be turned in any of the 6 rotations (not mirrored); the cube space must
//! be free of cubes; every other space must already show the required top colour at the required height, or be
//! able to get there by adding tokens (no cube on it, right colours underneath, not too tall).
//!
//! ```ignore
//! use harmonies_tools::*;
//! let f = features(&state, me);                       // [f32; N_FEATURES]
//! let outs = turn_outcomes(&state, None)?;            // all depots
//! for (i, o) in outs.outcomes.iter().enumerate() {
//!     let row = &outs.features[i * outs.n_features..(i + 1) * outs.n_features];
//!     // o.actions(), o.score, o.board; outcome_state(&state, o) is the state after them
//! }
//! ```

pub mod cards;
pub mod eval;
pub mod features;
pub mod outcomes;
pub mod tables;

pub use cards::{card_progress, card_progress_top, cube_options, next_cube_points, CardProgress, CardSource, CubeOption, Need, Placement};
pub use eval::{board_eval, score_breakdown, BoardEval};
pub use features::{feature_docs, feature_names, features, features_into, NO_PLACEMENT, N_FEATURES};
pub use harmonies::scoring::ScoreBreakdown;
pub use outcomes::{outcome_state, turn_outcomes, turn_outcomes_with, TurnOutcome, TurnOutcomes};
