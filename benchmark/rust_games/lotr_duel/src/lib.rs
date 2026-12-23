//! `lotr_duel`: The Lord of the Rings: Duel for Middle-earth (Repos Production 2024,
//! Bauza & Cathala; 2 players) behind `benchgame::Game`.
//!
//! Seat 0 = Fellowship, seat 1 = Sauron; Sauron takes the first turn. The rules are a
//! faithful port of the community reference state machine
//! (`scratch/game_rules/playtest_data/engine.mjs`); the static data (69 chapter cards,
//! 7 landmark tiles, 7 regions, 6 races with 18 alliance tokens, 3 chapter layouts and
//! the ring track) is transcribed from `playtest_data/board.json` and
//! `playtest_data/chapter-cards.json`.
//!
//! - [`types`] — value types: skills, colors, races, effects, choices, victory.
//! - [`data`] — the static tables transcribed from the JSON data packs.
//! - [`state`] — the plain-value `GameState` (serde round-trips as `engine_state_json`).
//! - [`rules`] — setup, pricing, the effect queue, root actions and choice resolution.
//! - [`bench`] — the `benchgame::Game` implementation (`LotrDuel`).

pub mod bench;
pub mod data;
pub mod rules;
pub mod state;
pub mod types;

pub use bench::LotrDuel;
pub use state::GameState;
