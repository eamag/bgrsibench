//! Every distinct board reachable by taking a depot and placing its tokens.
//!
//! Legality is the engine's: `PlayerBoard::can_place_token`, only the lowest pending slot of each colour is
//! offered (as in `generate_legal_action_mask`), and a pending token that fits nowhere is discarded after the
//! draft and after every placement (as in `discard_unplaceable_tokens`). Placements are explored in every order,
//! memoised on (board, pending tokens), and the leaves are deduplicated by the resulting board.

use std::collections::HashSet;
use std::hash::{BuildHasherDefault, Hasher};

use harmonies::board::PlayerBoard;
use harmonies::scoring::calculate_score;
use harmonies::state::GameState;
use harmonies::types::TokenColor;

use crate::eval::bits;
use crate::features::{features_into, refresh_own_board, N_FEATURES};
use crate::tables::stack_code;

#[derive(Default)]
struct MixHasher(u64);

impl Hasher for MixHasher {
    #[inline]
    fn finish(&self) -> u64 {
        let mut z = self.0;
        z = (z ^ (z >> 30)).wrapping_mul(0xBF58_476D_1CE4_E5B9);
        z = (z ^ (z >> 27)).wrapping_mul(0x94D0_49BB_1331_11EB);
        z ^ (z >> 31)
    }
    #[inline]
    fn write(&mut self, bytes: &[u8]) {
        for &b in bytes {
            self.0 = (self.0 << 8 | self.0 >> 56) ^ b as u64;
        }
    }
    #[inline]
    fn write_u64(&mut self, x: u64) {
        self.0 ^= x;
    }
}

type FastSet = HashSet<u64, BuildHasherDefault<MixHasher>>;

/// One reachable board.
#[derive(Clone, Copy, Debug)]
pub struct TurnOutcome {
    /// the depot taken by this outcome's first action (None when completing tokens already taken)
    pub depot: Option<u8>,
    /// action ids in order: take depot (if any), then one place-token action per token placed
    pub actions: [u32; 4],
    pub n_actions: u8,
    /// the mover's board afterwards
    pub board: PlayerBoard,
    /// the mover's total score afterwards (engine scoring)
    pub score: u16,
}

impl TurnOutcome {
    pub fn actions(&self) -> &[u32] {
        &self.actions[..self.n_actions as usize]
    }
}

pub struct TurnOutcomes {
    /// the mover (features are from this seat's point of view)
    pub player: usize,
    pub outcomes: Vec<TurnOutcome>,
    pub n_features: usize,
    /// row-major, `outcomes.len() * n_features` (empty when features were not requested)
    pub features: Vec<f32>,
}

/// The state after `o`'s actions, built without stepping (equal to stepping them with the engine).
pub fn outcome_state(state: &GameState, o: &TurnOutcome) -> GameState {
    let mut s = *state;
    let cur = s.current_player as usize;
    s.players[cur].board = o.board;
    if let Some(d) = o.depot {
        s.central_tokens[d as usize] = [TokenColor::None; 3];
        s.tokens_drafted = true;
    }
    s.drafted_tokens = [TokenColor::None; 3];
    s.drafted_mask = 0;
    s
}

#[inline]
fn discard(board: &PlayerBoard, tokens: &mut [TokenColor; 3], mask: &mut u8) {
    let n = board.hex_count() as u8;
    for slot in 0..3 {
        if *mask & (1 << slot) == 0 {
            continue;
        }
        let tok = tokens[slot];
        if !(0..n).any(|h| board.can_place_token(h, tok)) {
            *mask &= !(1 << slot);
            tokens[slot] = TokenColor::None;
        }
    }
}

/// Exact key of a board that differs from the start board on the hexes of `changed` (at most 3): the packed
/// (hex, stack) of each changed hex.
#[inline]
fn diff_key(board: &PlayerBoard, changed: u32) -> u64 {
    let mut k = 0u64;
    for h in bits(changed) {
        k = k << 16 | (h as u64) << 11 | stack_code(board.stacks[h]) as u64;
    }
    k
}

struct Search {
    depot: Option<u8>,
    nodes: FastSet,
    leaves: FastSet,
    out: Vec<TurnOutcome>,
}

impl Search {
    fn rec(&mut self, board: &PlayerBoard, tokens: [TokenColor; 3], mask: u8, changed: u32, acts: [u32; 4], n: u8) {
        if mask == 0 {
            let key = diff_key(board, changed);
            if self.leaves.insert(key) {
                self.out.push(TurnOutcome { depot: self.depot, actions: acts, n_actions: n, board: *board, score: 0 });
            }
            return;
        }
        let sig = (mask as u64) | (tokens[0] as u64) << 3 | (tokens[1] as u64) << 6 | (tokens[2] as u64) << 9;
        if !self.nodes.insert(diff_key(board, changed) | sig << 52) {
            return;
        }
        let n_hex = board.hex_count() as u8;
        for slot in 0..3usize {
            if mask & (1 << slot) == 0 {
                continue;
            }
            let tok = tokens[slot];
            if (0..slot).any(|s| mask & (1 << s) != 0 && tokens[s] == tok) {
                continue;
            }
            for hex in 0..n_hex {
                if !board.can_place_token(hex, tok) {
                    continue;
                }
                let mut b2 = *board;
                b2.place_token(hex, tok);
                let mut t2 = tokens;
                t2[slot] = TokenColor::None;
                let mut m2 = mask & !(1 << slot);
                discard(&b2, &mut t2, &mut m2);
                let mut a2 = acts;
                a2[n as usize] = 5 + 30 * slot as u32 + hex as u32;
                self.rec(&b2, t2, m2, changed | 1 << hex, a2, n + 1);
            }
        }
    }
}

fn outcomes_from(state: &GameState, depot: Option<u8>, out: &mut Vec<TurnOutcome>) {
    let cur = state.current_player as usize;
    let board = state.players[cur].board;
    let (mut tokens, mut mask, first) = match depot {
        Some(d) => {
            let t = state.central_tokens[d as usize];
            let mut mask = 0u8;
            for (slot, tok) in t.iter().enumerate() {
                if tok.is_some() {
                    mask |= 1 << slot;
                }
            }
            (t, mask, Some(d as u32))
        }
        None => (state.drafted_tokens, state.drafted_mask, None),
    };
    discard(&board, &mut tokens, &mut mask);
    let mut acts = [0u32; 4];
    let mut n = 0u8;
    if let Some(a) = first {
        acts[0] = a;
        n = 1;
    }
    let mut s = Search {
        depot,
        nodes: FastSet::with_capacity_and_hasher(4096, Default::default()),
        leaves: FastSet::with_capacity_and_hasher(4096, Default::default()),
        out: std::mem::take(out),
    };
    s.rec(&board, tokens, mask, 0, acts, n);
    *out = s.out;
}

/// Every distinct board the player to move can reach by taking a depot's tokens and placing all of them.
///
/// - `depot = Some(d)`: depot `d` only (`d` must hold tokens and no depot may have been taken this turn).
/// - `depot = None`, no depot taken yet this turn: every depot that holds tokens, in depot order.
/// - `depot = None`, depot already taken: the ways to place the tokens still pending (no take action).
///
/// Outcomes are deduplicated by resulting board within a depot. Animal cards and cubes are not touched.
/// Features (from the mover's point of view, in the state right after the placements) are computed when
/// `with_features`.
pub fn turn_outcomes_with(state: &GameState, depot: Option<usize>, with_features: bool) -> Result<TurnOutcomes, String> {
    let player = state.current_player as usize;
    let mut outs: Vec<TurnOutcome> = Vec::new();
    if !state.is_game_over {
        match depot {
            Some(d) => {
                if d >= 5 {
                    return Err(format!("no depot {d} (0..4)"));
                }
                if state.tokens_drafted {
                    return Err("a depot was already taken this turn".into());
                }
                if state.central_tokens[d].iter().any(|t| t.is_some()) {
                    outcomes_from(state, Some(d as u8), &mut outs);
                }
            }
            None if state.tokens_drafted => outcomes_from(state, None, &mut outs),
            None => {
                for d in 0..5u8 {
                    if state.central_tokens[d as usize].iter().any(|t| t.is_some()) {
                        outcomes_from(state, Some(d), &mut outs);
                    }
                }
            }
        }
    }
    let mut features = Vec::new();
    if with_features {
        features = vec![0f32; outs.len() * N_FEATURES];
    }
    let mut last_depot: Option<Option<u8>> = None;
    for (i, o) in outs.iter_mut().enumerate() {
        let s = outcome_state(state, o);
        o.score = calculate_score(&s.players[player]).total;
        if with_features {
            let row = i * N_FEATURES;
            if last_depot == Some(o.depot) {
                // Same depot as the previous outcome: only the mover's board differs.
                features.copy_within(row - N_FEATURES..row, row);
                refresh_own_board(&s, player, &mut features[row..row + N_FEATURES]);
            } else {
                features_into(&s, player, &mut features[row..row + N_FEATURES]);
                last_depot = Some(o.depot);
            }
        }
    }
    Ok(TurnOutcomes { player, outcomes: outs, n_features: N_FEATURES, features })
}

/// [`turn_outcomes_with`] with features.
pub fn turn_outcomes(state: &GameState, depot: Option<usize>) -> Result<TurnOutcomes, String> {
    turn_outcomes_with(state, depot, true)
}
