//! The plain-value `GameState`. Everything is fixed-size (arrays + len fields) and
//! `Copy`, so `engine_state_json`/`from_engine_state_json` are exact serde round-trips
//! and bots can copy states freely.

use serde::{Deserialize, Serialize};

use crate::types::*;

/// One display slot: the card sitting there and whether it has left the display.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct Slot {
    pub card: u8,
    pub taken: bool,
}

/// One discard entry. `seen` is a seat bitmask (bit `s` = seat `s` knows this card's
/// identity): 3 = both, 0 = hidden from both (chapter leftovers).
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, Serialize, Deserialize)]
pub struct DiscardCard {
    pub card: u8,
    pub seen: u8,
}

/// Per-player state.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct PlayerState {
    pub coins: u8,
    /// Cards built this game, in order. Skills and chaining derive from this list.
    #[serde(with = "crate::types::serde_big")]
    pub played: [u8; 64],
    pub played_len: u8,
    /// Support count per board race (0..=5, max 2 via the two green cards).
    pub races: [u8; 6],
    /// Races in first-support order (the reference engine's `Object.keys(races)` order;
    /// the trio reveal takes the first three of these with non-empty stacks).
    pub race_order: [u8; 6],
    pub race_order_len: u8,
    /// Eagles support (Hobbits token): no stack, but counts as a distinct race for the
    /// six-race win.
    pub eagles: u8,
    /// Owned alliance-token ids (`race * 3 + idx`).
    pub tokens: [u8; 8],
    pub tokens_len: u8,
    /// The once-per-game trio pick has been used.
    pub trio: bool,
    /// Ring-track progress 0..=14 (14 ends the game for this side).
    pub ring: u8,
}

impl PlayerState {
    pub fn new(coins: u8) -> Self {
        Self {
            coins,
            played: [0; 64],
            played_len: 0,
            races: [0; 6],
            race_order: [0; 6],
            race_order_len: 0,
            eagles: 0,
            tokens: [0; 8],
            tokens_len: 0,
            trio: false,
            ring: 0,
        }
    }

    pub fn played(&self) -> &[u8] {
        &self.played[..self.played_len as usize]
    }
}

/// The whole game state.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct GameState {
    /// Current chapter, 1..=3.
    pub chapter: u8,
    /// Seat to act: 0 Fellowship, 1 Sauron.
    pub turn: u8,
    pub players: [PlayerState; 2],
    /// Units per region `[fellowship, sauron]`.
    pub units: [[u8; 2]; 7],
    /// Fortress owner per region, or `NO_FORT` (2).
    pub forts: [u8; 7],
    /// Landmark tiles currently in the market (faceup).
    pub market: [u8; 3],
    pub market_len: u8,
    /// Facedown landmark tiles, draw order (the remaining set is deducible, the order
    /// is hidden).
    pub landmark_stack: [u8; 7],
    pub landmark_stack_len: u8,
    /// Discard pile in arrival order.
    #[serde(with = "crate::types::serde_big")]
    pub discard: [DiscardCard; 69],
    pub discard_len: u8,
    /// The current chapter's display slots.
    pub slots: [Slot; 20],
    /// Alliance stacks per race: token index 0..=2 per position, position 0 = top,
    /// compacted from the front, `NO_TOKEN` (255) past the end.
    pub stacks: [[u8; 3]; 6],
    /// Both players know the token at this position (revealed).
    pub stack_known: [[bool; 3]; 6],
    /// Pending effect queue; index 0 is next.
    pub queue: [Effect; 24],
    pub queue_len: u8,
    /// Pending choice (public; the queue is paused while it exists).
    pub choice: Option<Choice>,
    /// "Take another turn" state for `turn`: `EXTRA_NONE`, `EXTRA_PENDING` (the
    /// end-of-turn decision is pending), or the transient `EXTRA_TAKEN` /
    /// `EXTRA_DECLINED` (set and consumed inside one apply; never visible between
    /// actions).
    pub extra: u8,
    pub victory: Option<Victory>,
    /// SplitMix64 state for the lazy chapter shuffles.
    pub rng_state: u64,
}

impl GameState {
    /// A deterministic, fully visible test fixture: chapter 1, Sauron to act, empty
    /// discard, full stacks in natural order, all 7 landmarks in the stack (market
    /// empty), chapter-1 cards dealt to slots in id order. Tests mutate from here.
    pub fn blank() -> Self {
        let mut slots = [Slot { card: 0, taken: false }; 20];
        for (i, s) in slots.iter_mut().enumerate() {
            s.card = i as u8;
        }
        Self {
            chapter: 1,
            turn: SAURON,
            players: [PlayerState::new(3), PlayerState::new(2)],
            units: [[0; 2]; 7],
            forts: [NO_FORT; 7],
            market: [0; 3],
            market_len: 0,
            landmark_stack: [0, 1, 2, 3, 4, 5, 6],
            landmark_stack_len: 7,
            discard: [DiscardCard { card: 0, seen: 0 }; 69],
            discard_len: 0,
            slots,
            stacks: [[0, 1, 2]; 6],
            stack_known: [[false; 3]; 6],
            queue: [Effect::Coins(0); 24],
            queue_len: 0,
            choice: None,
            extra: 0,
            victory: None,
            rng_state: 1,
        }
    }

    pub fn queue(&self) -> &[Effect] {
        &self.queue[..self.queue_len as usize]
    }
}
