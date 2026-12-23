//! SDK for community bots. A bot is one function:
//!
//! ```ignore
//! fn choose(obs: &arena_sdk::Observation, seed: u64) -> usize { 0 } // index into obs.legal
//! arena_sdk::export_policy!(choose);
//! ```
//!
//! # ABI version 1 (wasm32-unknown-unknown)
//!
//! Imports (the host rejects a module that imports anything else):
//! - `arena.fuel_left() -> i64`  fuel remaining for this decision. Deterministic, unlike a clock. Each call
//!   crosses into the host (microseconds), so poll it every few thousand search nodes, not every node.
//!
//! Exports:
//! - `memory`                          private linear memory with a declared maximum
//! - `arena_abi_version() -> i32`      must return [`ABI_VERSION`]
//! - `arena_input(len: i32) -> i32`    pointer to a buffer of at least `len` bytes for the observation
//! - `arena_decide(len: i32, seed: i64) -> i32`   index into the legal actions
//! - `arena_panic() -> i64`            optional: `ptr << 32 | len` of the last panic message
//!
//! Observation encoding, little endian, `str` = u32 byte length + UTF-8:
//! `"AOB1", u32 player, str game, str state, str info, u32 n_history, u32 history[n],
//!  u32 n_legal, (u32 action_id, str action_name)[n_legal]`
//!
//! There is no filesystem, clock, network or entropy. The same inputs in the same order give the same outputs.
//! One instance lives for one game, so statics / `thread_local!` carry state between moves of that game only.

pub const ABI_VERSION: u32 = 1;

/// What the acting seat can see. Hidden information is either absent or a resampled guess.
pub struct Observation<'a> {
    /// Seat to move: 0 or 1.
    pub player: u32,
    /// Game id from `submissions/games.toml`.
    pub game: &'a str,
    /// OpenSpiel games: the engine's observation string (the board). Rust games: the seat view as JSON.
    pub state: &'a str,
    /// OpenSpiel games: the information state string. Rust games: empty.
    pub info: &'a str,
    /// OpenSpiel perfect-information games: all action ids so far, chance included. Otherwise empty.
    pub history: Vec<u32>,
    /// Legal action ids. `choose` returns an index into this.
    pub legal: Vec<u32>,
    /// Human-readable name of each legal action, same order as `legal`.
    pub names: Vec<&'a str>,
}

struct Reader<'a>(&'a [u8]);

impl<'a> Reader<'a> {
    fn bytes(&mut self, n: usize) -> Option<&'a [u8]> {
        if n > self.0.len() {
            return None;
        }
        let (head, tail) = self.0.split_at(n);
        self.0 = tail;
        Some(head)
    }
    fn u32(&mut self) -> Option<u32> {
        Some(u32::from_le_bytes(self.bytes(4)?.try_into().ok()?))
    }
    fn str(&mut self) -> Option<&'a str> {
        let n = self.u32()? as usize;
        std::str::from_utf8(self.bytes(n)?).ok()
    }
}

impl<'a> Observation<'a> {
    pub fn parse(raw: &'a [u8]) -> Option<Self> {
        let mut r = Reader(raw);
        if r.bytes(4)? != b"AOB1" {
            return None;
        }
        let player = r.u32()?;
        let game = r.str()?;
        let state = r.str()?;
        let info = r.str()?;
        let n = r.u32()? as usize;
        let mut history = Vec::with_capacity(n.min(r.0.len() / 4));
        for _ in 0..n {
            history.push(r.u32()?);
        }
        let n = r.u32()? as usize;
        let mut legal = Vec::with_capacity(n.min(r.0.len() / 8));
        let mut names = Vec::with_capacity(n.min(r.0.len() / 8));
        for _ in 0..n {
            legal.push(r.u32()?);
            names.push(r.str()?);
        }
        Some(Observation { player, game, state, info, history, legal, names })
    }
}

#[cfg(target_arch = "wasm32")]
#[link(wasm_import_module = "arena")]
unsafe extern "C" {
    #[link_name = "fuel_left"]
    fn host_fuel_left() -> u64;
}

/// Fuel left in this decision. Running out forfeits the game (as a timeout).
pub fn fuel_left() -> u64 {
    #[cfg(target_arch = "wasm32")]
    {
        // SAFETY: the host function takes no arguments and touches no guest memory.
        unsafe { host_fuel_left() }
    }
    #[cfg(not(target_arch = "wasm32"))]
    {
        u64::MAX
    }
}

/// SplitMix64. Seed it with the `seed` passed to your policy.
pub struct Rng(pub u64);

impl Rng {
    pub fn next_u64(&mut self) -> u64 {
        self.0 = self.0.wrapping_add(0x9E37_79B9_7F4A_7C15);
        let mut z = self.0;
        z = (z ^ (z >> 30)).wrapping_mul(0xBF58_476D_1CE4_E5B9);
        z = (z ^ (z >> 27)).wrapping_mul(0x94D0_49BB_1331_11EB);
        z ^ (z >> 31)
    }
    /// A number in `0..n` (`n > 0`).
    pub fn below(&mut self, n: usize) -> usize {
        (self.next_u64() % n as u64) as usize
    }
}

/// Glue used by [`export_policy!`]. Not part of the API.
#[doc(hidden)]
pub mod rt {
    use super::Observation;
    use std::cell::RefCell;

    const MAX_INPUT: usize = 4 << 20;

    thread_local! {
        static INPUT: RefCell<Vec<u8>> = const { RefCell::new(Vec::new()) };
        static PANIC: RefCell<Vec<u8>> = const { RefCell::new(Vec::new()) };
        static HOOKED: std::cell::Cell<bool> = const { std::cell::Cell::new(false) };
    }

    pub fn input(len: usize) -> *mut u8 {
        if !HOOKED.get() {
            HOOKED.set(true);
            std::panic::set_hook(Box::new(|info| {
                let mut text = info.to_string().into_bytes();
                text.truncate(1024);
                PANIC.with(|p| {
                    if let Ok(mut p) = p.try_borrow_mut() {
                        *p = text;
                    }
                });
            }));
        }
        if len > MAX_INPUT {
            return std::ptr::null_mut();
        }
        INPUT.with_borrow_mut(|buf| {
            buf.resize(len, 0);
            buf.as_mut_ptr()
        })
    }

    pub fn decide(len: usize, seed: u64, policy: impl FnOnce(&Observation, u64) -> usize) -> u32 {
        INPUT.with_borrow(|buf| {
            let obs = buf.get(..len).and_then(Observation::parse).expect("malformed observation");
            u32::try_from(policy(&obs, seed)).unwrap_or(u32::MAX)
        })
    }

    pub fn panic_message() -> u64 {
        PANIC.with_borrow(|p| ((p.as_ptr() as usize as u64) << 32) | p.len() as u64)
    }
}

/// Export `fn(&Observation, u64) -> usize` as the bot's policy.
#[macro_export]
macro_rules! export_policy {
    ($policy:path) => {
        #[unsafe(no_mangle)]
        pub extern "C" fn arena_abi_version() -> u32 {
            $crate::ABI_VERSION
        }
        #[unsafe(no_mangle)]
        pub extern "C" fn arena_input(len: u32) -> *mut u8 {
            $crate::rt::input(len as usize)
        }
        #[unsafe(no_mangle)]
        pub extern "C" fn arena_decide(len: u32, seed: u64) -> u32 {
            $crate::rt::decide(len as usize, seed, $policy)
        }
        #[unsafe(no_mangle)]
        pub extern "C" fn arena_panic() -> u64 {
            $crate::rt::panic_message()
        }
    };
}
