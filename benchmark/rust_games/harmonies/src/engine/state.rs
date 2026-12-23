use crate::board::PlayerBoard;
use crate::cards::get_card;
use crate::types::{BoardSide, TokenColor};
use serde::{Deserialize, Serialize};

pub const MAX_PLAYERS: usize = 4;
pub const EMPTY_CARD_SLOT: u8 = 0xFF;

#[derive(Clone, Copy, PartialEq, Eq, Debug, Serialize, Deserialize)]
pub struct HandCard {
    pub card_id: u8,
    pub cubes_placed: u8,
    pub max_cubes: u8,
}

impl Default for HandCard {
    fn default() -> Self {
        Self {
            card_id: EMPTY_CARD_SLOT,
            cubes_placed: 0,
            max_cubes: 0,
        }
    }
}

impl HandCard {
    #[inline(always)]
    pub fn is_empty(&self) -> bool {
        self.card_id == EMPTY_CARD_SLOT
    }

    #[inline(always)]
    pub fn is_completed(&self) -> bool {
        !self.is_empty() && self.cubes_placed >= self.max_cubes
    }

    #[inline(always)]
    pub fn current_score(&self) -> u16 {
        if self.is_empty() || self.cubes_placed == 0 {
            0
        } else if let Some(card) = get_card(self.card_id) {
            let idx = (self.cubes_placed - 1) as usize;
            if idx < card.points_track.len() {
                card.points_track[idx]
            } else {
                *card.points_track.last().unwrap_or(&0)
            }
        } else {
            0
        }
    }
}

#[derive(Clone, Copy, PartialEq, Eq, Debug, Serialize, Deserialize)]
pub struct PlayerState {
    pub board: PlayerBoard,
    pub cards: [HandCard; 4],
    pub completed_cards_mask: u32,
    pub total_cubes_placed: u8,
}

impl PlayerState {
    pub fn new(side: BoardSide) -> Self {
        Self {
            board: PlayerBoard::new(side),
            cards: [HandCard::default(); 4],
            completed_cards_mask: 0,
            total_cubes_placed: 0,
        }
    }

    #[inline(always)]
    pub fn active_card_count(&self) -> usize {
        self.cards.iter().filter(|c| !c.is_empty()).count()
    }

    #[inline(always)]
    pub fn can_take_card(&self) -> bool {
        self.cards.iter().any(|c| c.is_empty())
    }

    pub fn add_card(&mut self, card_id: u8) -> Option<usize> {
        if let Some(card) = get_card(card_id) {
            for (idx, slot) in self.cards.iter_mut().enumerate() {
                if slot.is_empty() {
                    *slot = HandCard {
                        card_id,
                        cubes_placed: 0,
                        max_cubes: card.cubes,
                    };
                    return Some(idx);
                }
            }
        }
        None
    }

    pub fn place_cube_from_card(&mut self, card_slot: usize) -> bool {
        if card_slot < 4 && !self.cards[card_slot].is_empty() {
            let card = &mut self.cards[card_slot];
            if card.cubes_placed < card.max_cubes {
                card.cubes_placed += 1;
                self.total_cubes_placed += 1;
                if card.cubes_placed == card.max_cubes {
                    // Mark as completed and free hand slot
                    self.completed_cards_mask |= 1u32 << (card.card_id - 1);
                    *card = HandCard::default();
                }
                return true;
            }
        }
        false
    }
}

#[derive(Clone, Copy, PartialEq, Eq, Debug, Serialize, Deserialize)]
pub struct GameState {
    pub side: BoardSide,
    pub num_players: u8,
    pub current_player: u8,
    pub starting_player: u8,
    pub players: [PlayerState; MAX_PLAYERS],

    // Central drafting board
    pub central_tokens: [[TokenColor; 3]; 5],
    pub market_cards: [u8; 5],

    // Pouch token bag
    pub pouch_counts: [u8; 7],
    pub pouch_total: u8,

    // Animal card deck
    pub deck: [u8; 32],
    pub deck_head: u8,
    pub deck_len: u8,

    // Tokens taken this turn that still have to be placed
    pub drafted_tokens: [TokenColor; 3],
    pub drafted_mask: u8, // bit 0, 1, 2 set if token still pending placement

    // Turn tracking & endgame. A turn has no fixed phases: the mandatory "take and place
    // tokens" and the optional "take a card" / "place a cube" may be interleaved freely.
    pub tokens_drafted: bool,
    pub has_drafted_card_this_turn: bool,
    pub end_game_triggered: bool,
    pub is_game_over: bool,
    pub round_number: u16,

    // PRNG
    pub rng_state: u64,
}

impl GameState {
    pub fn new(num_players: u8, side: BoardSide, seed: u64) -> Self {
        let n = num_players.clamp(1, 4);
        let rng = if seed == 0 { 0x853c49e6748fea9b } else { seed };

        let mut state = Self {
            side,
            num_players: n,
            current_player: 0,
            starting_player: 0,
            players: [
                PlayerState::new(side),
                PlayerState::new(side),
                PlayerState::new(side),
                PlayerState::new(side),
            ],
            central_tokens: [[TokenColor::None; 3]; 5],
            market_cards: [EMPTY_CARD_SLOT; 5],
            // 23 Blue, 23 Grey, 21 Brown, 19 Green, 19 Yellow, 15 Red = 120 tokens
            pouch_counts: [0, 23, 23, 21, 19, 19, 15],
            pouch_total: 120,
            deck: [0; 32],
            deck_head: 0,
            deck_len: 32,
            drafted_tokens: [TokenColor::None; 3],
            drafted_mask: 0,
            tokens_drafted: false,
            has_drafted_card_this_turn: false,
            end_game_triggered: false,
            is_game_over: false,
            round_number: 1,
            rng_state: rng,
        };

        // Initialize animal card deck with IDs 1..=32 and shuffle
        for i in 0..32 {
            state.deck[i] = (i + 1) as u8;
        }
        state.shuffle_deck();

        // Deal 5 initial market cards
        for i in 0..5 {
            state.market_cards[i] = state.draw_card().unwrap_or(EMPTY_CARD_SLOT);
        }

        // Fill all 5 central depots with 3 tokens each (15 tokens total)
        for depot_idx in 0..5 {
            state.refill_depot(depot_idx);
        }

        state
    }

    #[inline(always)]
    pub fn next_u64(&mut self) -> u64 {
        // Fast 64-bit XorShift PRNG
        let mut x = self.rng_state;
        x ^= x << 13;
        x ^= x >> 7;
        x ^= x << 17;
        self.rng_state = x;
        x
    }

    pub fn shuffle_deck(&mut self) {
        let len = self.deck_len as usize;
        for i in (1..len).rev() {
            let j = (self.next_u64() as usize) % (i + 1);
            self.deck.swap(i, j);
        }
    }

    pub fn draw_card(&mut self) -> Option<u8> {
        if self.deck_head < self.deck_len {
            let card_id = self.deck[self.deck_head as usize];
            self.deck_head += 1;
            Some(card_id)
        } else {
            None
        }
    }

    pub fn draw_token_from_pouch(&mut self) -> Option<TokenColor> {
        if self.pouch_total == 0 {
            return None;
        }

        let pick = (self.next_u64() % (self.pouch_total as u64)) as u8;
        let mut cumulative = 0;

        for color_idx in 1..=6 {
            let count = self.pouch_counts[color_idx];
            cumulative += count;
            if pick < cumulative {
                self.pouch_counts[color_idx] -= 1;
                self.pouch_total -= 1;
                return match color_idx {
                    1 => Some(TokenColor::Blue),
                    2 => Some(TokenColor::Grey),
                    3 => Some(TokenColor::Brown),
                    4 => Some(TokenColor::Green),
                    5 => Some(TokenColor::Yellow),
                    6 => Some(TokenColor::Red),
                    _ => unreachable!(),
                };
            }
        }
        None
    }

    pub fn refill_depot(&mut self, depot_idx: usize) {
        if depot_idx < 5 {
            for slot in 0..3 {
                self.central_tokens[depot_idx][slot] = self.draw_token_from_pouch().unwrap_or(TokenColor::None);
            }
        }
    }

    #[inline(always)]
    pub fn current_player_state(&self) -> &PlayerState {
        &self.players[self.current_player as usize]
    }

    #[inline(always)]
    pub fn current_player_state_mut(&mut self) -> &mut PlayerState {
        &mut self.players[self.current_player as usize]
    }
}
