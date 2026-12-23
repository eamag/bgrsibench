//! C ABI over `dune_native` for the browser. One game per module instance, numbers in, UTF-8 out:
//! every call that returns text leaves it in a buffer read with `dune_out_ptr` / `dune_out_len`.
//! Returns 1 on success, 0 on failure (the buffer then holds the message).

use std::cell::RefCell;

use benchgame::{Game, Turn};
use dune_native::DuneNative;
use serde_json::{json, Map, Value};

thread_local! {
    static GAME: RefCell<Option<DuneNative>> = const { RefCell::new(None) };
    static OUT: RefCell<Vec<u8>> = const { RefCell::new(Vec::new()) };
}

fn put(text: String) {
    OUT.with_borrow_mut(|out| *out = text.into_bytes());
}

#[no_mangle]
pub extern "C" fn dune_out_ptr() -> *const u8 {
    OUT.with_borrow(|out| out.as_ptr())
}

#[no_mangle]
pub extern "C" fn dune_out_len() -> usize {
    OUT.with_borrow(Vec::len)
}

fn reply(result: Result<String, String>) -> u32 {
    let ok = u32::from(result.is_ok());
    put(result.unwrap_or_else(|e| e));
    ok
}

fn with_game(f: impl FnOnce(&mut DuneNative) -> Result<String, String>) -> u32 {
    reply(GAME.with_borrow_mut(|game| f(game.as_mut().ok_or("no game in progress")?)))
}

fn seat_to_move(game: &DuneNative) -> Option<usize> {
    match game.turn() {
        Turn::Seat(seat) => Some(seat),
        _ => None,
    }
}

#[no_mangle]
pub extern "C" fn dune_new(seed: u32) -> u32 {
    std::panic::set_hook(Box::new(|info| put(info.to_string())));
    reply(DuneNative::new_game(u64::from(seed), "").map(|game| {
        GAME.set(Some(game));
        String::new()
    }))
}

/// What `seat` may see, plus whose turn it is. Legal actions are included only on that seat's turn.
#[no_mangle]
pub extern "C" fn dune_view(seat: u32) -> u32 {
    with_game(|game| {
        let seat = seat as usize;
        let current = seat_to_move(game);
        let observation: Value =
            serde_json::from_str(&game.observation_json(seat)).map_err(|e| e.to_string())?;
        let (legal, names) = if current == Some(seat) { actions(game) } else { Default::default() };
        Ok(json!({
            "current": current,
            "terminal": game.is_terminal(),
            "winners": game.state.winners,
            "legal": legal,
            "names": names,
            "observation": observation,
        })
        .to_string())
    })
}

/// The referee's legal actions and their names (benchmark/arena/play.py `legal_and_names`).
fn actions(game: &DuneNative) -> (Vec<u32>, Vec<String>) {
    let mut legal = Vec::new();
    game.legal_actions(&mut legal);
    let names = legal.iter().map(|&a| game.action_name(a)).collect();
    (legal, names)
}

#[no_mangle]
pub extern "C" fn dune_legal() -> u32 {
    with_game(|game| {
        let (legal, names) = actions(game);
        Ok(json!({ "player": seat_to_move(game), "legal": legal, "names": names }).to_string())
    })
}

/// The bot's `state` string: the seat view of the seat to move (hidden information resampled from
/// `view_seed`), as `engine_state_json`. Pass it on unparsed: it holds 64-bit integers.
#[no_mangle]
pub extern "C" fn dune_seat_state(view_seed: u64) -> u32 {
    with_game(|game| {
        let seat = seat_to_move(game).ok_or("no seat to move")?;
        game.seat_view(seat, view_seed)
            .engine_state_json()
            .ok_or_else(|| "state is not serialisable".to_string())
    })
}

#[no_mangle]
pub extern "C" fn dune_apply(action: u32) -> u32 {
    with_game(|game| game.apply_action(action).map(|()| String::new()))
}

/// Card, space, conflict and leader definitions from the engine's embedded data pack.
#[no_mangle]
pub extern "C" fn dune_catalog() -> u32 {
    reply((|| {
        let data = dune_native::data::load().ok_or("invalid rules data")?;
        let (starters, market) = data.starting_card_decks()?;
        let reserves = data.reserve_piles().ok_or("invalid reserve piles")?;
        let mut cards = Map::new();
        for card in starters.iter().chain(&market).chain(reserves.iter().map(|r| &r.card)) {
            cards.insert(card.key.clone(), json!(card));
        }
        Ok(json!({
            "cards": cards,
            "spaces": data.space_defs(),
            "leaders": data.leaders,
            "schemes": data.intrigue_deck.iter().map(|c| c.key.as_str()).collect::<Vec<_>>(),
            "conflicts": data.conflicts.iter()
                .map(|(key, c)| (key.clone(), json!(c.name)))
                .collect::<Map<_, _>>(),
        })
        .to_string())
    })())
}
