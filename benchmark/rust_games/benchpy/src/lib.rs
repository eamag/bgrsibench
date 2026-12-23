//! `benchpy`: every Rust benchmark game as a Python state class.
//!
//! ```python
//! import benchpy
//! s = benchpy.new_game("harmonies", seed=1, config="side=A")   # or benchpy.HarmoniesState(1, "side=A")
//! s.legal_actions(); s.apply(a); s.is_terminal(); s.returns(); s.current_player()
//! v = s.seat_view(seat, seed)       # hidden information re-randomised for `seat`
//! s.observation(seat)               # JSON string (the only JSON on the API)
//! ```
//!
//! The methods `gameapi` calls (`copy`, `redraw`, `step`, `action_names`, `result`, `score`, `score_margin`,
//! `raw`) are defined too, so a state is a seat view as is. Adding a game: one crate implementing
//! `benchgame::Game`, one dependency line in Cargo.toml and one line in `register_games!` below.
//!
//! Harmonies also has its evaluation helpers (`harmonies_tools`): `score_breakdown`, `card_progress`,
//! `cube_options`, `features`, `feature_names`, `feature_docs`, `N_FEATURES`, `turn_outcomes` (src/harmonies_ext.rs).

use benchgame::{Game, SplitMix64, Turn};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::PyDict;

const CURRENT_PLAYER_CHANCE: i64 = -1;
const CURRENT_PLAYER_TERMINAL: i64 = -4; // OpenSpiel's convention

#[inline]
fn mix(a: u64, b: u64) -> u64 {
    SplitMix64(a ^ b.wrapping_mul(0x9E37_79B9_7F4A_7C15)).next_u64()
}

/// `rust_state_class!(Name, Type)` defines the generic Python state class of a game; a game-specific macro may
/// pass extra `#[pymethods]` items as a trailing `{ ... }` block (see `harmonies_state_class!`).
macro_rules! rust_state_class {
    ($pyname:ident, $ty:ty) => {
        rust_state_class!($pyname, $ty, {});
    };
    ($pyname:ident, $ty:ty, { $($extra:tt)* }) => {
        #[pyclass(module = "benchpy", skip_from_py_object)]
        #[derive(Clone)]
        pub struct $pyname {
            g: $ty,
            /// Generator for explicit chance nodes and for redraw seeds. Seat views get a fresh one.
            rng: SplitMix64,
        }

        impl $pyname {
            fn wrap(g: $ty, seed: u64) -> Self {
                Self { g, rng: SplitMix64(mix(seed, 0xC0FF_EE00)) }
            }

            fn resolve_chance(&mut self) {
                while self.g.turn() == Turn::Chance {
                    let outcomes = self.g.chance_outcomes();
                    if outcomes.is_empty() {
                        break;
                    }
                    let total: f64 = outcomes.iter().map(|o| o.1).sum();
                    let mut x = (self.rng.next_u64() >> 11) as f64 / (1u64 << 53) as f64 * total;
                    let mut pick = outcomes[outcomes.len() - 1].0;
                    for (a, p) in &outcomes {
                        if x < *p {
                            pick = *a;
                            break;
                        }
                        x -= p;
                    }
                    if self.g.apply_action(pick).is_err() {
                        break;
                    }
                }
            }

            fn do_apply(&mut self, action: i64) -> PyResult<()> {
                if action < 0 || action > u32::MAX as i64 {
                    return Err(PyValueError::new_err(format!("illegal action {action}")));
                }
                self.g.apply_action(action as u32).map_err(|e| PyValueError::new_err(format!("illegal action {action}: {e}")))?;
                self.resolve_chance();
                Ok(())
            }

            fn seat_of(&self, player: i64) -> PyResult<usize> {
                if player < 0 || player as usize >= self.g.num_players() {
                    return Err(PyValueError::new_err(format!("no seat {player}")));
                }
                Ok(player as usize)
            }
        }

        #[pymethods]
        impl $pyname {
            #[new]
            #[pyo3(signature = (seed = 0, config = ""))]
            fn py_init(seed: u64, config: &str) -> PyResult<Self> {
                let g = <$ty as Game>::new_game(seed, config).map_err(PyValueError::new_err)?;
                let mut s = Self::wrap(g, seed);
                s.resolve_chance();
                Ok(s)
            }

            /// A new game (same as the constructor).
            #[staticmethod]
            #[pyo3(name = "new", signature = (seed = 0, config = ""))]
            fn py_new(seed: u64, config: &str) -> PyResult<Self> {
                Self::py_init(seed, config)
            }

            #[classattr]
            fn game_name() -> &'static str {
                <$ty as Game>::NAME
            }

            #[pyo3(name = "clone")]
            fn py_clone(&self) -> Self {
                Clone::clone(self)
            }

            /// Independent copy (gameapi.copy).
            fn copy(&self) -> Self {
                Clone::clone(self)
            }

            fn __copy__(&self) -> Self {
                Clone::clone(self)
            }

            fn __deepcopy__(&self, _memo: &Bound<'_, PyAny>) -> Self {
                Clone::clone(self)
            }

            /// Engine-native access: the state itself.
            #[getter]
            fn raw(slf: Bound<'_, Self>) -> Bound<'_, Self> {
                slf
            }

            fn num_players(&self) -> usize {
                self.g.num_players()
            }

            fn num_distinct_actions(&self) -> usize {
                self.g.num_distinct_actions()
            }

            /// Seat to move; -1 at a chance node (never seen through the API), -4 when terminal.
            fn current_player(&self) -> i64 {
                match self.g.turn() {
                    Turn::Seat(s) => s as i64,
                    Turn::Chance => CURRENT_PLAYER_CHANCE,
                    Turn::Terminal => CURRENT_PLAYER_TERMINAL,
                }
            }

            fn legal_actions(&self) -> Vec<u32> {
                let mut out = Vec::with_capacity(64);
                if let Turn::Seat(_) = self.g.turn() {
                    self.g.legal_actions(&mut out);
                }
                out
            }

            fn action_name(&self, action: u32) -> String {
                self.g.action_name(action)
            }

            /// {action id: name} for every legal action, in id order.
            fn action_names<'py>(&self, py: Python<'py>) -> PyResult<Bound<'py, PyDict>> {
                let d = PyDict::new(py);
                let mut out = Vec::with_capacity(64);
                if let Turn::Seat(_) = self.g.turn() {
                    self.g.legal_actions(&mut out);
                }
                for a in out {
                    d.set_item(a, self.g.action_name(a))?;
                }
                Ok(d)
            }

            /// Apply a legal action in place (chance resolved inside). Raises ValueError if illegal.
            fn apply(&mut self, action: i64) -> PyResult<()> {
                self.do_apply(action)
            }

            /// Same as apply (gameapi.step).
            fn step(&mut self, action: i64) -> PyResult<()> {
                self.do_apply(action)
            }

            fn is_terminal(&self) -> bool {
                self.g.is_terminal()
            }

            /// Per-seat returns: +1 win, -1 loss, 0 draw or unfinished.
            fn returns(&self) -> Vec<f64> {
                self.g.returns()
            }

            fn result(&self, player: i64) -> PyResult<f64> {
                let s = self.seat_of(player)?;
                Ok(self.g.returns()[s])
            }

            /// Running score (game points) per seat.
            fn scores(&self) -> Vec<f64> {
                self.g.scores()
            }

            fn score(&self, player: i64) -> PyResult<f64> {
                let s = self.seat_of(player)?;
                Ok(self.g.scores()[s])
            }

            fn score_margin(&self, player: i64) -> PyResult<f64> {
                let s = self.seat_of(player)?;
                Ok(self.g.score_margin(s))
            }

            /// What `seat` can see, as a JSON string (json.loads it). Never hidden information.
            fn observation(&self, seat: i64) -> PyResult<String> {
                let s = self.seat_of(seat)?;
                Ok(self.g.observation_json(s))
            }

            /// A copy for `seat` with everything it cannot see re-randomised from `seed`.
            fn seat_view(&self, seat: i64, seed: u64) -> PyResult<Self> {
                let s = self.seat_of(seat)?;
                Ok(Self::wrap(self.g.seat_view(s, seed), mix(seed, 0x5EA7)))
            }

            /// Another sample of the hidden information for `player` (gameapi.redraw).
            fn redraw(&mut self, player: i64) -> PyResult<Self> {
                let s = self.seat_of(player)?;
                let seed = self.rng.next_u64();
                Ok(Self::wrap(self.g.seat_view(s, seed), seed))
            }

            /// Static facts (component catalogue, board geometry, action-id layout) as a JSON string.
            fn game_info(&self) -> String {
                self.g.game_info_json()
            }

            /// Full engine state of this copy as JSON. On a seat view the hidden fields are a resample.
            fn engine_state_json(&self) -> Option<String> {
                self.g.engine_state_json()
            }

            /// Rebuild a state from `engine_state_json()` output (contract v6.3: seat views sent to a bot in
            /// another process). `seed` seeds this copy's own generator (explicit chance nodes, redraw seeds).
            #[staticmethod]
            #[pyo3(signature = (json, seed = 0))]
            fn from_json(json: &str, seed: u64) -> PyResult<Self> {
                let g = <$ty as Game>::from_engine_state_json(json)
                    .ok_or_else(|| PyValueError::new_err("state JSON not readable for this game"))?;
                Ok(Self::wrap(g, seed))
            }

            fn __repr__(&self) -> String {
                format!("<{} {} player={} terminal={}>", stringify!($pyname), <$ty as Game>::NAME,
                        self.current_player(), self.g.is_terminal())
            }

            $($extra)*
        }
    };
}

// Game-specific extra methods (each module defines a `<game>_state_class!` macro that calls rust_state_class!).
#[macro_use]
mod harmonies_ext;

/// One registry list: define each game's Python class, and a named `fn(m, games)` that registers them.
/// Item shape: `"name" => PythonClass: crate::Type => class_macro?` (the class macro is for games with extra
/// methods, e.g. `harmonies_state_class`).
macro_rules! py_registry {
    (@class $pyname:ident, $ty:ty) => {
        rust_state_class!($pyname, $ty);
    };
    (@class $pyname:ident, $ty:ty, $class:ident) => {
        $class!($pyname, $ty);
    };
    ($fname:ident; $($name:literal => $pyname:ident : $ty:ty $(=> $class:ident)?),* $(,)?) => {
        $( py_registry!(@class $pyname, $ty $(, $class)?); )*

        fn $fname(m: &Bound<'_, PyModule>, games: &Bound<'_, PyDict>) -> PyResult<()> {
            $(
                m.add_class::<$pyname>()?;
                games.set_item($name, m.getattr(stringify!($pyname))?)?;
            )*
            Ok(())
        }
    };
}

/// Callback for the shared registry (`benchgame::each_rust_game!`, benchgame/src/registry.rs): every Rust
/// game is registered in exactly one place there, and the referee expands the same list.
macro_rules! shared_games {
    ($($items:tt)*) => { py_registry!(add_shared_games; $($items)*); };
}
benchgame::each_rust_game!(shared_games);

fn add_games(m: &Bound<'_, PyModule>) -> PyResult<()> {
    let games = PyDict::new(m.py());
    add_shared_games(m, &games)?;
    m.add("GAMES", games)?;
    Ok(())
}

/// new_game(name, seed=0, config="") -> state of the registered game `name`.
#[pyfunction]
#[pyo3(signature = (name, seed = 0, config = ""))]
fn new_game<'py>(py: Python<'py>, name: &str, seed: u64, config: &str) -> PyResult<Bound<'py, PyAny>> {
    let m = py.import("benchpy")?;
    let games = m.getattr("GAMES")?;
    let cls = games.get_item(name).map_err(|_| PyValueError::new_err(format!("unknown Rust game {name:?}")))?;
    cls.call1((seed, config))
}

#[pymodule]
fn benchpy(m: &Bound<'_, PyModule>) -> PyResult<()> {
    add_games(m)?;
    m.add_function(wrap_pyfunction!(new_game, m)?)?;
    Ok(())
}
