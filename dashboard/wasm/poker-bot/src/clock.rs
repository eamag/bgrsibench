//! `std::time::Instant` for the bot's engine: WebAssembly has no clock, so time is the fuel the host has
//! taken since. The host gives 1e9 units a second (src/lib/arena/arenaBot.ts).

use std::time::Duration;

pub struct Instant(u64);

impl Instant {
    pub fn now() -> Self {
        Instant(ticks())
    }

    pub fn elapsed(&self) -> Duration {
        Duration::from_nanos(self.0.saturating_sub(ticks()))
    }
}

/// Counts down.
#[cfg(target_arch = "wasm32")]
fn ticks() -> u64 {
    arena_sdk::fuel_left()
}

#[cfg(not(target_arch = "wasm32"))]
fn ticks() -> u64 {
    use std::sync::OnceLock;
    static START: OnceLock<std::time::Instant> = OnceLock::new();
    u64::MAX - START.get_or_init(std::time::Instant::now).elapsed().as_nanos() as u64
}

/// Milliseconds the host allows for this decision.
pub fn budget_ms() -> f64 {
    #[cfg(target_arch = "wasm32")]
    return arena_sdk::fuel_left() as f64 / 1e6;
    #[cfg(not(target_arch = "wasm32"))]
    return 100.0;
}
