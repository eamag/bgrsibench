//! Claude Sonnet 5.6's poker bot (its benchmark build) for the browser: a port of its bot.py on top of its
//! own Rust engine, behind the arena ABI. `build.sh` supplies the engine and its trained tables.
//!
//! Left out: the pure-Python fallback, which only ran when the native engine could not load.

pub mod bot;
mod clock;

pub mod pk {
    //! The bot's engine, as published with the build.
    #![allow(dead_code, clippy::all)]

    pub const K_FLOP: usize = 256;
    pub const K_TURN: usize = 200;
    pub const K_RIVER: usize = 200;

    pub mod abstraction {
        include!(concat!(env!("POKER_BOT_PK"), "/abstraction.rs"));
    }
    pub mod cards {
        include!(concat!(env!("POKER_BOT_PK"), "/cards.rs"));
    }
    pub mod eval {
        include!(concat!(env!("POKER_BOT_PK"), "/eval.rs"));
    }
    pub mod features {
        include!(concat!(env!("POKER_BOT_PK"), "/features.rs"));
    }
    pub mod river {
        include!(concat!(env!("POKER_BOT_PK"), "/river.rs"));
    }
    pub mod runtime {
        include!(concat!(env!("POKER_BOT_PK"), "/runtime.rs"));
    }
    pub mod tree {
        include!(concat!(env!("POKER_BOT_PK"), "/tree.rs"));
    }

    pub static STRATEGY: &[u8] = include_bytes!(concat!(env!("POKER_BOT_PK"), "/strategy.bin"));
    pub static TABLES: &[u8] = include_bytes!(concat!(env!("POKER_BOT_PK"), "/tables.bin"));
}

use arena_sdk::Observation;
use benchgame::Game;
use std::cell::RefCell;

thread_local! {
    static BOT: RefCell<Option<bot::Bot>> = const { RefCell::new(None) };
}

fn choose(obs: &Observation, seed: u64) -> usize {
    let clock = clock::Instant::now();
    let budget = clock::budget_ms();
    let state = poker::Poker::from_engine_state_json(obs.state).expect("a poker state");
    let view = state.observation_json(obs.player as usize);
    let action = BOT.with_borrow_mut(|slot| {
        let bot = slot.get_or_insert_with(|| bot::Bot::new(obs.player as usize, seed));
        // The bot spends half of its move time at most, as in the benchmark (50 of 100 ms).
        bot.act(&view, &obs.legal, &|| budget / 2.0 - clock.elapsed().as_secs_f64() * 1000.0)
    });
    obs.legal.iter().position(|&a| a == action).expect("a legal action")
}

arena_sdk::export_policy!(choose);
