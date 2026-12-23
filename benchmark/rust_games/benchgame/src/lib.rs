//! `benchgame`: the one trait every Rust game in the benchmark implements.
//!
//! The Python extension `benchpy` wraps each registered implementation as a Python state class, and the
//! harness adapter (`harness/games/rust_adapter.py`) plays it through the common referee. A game is a
//! plain value: `Clone` must be cheap (ideally `Copy`-sized, no heap), because bots copy states for search.
//!
//! Chance: a game either resolves chance inside `apply_action` with an RNG that is part of the state (hidden
//! information, re-randomised by `seat_view`), or exposes explicit chance nodes (`Turn::Chance` with
//! `chance_outcomes`), which `benchpy` resolves with its own generator after every action.

pub mod testkit;

mod registry;

/// Whose turn it is.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Turn {
    Seat(usize),
    Chance,
    Terminal,
}

pub trait Game: Clone + Send + Sync + 'static {
    /// Benchmark-facing short name (the registry key in `benchpy`, e.g. "harmonies").
    const NAME: &'static str;

    /// A new game. `config` is a game-specific option string ("" = defaults), e.g. "side=A".
    fn new_game(seed: u64, config: &str) -> Result<Self, String>;

    fn num_players(&self) -> usize;

    /// Size of the action id space (ids are `0..num_distinct_actions()`).
    fn num_distinct_actions(&self) -> usize;

    fn turn(&self) -> Turn;

    /// Legal action ids at a decision node, ascending; appended to `out` (cleared by the caller).
    fn legal_actions(&self, out: &mut Vec<u32>);

    /// Readable name of `action` in this state.
    fn action_name(&self, action: u32) -> String;

    /// Apply a legal action. Chance that the engine resolves internally happens here.
    fn apply_action(&mut self, action: u32) -> Result<(), String>;

    fn is_terminal(&self) -> bool {
        matches!(self.turn(), Turn::Terminal)
    }

    /// Per-seat returns: +1 win, -1 loss, 0 draw (0 for everyone before the end).
    fn returns(&self) -> Vec<f64>;

    /// Per-seat running score (the game's own points).
    fn scores(&self) -> Vec<f64>;

    /// Optional terminal standings for the whole table, including built-in seats.
    /// Returns (winning seat indices, points by seat).
    fn table_result(&self) -> Option<(Vec<usize>, Vec<f64>)> {
        None
    }

    /// The seat's score minus the best other seat's score.
    fn score_margin(&self, seat: usize) -> f64 {
        let s = self.scores();
        let best_other = s
            .iter()
            .enumerate()
            .filter(|(i, _)| *i != seat)
            .map(|(_, v)| *v)
            .fold(f64::NEG_INFINITY, f64::max);
        s[seat] - if best_other.is_finite() { best_other } else { 0.0 }
    }

    /// Everything `seat` can see, as a JSON object string. Never hidden information.
    fn observation_json(&self, seat: usize) -> String;

    /// A copy for `seat` in which everything the seat cannot see is re-randomised (from `seed`) consistently
    /// with what it has seen. Public information, legal actions and the observation stay identical.
    fn seat_view(&self, seat: usize, seed: u64) -> Self;

    /// Static facts about the game (component catalogue, board geometry) as JSON; "{}" if none.
    fn game_info_json(&self) -> String {
        "{}".to_string()
    }

    /// Explicit chance nodes only: (outcome id, probability). Empty for games that resolve chance internally.
    fn chance_outcomes(&self) -> Vec<(u32, f64)> {
        Vec::new()
    }

    /// Optional full engine state as JSON (including hidden fields of *this copy*). Only meaningful on a seat
    /// view, whose hidden fields are already resampled; used by harness-side tools.
    fn engine_state_json(&self) -> Option<String> {
        None
    }

    /// Inverse of `engine_state_json` (23 Nov 2026, contract v6.3): rebuilds a state from its JSON, so a seat
    /// view can be sent to a bot running in another process. `None` if the game does not support it.
    fn from_engine_state_json(_json: &str) -> Option<Self>
    where
        Self: Sized,
    {
        None
    }
}

/// SplitMix64: a small, good generator for seeding and shuffling.
#[derive(Clone, Copy, Debug)]
pub struct SplitMix64(pub u64);

impl SplitMix64 {
    #[inline]
    pub fn next_u64(&mut self) -> u64 {
        self.0 = self.0.wrapping_add(0x9E37_79B9_7F4A_7C15);
        let mut z = self.0;
        z = (z ^ (z >> 30)).wrapping_mul(0xBF58_476D_1CE4_E5B9);
        z = (z ^ (z >> 27)).wrapping_mul(0x94D0_49BB_1331_11EB);
        z ^ (z >> 31)
    }

    /// Uniform in 0..n (n > 0), rejection-free multiply-shift (bias < 2^-32 for small n).
    #[inline]
    pub fn below(&mut self, n: u64) -> u64 {
        ((self.next_u64() as u128 * n as u128) >> 64) as u64
    }

    pub fn shuffle<T>(&mut self, xs: &mut [T]) {
        for i in (1..xs.len()).rev() {
            let j = self.below(i as u64 + 1) as usize;
            xs.swap(i, j);
        }
    }
}
