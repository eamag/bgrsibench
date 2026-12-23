//! Turn rules, following the official rulebook (Libellud, 2024).
//!
//! A turn has one mandatory action and two optional ones, performed in any order:
//! - take the 3 tokens of one central space and place all of them (mandatory, once);
//! - take 1 animal card (optional, once, at most 4 unfinished cards);
//! - place animal cubes (optional, any number of times).
//! Optional actions may be performed between the placement of two tokens.

use crate::actions::{Action, ActionMask};
use crate::board::PlayerBoard;
use crate::cards::{get_card, AnimalCard};
use crate::geometry::{axial_to_hex, hex_to_axial, INVALID_HEX};
use crate::state::{GameState, EMPTY_CARD_SLOT};
use crate::types::TokenColor;

#[derive(Debug, PartialEq, Eq)]
pub enum GameError {
    IllegalAction(usize),
    GameOver,
}

/// A habitat must be built exactly as printed but may be turned in any of the 6 directions.
/// (Mirror images are not allowed; `AxialCoord::orient` can produce them for 6..12.)
pub const ORIENTATIONS: u8 = 6;

/// The board hexes covered by `card`'s habitat when its cube space sits on `dest_hex` in the
/// given orientation, or `None` if the habitat does not fit there. `out[i]` matches `pattern[i]`.
pub fn habitat_hexes(
    board: &PlayerBoard,
    card: &AnimalCard,
    dest_hex: u8,
    orientation: u8,
    out: &mut [u8; 4],
) -> bool {
    let side = board.side;
    let dest = hex_to_axial(side, dest_hex);
    for (i, req) in card.pattern.iter().enumerate() {
        let offset = req.offset.orient(orientation);
        let hex = axial_to_hex(side, dest.q + offset.q, dest.r + offset.r);
        if hex == INVALID_HEX {
            return false;
        }
        let stack = board.stacks[hex as usize];
        if stack.top() != req.color || stack.height() != req.height {
            return false;
        }
        out[i] = hex;
    }
    true
}

/// True if `card`'s habitat exists on the board with its cube space on `dest_hex`.
pub fn can_place_cube_on_hex(board: &PlayerBoard, card: &AnimalCard, dest_hex: u8) -> bool {
    let dest_idx = dest_hex as usize;
    if dest_idx >= board.hex_count() || board.stacks[dest_idx].has_cube() {
        return false;
    }
    let mut scratch = [INVALID_HEX; 4];
    (0..ORIENTATIONS).any(|o| habitat_hexes(board, card, dest_hex, o, &mut scratch))
}

/// True if any depot still holds tokens.
fn any_depot_available(state: &GameState) -> bool {
    state
        .central_tokens
        .iter()
        .any(|depot| depot.iter().any(|t| t.is_some()))
}

/// Generates the legal action mask for the current game state.
///
/// Pending tokens of the same colour are interchangeable, so only the lowest pending slot of
/// each colour is offered. This keeps the action space free of duplicate moves.
pub fn generate_legal_action_mask(state: &GameState) -> ActionMask {
    let mut mask = ActionMask::new();

    if state.is_game_over {
        return mask;
    }

    let player = state.current_player_state();
    let hex_count = player.board.hex_count() as u8;

    // Mandatory: take tokens (once), then place them.
    if !state.tokens_drafted {
        for slot in 0..5 {
            if state.central_tokens[slot].iter().any(|t| t.is_some()) {
                mask.set(Action::DraftTokens(slot as u8).to_id());
            }
        }
    }

    for slot in 0..3 {
        if (state.drafted_mask & (1 << slot)) == 0 {
            continue;
        }
        let token = state.drafted_tokens[slot];
        let duplicate = (0..slot)
            .any(|s| (state.drafted_mask & (1 << s)) != 0 && state.drafted_tokens[s] == token);
        if duplicate {
            continue;
        }
        for hex in 0..hex_count {
            if player.board.can_place_token(hex, token) {
                mask.set(Action::PlaceToken { slot: slot as u8, hex }.to_id());
            }
        }
    }

    // Optional: take one animal card.
    if !state.has_drafted_card_this_turn && player.can_take_card() {
        for slot in 0..5 {
            if state.market_cards[slot] != EMPTY_CARD_SLOT {
                mask.set(Action::PickAnimalCard(slot as u8).to_id());
            }
        }
    }

    // Optional: place animal cubes.
    for card_slot in 0..4 {
        let hand_card = &player.cards[card_slot];
        if hand_card.is_empty() || hand_card.cubes_placed >= hand_card.max_cubes {
            continue;
        }
        if let Some(card) = get_card(hand_card.card_id) {
            for hex in 0..hex_count {
                if can_place_cube_on_hex(&player.board, card, hex) {
                    mask.set(Action::PlaceCube { card_slot: card_slot as u8, hex }.to_id());
                }
            }
        }
    }

    // The turn can end once the tokens have been taken and all of them placed.
    if state.drafted_mask == 0 && (state.tokens_drafted || !any_depot_available(state)) {
        mask.set(Action::EndTurn.to_id());
    }

    mask
}

/// Drops pending tokens that can no longer be placed anywhere (a nearly full board).
/// A token that cannot be placed now never becomes placeable later in the turn, because
/// every stacking spot a new token could create requires an empty space that the pending
/// token could have used itself.
fn discard_unplaceable_tokens(state: &mut GameState) {
    for slot in 0..3 {
        if (state.drafted_mask & (1 << slot)) == 0 {
            continue;
        }
        let token = state.drafted_tokens[slot];
        let board = &state.current_player_state().board;
        let placeable = (0..board.hex_count() as u8).any(|hex| board.can_place_token(hex, token));
        if !placeable {
            state.drafted_mask &= !(1 << slot);
            state.drafted_tokens[slot] = TokenColor::None;
        }
    }
}

/// Executes an action and advances the game state. Returns whether the game is over.
pub fn step(state: &mut GameState, action: Action) -> Result<bool, GameError> {
    if state.is_game_over {
        return Err(GameError::GameOver);
    }

    let mask = generate_legal_action_mask(state);
    let action_id = action.to_id();
    if !mask.is_set(action_id) {
        return Err(GameError::IllegalAction(action_id));
    }

    match action {
        Action::DraftTokens(depot_slot) => {
            let s = depot_slot as usize;
            state.drafted_tokens = state.central_tokens[s];
            state.central_tokens[s] = [TokenColor::None; 3];
            state.drafted_mask = 0;
            for slot in 0..3 {
                if state.drafted_tokens[slot].is_some() {
                    state.drafted_mask |= 1 << slot;
                }
            }
            state.tokens_drafted = true;
            discard_unplaceable_tokens(state);
        }
        Action::PlaceToken { slot, hex } => {
            let s = slot as usize;
            let token = state.drafted_tokens[s];
            state.current_player_state_mut().board.place_token(hex, token);
            state.drafted_mask &= !(1 << s);
            state.drafted_tokens[s] = TokenColor::None;
            discard_unplaceable_tokens(state);
        }
        Action::PickAnimalCard(market_slot) => {
            let s = market_slot as usize;
            let card_id = state.market_cards[s];
            // The row is refilled at the end of the turn.
            state.market_cards[s] = EMPTY_CARD_SLOT;
            state.current_player_state_mut().add_card(card_id);
            state.has_drafted_card_this_turn = true;
        }
        Action::PlaceCube { card_slot, hex } => {
            let cs = card_slot as usize;
            state.current_player_state_mut().board.place_cube(hex);
            state.current_player_state_mut().place_cube_from_card(cs);
            // A cube blocks its space, which may leave a pending token without a spot.
            discard_unplaceable_tokens(state);
        }
        Action::EndTurn => {
            // End trigger 1: the pouch is empty when the central board has to be refilled.
            for depot_idx in 0..5 {
                if state.central_tokens[depot_idx].iter().all(|t| t.is_none()) {
                    if state.pouch_total == 0 {
                        state.end_game_triggered = true;
                    } else {
                        state.refill_depot(depot_idx);
                    }
                }
            }

            // End trigger 2: 2 or fewer unoccupied spaces at the end of your turn.
            if state.current_player_state().board.empty_spaces_count() <= 2 {
                state.end_game_triggered = true;
            }

            for slot in 0..5 {
                if state.market_cards[slot] == EMPTY_CARD_SLOT {
                    state.market_cards[slot] = state.draw_card().unwrap_or(EMPTY_CARD_SLOT);
                }
            }

            state.tokens_drafted = false;
            state.has_drafted_card_this_turn = false;
            state.drafted_mask = 0;
            state.drafted_tokens = [TokenColor::None; 3];

            // The round is always finished so everyone has played the same number of turns.
            let next_player = (state.current_player + 1) % state.num_players;
            if next_player == state.starting_player {
                if state.end_game_triggered {
                    state.is_game_over = true;
                    return Ok(true);
                }
                state.round_number += 1;
            }
            state.current_player = next_player;
        }
    }

    Ok(state.is_game_over)
}
