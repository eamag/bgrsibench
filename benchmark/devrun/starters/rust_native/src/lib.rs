//! Native part of a Harmonies bot (template: copy it, rename it, change anything).
//!
//! Build:  ./native_template/build_native.sh     (writes harmonies_native.so next to bot.py)
//! Python: import harmonies_native
//!         a = harmonies_native.choose_action(obs["state"].engine_state_json(), seed)
//!
//! `obs["state"].engine_state_json()` is your seat view as the engine's own `harmonies::GameState` (serde JSON),
//! hidden information already re-randomised for your seat, so the whole rules engine (`harmonies::rules`,
//! `harmonies::scoring`, ...) runs natively on it. Parse it once per move, then search as long as `move_time_s`
//! allows. Evaluation helpers (score breakdown, features, turn outcomes): the `harmonies_tools` crate. One thread
//! only: no std::thread, rayon or other parallelism at play time.

use harmonies::{calculate_score, generate_legal_action_mask, step, Action, GameState};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;

fn parse(state_json: &str) -> PyResult<GameState> {
    serde_json::from_str(state_json).map_err(|e| PyValueError::new_err(format!("not a Harmonies state: {e}")))
}

/// Legal action ids in ascending order: the same ids as obs["legal_actions"].
fn legal(state: &GameState) -> Vec<u32> {
    let mask = generate_legal_action_mask(state);
    let mut out = Vec::new();
    for (w, &bits) in mask.0.iter().enumerate() {
        let mut b = bits;
        while b != 0 {
            out.push(w as u32 * 64 + b.trailing_zeros());
            b &= b - 1;
        }
    }
    out
}

/// legal_actions(state_json) -> list[int]
#[pyfunction]
fn legal_actions(state_json: &str) -> PyResult<Vec<u32>> {
    Ok(legal(&parse(state_json)?))
}

/// choose_action(state_json, seed=0) -> int. Example policy (replace it): the legal action after which the
/// player to move has the highest own score (one ply; ties broken by `seed`).
#[pyfunction]
#[pyo3(signature = (state_json, seed = 0))]
fn choose_action(state_json: &str, seed: u64) -> PyResult<u32> {
    let state = parse(state_json)?;
    let me = state.current_player as usize;
    let actions = legal(&state);
    let mut best = *actions.first().ok_or_else(|| PyValueError::new_err("no legal action (game over?)"))?;
    let mut best_key = (-1i64, 0u64);
    let mut rng = seed ^ 0x9E37_79B9_7F4A_7C15;
    for &a in &actions {
        let mut next = state; // GameState is a plain value: copying it is cheap
        let Some(action) = Action::from_id(a as usize) else { continue };
        if step(&mut next, action).is_err() {
            continue;
        }
        rng ^= rng << 13;
        rng ^= rng >> 7;
        rng ^= rng << 17;
        let key = (calculate_score(&next.players[me]).total as i64, rng);
        if key > best_key {
            best_key = key;
            best = a;
        }
    }
    Ok(best)
}

#[pymodule]
fn harmonies_native(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(legal_actions, m)?)?;
    m.add_function(wrap_pyfunction!(choose_action, m)?)?;
    Ok(())
}
