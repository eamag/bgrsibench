//! C ABI over the benchmark's `poker` engine for the browser. One match per module instance, numbers in,
//! UTF-8 out: every call that returns text leaves it in a buffer read with `poker_out_ptr` / `poker_out_len`.
//! Returns 1 on success, 0 on failure (the buffer then holds the message).

use std::cell::RefCell;

use benchgame::{Game, Turn};
use poker::Poker;
use serde_json::json;

thread_local! {
    static GAME: RefCell<Option<Poker>> = const { RefCell::new(None) };
    /// Both seats' cards in the last finished hand, folded hands included.
    static LAST_CARDS: RefCell<Option<[[u8; 2]; 2]>> = const { RefCell::new(None) };
    static OUT: RefCell<Vec<u8>> = const { RefCell::new(Vec::new()) };
}

fn put(text: String) {
    OUT.with_borrow_mut(|out| *out = text.into_bytes());
}

#[no_mangle]
pub extern "C" fn poker_out_ptr() -> *const u8 {
    OUT.with_borrow(|out| out.as_ptr())
}

#[no_mangle]
pub extern "C" fn poker_out_len() -> usize {
    OUT.with_borrow(Vec::len)
}

fn reply(result: Result<String, String>) -> u32 {
    let ok = u32::from(result.is_ok());
    put(result.unwrap_or_else(|e| e));
    ok
}

fn with_game(f: impl FnOnce(&mut Poker) -> Result<String, String>) -> u32 {
    reply(GAME.with_borrow_mut(|game| f(game.as_mut().ok_or("no game in progress")?)))
}

/// The benchmark's match: 50 hands, 200 chips, blinds 1 and 2.
#[no_mangle]
pub extern "C" fn poker_new(seed: u64) -> u32 {
    std::panic::set_hook(Box::new(|info| put(info.to_string())));
    reply(Poker::new_game(seed, "").map(|game| {
        GAME.set(Some(game));
        LAST_CARDS.set(None);
        String::new()
    }))
}

/// What `seat` may see (benchmark/rust_games/poker/RULES.md).
#[no_mangle]
pub extern "C" fn poker_view(seat: u32) -> u32 {
    with_game(|game| Ok(game.observation_json(seat as usize)))
}

/// The seat to move, its legal actions and their names, and its `state` string as the referee sends it to a
/// bot: the seat view with hidden cards redrawn from `view_seed`. The state holds 64-bit integers, so it is
/// passed on as text.
#[no_mangle]
pub extern "C" fn poker_turn(view_seed: u64) -> u32 {
    with_game(|game| {
        let Turn::Seat(seat) = game.turn() else {
            return Err("no seat to move".into());
        };
        let mut legal = Vec::new();
        game.legal_actions(&mut legal);
        let names: Vec<String> = legal.iter().map(|&a| game.action_name(a)).collect();
        let state = game.seat_view(seat, view_seed).engine_state_json();
        Ok(json!({ "player": seat, "legal": legal, "names": names, "state": state }).to_string())
    })
}

#[no_mangle]
pub extern "C" fn poker_apply(action: u32) -> u32 {
    with_game(|game| {
        let (hand, cards) = (game.hand_number, game.hole);
        game.apply_action(action)?;
        if game.hand_number != hand {
            LAST_CARDS.set(Some(cards));
        }
        Ok(String::new())
    })
}

/// Both seats' card ids in the last finished hand, or null. For the page only: a bot never gets them.
#[no_mangle]
pub extern "C" fn poker_last_cards() -> u32 {
    reply(Ok(json!(LAST_CARDS.with_borrow(|c| *c)).to_string()))
}
