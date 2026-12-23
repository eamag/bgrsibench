//! What the referee would send a submitted Harmonies bot in a given position, built by the referee's own game
//! crate (`benchmark/rust_games/harmonies`), so that the play page does not re-implement it.
//!
//! The host writes the engine state JSON into `input(len)` and calls `observe(seed)`, which returns
//! `ptr << 32 | len` of `{"player", "state", "legal", "names"}`, or 0 when there is nothing to decide.

use std::cell::RefCell;

use benchgame::{Game, Turn};
use harmonies::Harmonies;
use serde_json::json;

thread_local! {
    static BUFFER: RefCell<Vec<u8>> = const { RefCell::new(Vec::new()) };
}

#[no_mangle]
pub extern "C" fn input(len: usize) -> *mut u8 {
    BUFFER.with_borrow_mut(|buffer| {
        buffer.clear();
        buffer.resize(len, 0);
        buffer.as_mut_ptr()
    })
}

#[no_mangle]
pub extern "C" fn observe(seed: u64) -> u64 {
    BUFFER.with_borrow_mut(|buffer| {
        let Some(out) = std::str::from_utf8(buffer)
            .ok()
            .and_then(|json| observation(json, seed))
        else {
            return 0;
        };
        *buffer = out.into_bytes();
        ((buffer.as_ptr() as u64) << 32) | buffer.len() as u64
    })
}

/// As `benchmark/arena/play.py` `observation()`: legal ids and names from the true state, and the state the
/// seat to move may see, with everything hidden from it resampled from `seed`.
fn observation(state_json: &str, seed: u64) -> Option<String> {
    let game = Harmonies::from_engine_state_json(state_json)?;
    let Turn::Seat(seat) = game.turn() else {
        return None;
    };
    let mut legal = Vec::new();
    game.legal_actions(&mut legal);
    let names: Vec<String> = legal.iter().map(|&a| game.action_name(a)).collect();
    let state = game.seat_view(seat, seed).engine_state_json()?;
    Some(json!({"player": seat, "state": state, "legal": legal, "names": names}).to_string())
}
