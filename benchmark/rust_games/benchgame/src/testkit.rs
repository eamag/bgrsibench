//! `testkit`: the shared contract suite every `benchgame::Game` must pass.
//!
//! One generic harness parameterised over any `Game`, checking the four contract properties:
//! legal moves (ascending, unique, in range; illegal ids rejected without mutation), deterministic
//! replay (same seed + same actions => identical states at every step), private observations
//! (`observation_json(seat)` is identical on the true state and on every `seat_view` resample of
//! it, and `seat_view` keeps legal actions, scores, terminality and `game_info` identical), and
//! terminal scoring (returns in {-1, 0, +1}, zero-sum pairs for two players, no legal actions at
//! terminal). Clone independence and `from_engine_state_json` round-trips are checked along the
//! way when the game provides `engine_state_json`.
//!
//! A game opts in from its own test crate:
//!
//! ```ignore
//! #[test]
//! fn contract_suite() {
//!     benchgame::testkit::contract_suite::<my_game::MyGame>(&benchgame::testkit::KitCfg {
//!         seeds: vec![1, 42, 2026],
//!         games_per_seed: 4,
//!         max_moves: 400,
//!         view_samples: 8,
//!         expect_hidden: true,
//!     });
//! }
//! ```
//!
//! The playout driver picks uniformly among `legal_actions` (explicit chance nodes without legal
//! actions are sampled by their probabilities), so the suite exercises real trajectories without
//! game-specific code.

use crate::{Game, SplitMix64, Turn};

/// Suite configuration; see the module docs.
pub struct KitCfg {
    /// Base seeds; each seed plays `games_per_seed` games with derived per-game seeds.
    pub seeds: Vec<u64>,
    /// Games per base seed (>= 1).
    pub games_per_seed: usize,
    /// Root decisions a game may take before the suite fails it as non-terminating.
    pub max_moves: usize,
    /// `seat_view` resamples checked per seat and decision.
    pub view_samples: usize,
    /// True if the game has hidden information: at least one `seat_view` must differ from the
    /// truth somewhere in the suite. False asserts the opposite (perfect information).
    pub expect_hidden: bool,
}

/// Seed for one game of the suite (never 0, spread over the 64-bit space).
fn game_seed(base: u64, idx: u64) -> u64 {
    let mut sm = SplitMix64(base ^ idx.wrapping_mul(0x51ED_270B_0C9E_E1D1));
    let s = sm.next_u64();
    if s == 0 {
        0x853c_49e6_748f_ea9b
    } else {
        s
    }
}

/// Seed for the k-th `seat_view` resample of one decision.
fn view_seed(dseed: u64, k: u64) -> u64 {
    SplitMix64(dseed ^ k.wrapping_mul(0x5DEE_CE66_D000_0001)).next_u64()
}

fn legal<G: Game>(g: &G) -> Vec<u32> {
    let mut out = Vec::with_capacity(64);
    g.legal_actions(&mut out);
    out
}

fn fail(msg: &str, gseed: u64, step: usize) -> ! {
    panic!("testkit: {msg} (game seed {gseed:#x}, decision {step})")
}

/// Run the whole suite; panics with a located message on the first violation.
pub fn contract_suite<G: Game>(cfg: &KitCfg) {
    assert!(!cfg.seeds.is_empty(), "testkit: no seeds configured");
    assert!(cfg.games_per_seed > 0, "testkit: games_per_seed must be >= 1");
    assert!(cfg.view_samples > 0, "testkit: view_samples must be >= 1");
    let mut saw_hidden = false;
    for &base in &cfg.seeds {
        for idx in 0..cfg.games_per_seed {
            let gseed = game_seed(base, idx as u64);
            let dseed = SplitMix64(gseed ^ 0xA5A5_5A5A_1234_5678).next_u64();
            let hidden = run_game::<G>(cfg, gseed, dseed);
            saw_hidden = saw_hidden || hidden;
        }
    }
    if cfg.expect_hidden {
        assert!(
            saw_hidden,
            "testkit: expect_hidden, but no seat_view ever differed from the truth \
             (seat_view does not re-randomise hidden information)"
        );
    } else {
        assert!(
            !saw_hidden,
            "testkit: perfect-information game, but a seat_view differed from the truth"
        );
    }
}

/// One random game. Returns whether any seat view differed from the true state.
fn run_game<G: Game>(cfg: &KitCfg, gseed: u64, dseed: u64) -> bool {
    let mut g = match G::new_game(gseed, "") {
        Ok(g) => g,
        Err(e) => fail(&format!("new_game({gseed:#x}, \"\") failed: {e}"), gseed, 0),
    };
    let mut replay = match G::new_game(gseed, "") {
        Ok(g) => g,
        Err(e) => fail(&format!("new_game for the replay run failed: {e}"), gseed, 0),
    };
    let n_players = g.num_players();
    assert!(n_players >= 1, "testkit: num_players = 0");
    let n_actions = g.num_distinct_actions();
    assert!(n_actions > 0, "testkit: num_distinct_actions = 0");
    assert_eq!(replay.num_players(), n_players, "testkit: num_players differs between games");
    let mut rng = SplitMix64(dseed);
    let mut saw_hidden = false;

    for step in 0..cfg.max_moves {
        if matches!(g.turn(), Turn::Terminal) != g.is_terminal() {
            fail("turn() and is_terminal() disagree", gseed, step);
        }
        let ls = legal(&g);

        // Legal-move invariants: strictly ascending (hence unique) and in range.
        for w in ls.windows(2) {
            assert!(w[0] < w[1], "testkit: legal_actions not strictly ascending: {ls:?} (seed {gseed:#x}, decision {step})");
        }
        if let Some(&a) = ls.iter().find(|&&a| a as usize >= n_actions) {
            fail(&format!("legal action {a} out of range (num_distinct_actions {n_actions})"), gseed, step);
        }

        match g.turn() {
            Turn::Terminal => {
                if !ls.is_empty() {
                    fail("legal actions at a terminal state", gseed, step);
                }
                check_returns::<G>(&g, n_players, gseed, step);
                return saw_hidden;
            }
            Turn::Chance if ls.is_empty() => {
                // Explicit chance node: sample an outcome id by its probability.
                let outcomes = g.chance_outcomes();
                if outcomes.is_empty() {
                    fail("chance node with no outcomes and no legal actions", gseed, step);
                }
                let total: f64 = outcomes.iter().map(|o| o.1).sum();
                assert!(total > 0.0, "testkit: chance probabilities sum to {total} (seed {gseed:#x}, decision {step})");
                let mut x = (rng.next_u64() >> 11) as f64 / (1u64 << 53) as f64 * total;
                let mut pick = outcomes[outcomes.len() - 1].0;
                for (a, p) in &outcomes {
                    if x < *p {
                        pick = *a;
                        break;
                    }
                    x -= p;
                }
                apply_and_replay::<G>(&mut g, &mut replay, pick, gseed, step);
                continue;
            }
            Turn::Seat(_) => {
                if ls.is_empty() {
                    fail("a seat to move with no legal actions (stuck state)", gseed, step);
                }
            }
            Turn::Chance => {}
        }

        // Illegal actions are rejected without mutating the state.
        if g.engine_state_json().is_some() {
            let before = g.engine_state_json();
            let bad = n_actions as u32;
            if g.apply_action(bad).is_ok() {
                fail(&format!("apply_action({bad}) out of range accepted"), gseed, step);
            }
            if g.engine_state_json().as_deref() != before.as_deref() {
                fail("state mutated by an out-of-range (illegal) action", gseed, step);
            }
            if let Some(a) = (0..n_actions as u32).find(|a| !ls.contains(a)) {
                if g.apply_action(a).is_ok() {
                    fail(&format!("illegal action {a} accepted"), gseed, step);
                }
                if g.engine_state_json().as_deref() != before.as_deref() {
                    fail(&format!("state mutated by illegal action {a}"), gseed, step);
                }
            }
        } else if g.apply_action(u32::MAX).is_ok() {
            fail("apply_action(u32::MAX) accepted", gseed, step);
        }

        // Action names resolve and are non-empty; score helpers exist for every seat.
        for &a in &ls {
            let name = g.action_name(a);
            assert!(!name.is_empty(), "testkit: empty action_name({a}) (seed {gseed:#x}, decision {step})");
        }
        for seat in 0..n_players {
            let _ = g.score_margin(seat);
        }

        // Private observations are identical on every seat-view resample. The acting seat's
        // legal set stays fixed; another seat can sample a different hand for the actor.
        for seat in 0..n_players {
            let obs = g.observation_json(seat);
            let scores = g.scores();
            let info = g.game_info_json();
            let vls = legal(&g);
            for k in 0..cfg.view_samples {
                let v = g.seat_view(seat, view_seed(dseed, k as u64));
                if v.observation_json(seat) != obs {
                    fail(&format!("seat {seat} observation changed across seat_view resample {k}"), gseed, step);
                }
                let view_legal = legal(&v);
                if g.turn() == Turn::Seat(seat) && view_legal != vls {
                    fail(&format!("seat {seat} legal actions changed across seat_view resample {k}"), gseed, step);
                }
                if v.scores() != scores {
                    fail(&format!("seat {seat} scores changed across seat_view resample {k}"), gseed, step);
                }
                if v.game_info_json() != info {
                    fail(&format!("seat {seat} game_info_json changed across seat_view resample {k}"), gseed, step);
                }
                if v.is_terminal() != g.is_terminal() {
                    fail(&format!("seat {seat} terminality changed across seat_view resample {k}"), gseed, step);
                }
                if let (Some(truth), Some(view)) = (g.engine_state_json(), v.engine_state_json()) {
                    if truth != view {
                        saw_hidden = true;
                    }
                    // A view must round-trip and remain the same view.
                    let rebuilt = match G::from_engine_state_json(&view) {
                        Some(r) => r,
                        None => fail("from_engine_state_json rejected a seat view it produced", gseed, step),
                    };
                    if rebuilt.engine_state_json().as_deref() != Some(view.as_str()) {
                        fail("engine_state_json round-trip is not stable", gseed, step);
                    }
                    if rebuilt.observation_json(seat) != obs {
                        fail("observation changed across from_engine_state_json round-trip", gseed, step);
                    }
                    if legal(&rebuilt) != view_legal {
                        fail("legal actions changed across from_engine_state_json round-trip", gseed, step);
                    }
                }
            }
        }

        // Clone independence (every 7th decision): an action applied on a clone leaves the
        // original untouched.
        if step % 7 == 0 && !ls.is_empty() {
            let pick = ls[rng.below(ls.len() as u64) as usize];
            if let Some(before) = g.engine_state_json() {
                let mut clone = g.clone();
                if clone.apply_action(pick).is_err() {
                    fail("a legal action failed on a clone", gseed, step);
                }
                if g.engine_state_json().as_deref() != Some(before.as_str()) {
                    fail("applying an action on a clone mutated the original", gseed, step);
                }
            } else {
                let mut clone = g.clone();
                if clone.apply_action(pick).is_err() {
                    fail("a legal action failed on a clone", gseed, step);
                }
            }
        }

        // Drive: pick a legal action uniformly and keep the replay run in lock-step.
        let pick = ls[rng.below(ls.len() as u64) as usize];
        apply_and_replay::<G>(&mut g, &mut replay, pick, gseed, step);
    }
    fail(&format!("game did not terminate within max_moves ({})", cfg.max_moves), gseed, cfg.max_moves);
}

/// Apply `action` on the main run and the replay run; they must stay identical.
fn apply_and_replay<G: Game>(g: &mut G, replay: &mut G, action: u32, gseed: u64, step: usize) {
    if let Err(e) = g.apply_action(action) {
        fail(&format!("legal action {action} failed to apply: {e}"), gseed, step);
    }
    if let Err(e) = replay.apply_action(action) {
        fail(&format!("replay diverged: action {action} rejected: {e}"), gseed, step);
    }
    if replay.scores() != g.scores() {
        fail("replay diverged in scores after the same action", gseed, step);
    }
    match (replay.turn(), g.turn()) {
        (Turn::Seat(a), Turn::Seat(b)) if a == b => {}
        (Turn::Chance, Turn::Chance) => {}
        (Turn::Terminal, Turn::Terminal) => {}
        (a, b) => fail(&format!("replay diverged in turn: {a:?} vs {b:?}"), gseed, step),
    }
    if let (Some(a), Some(b)) = (replay.engine_state_json(), g.engine_state_json()) {
        if a != b {
            fail("replay diverged: engine states differ after the same action", gseed, step);
        }
    }
}

fn check_returns<G: Game>(g: &G, n_players: usize, gseed: u64, step: usize) {
    let r = g.returns();
    assert_eq!(r.len(), n_players, "testkit: returns() length at terminal (seed {gseed:#x}, decision {step})");
    for (i, x) in r.iter().enumerate() {
        assert!(
            *x == -1.0 || *x == 0.0 || *x == 1.0,
            "testkit: returns[{i}] = {x} not in {{-1, 0, +1}} (seed {gseed:#x}, decision {step})"
        );
    }
    if n_players == 2 {
        let wins = r.iter().filter(|&&x| x == 1.0).count();
        let losses = r.iter().filter(|&&x| x == -1.0).count();
        assert!(
            (wins == 1 && losses == 1) || (wins == 0 && losses == 0),
            "testkit: two-player returns {r:?} are not a win/loss pair or a draw (seed {gseed:#x}, decision {step})"
        );
    }
    assert_eq!(g.scores().len(), n_players, "testkit: scores() length at terminal");
}
