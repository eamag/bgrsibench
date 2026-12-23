//! Seeded random playouts: every game terminates within 140 root decisions with zero
//! illegal-action errors; replay determinism (same seed + same actions => identical
//! `engine_state_json` at every step); `from_engine_state_json` round-trips (state,
//! observation, legal actions) every 5th step.

use benchgame::{Game, SplitMix64, Turn};
use lotr_duel::LotrDuel;

fn legal(g: &LotrDuel) -> Vec<u32> {
    let mut out = Vec::with_capacity(64);
    g.legal_actions(&mut out);
    out
}

const GAMES: u64 = 120;

#[test]
fn fullgame_random_playouts() {
    let mut rng = SplitMix64(0xD1CE_B0A7_B0B5_1057);
    let mut reasons = std::collections::BTreeSet::new();
    let mut total_root = 0u32;
    for _ in 0..GAMES {
        let seed = rng.next_u64();
        let mut g = LotrDuel::new_game(seed, "").unwrap();
        let mut replay = LotrDuel::new_game(seed, "").unwrap();
        let mut root_decisions = 0u32;
        let mut steps = 0u32;
        loop {
            assert!(steps < 600, "game {seed} did not terminate");
            if matches!(g.turn(), Turn::Terminal) {
                break;
            }
            let ls = legal(&g);
            assert!(!ls.is_empty(), "stuck at step {steps} of game {seed}");
            assert!(ls.windows(2).all(|w| w[0] < w[1]), "ascending legal actions");
            // out-of-range and in-range-illegal actions are rejected without mutation
            if steps % 17 == 0 {
                let before = g.engine_state_json();
                assert!(g.apply_action(123).is_err(), "out-of-range accepted");
                assert_eq!(g.engine_state_json(), before, "mutated by an illegal action");
                if let Some(a) = (0..123u32).find(|a| !ls.contains(a)) {
                    assert!(g.apply_action(a).is_err(), "illegal action {a} accepted");
                    assert_eq!(g.engine_state_json(), before, "mutated by illegal action {a}");
                }
            }
            // Prefer building over discarding 3:1: with uniform picks about 40% of
            // takes are discards, almost every effect card is thrown away and every
            // playout collapses into the chapter-3 fallback.
            let pick = if ls.len() > 1 && rng.below(4) < 3 {
                let builders: Vec<u32> = ls.iter().copied().filter(|&a| !(20..40).contains(&a)).collect();
                if builders.is_empty() {
                    ls[rng.below(ls.len() as u64) as usize]
                } else {
                    builders[rng.below(builders.len() as u64) as usize]
                }
            } else {
                ls[rng.below(ls.len() as u64) as usize]
            };
            g.apply_action(pick).unwrap();
            if pick < 43 {
                root_decisions += 1;
            }
            steps += 1;
            // replay lock-step: identical state after the same action list
            replay.apply_action(pick).unwrap();
            assert_eq!(
                replay.engine_state_json().as_deref(),
                g.engine_state_json().as_deref(),
                "replay diverged at step {steps} of game {seed}"
            );
            // serde round-trip every 5th step
            if steps % 5 == 0 {
                let snap = g.engine_state_json().unwrap();
                let rebuilt = LotrDuel::from_engine_state_json(&snap).unwrap();
                assert_eq!(rebuilt.engine_state_json().as_deref(), Some(snap.as_str()));
                for seat in 0..2 {
                    assert_eq!(rebuilt.observation_json(seat), g.observation_json(seat));
                }
                assert_eq!(legal(&rebuilt), legal(&g));
                assert_eq!(rebuilt.turn(), g.turn());
                assert_eq!(rebuilt.scores(), g.scores());
            }
        }
        assert!(
            root_decisions <= 140,
            "game {seed} took {root_decisions} root decisions"
        );
        total_root += root_decisions;
        let v = g.state.victory.expect("terminal implies victory");
        reasons.insert(v.reason);
        let r = g.returns();
        assert!(r.len() == 2);
        assert!(
            (r[0] == 1.0 && r[1] == -1.0)
                || (r[0] == -1.0 && r[1] == 1.0)
                || (r[0] == 0.0 && r[1] == 0.0)
        );
        assert_eq!(legal(&g).len(), 0, "no legal actions at terminal");
    }
    assert!(GAMES >= 100);
    // the playouts exercise more than one way to end the game
    assert!(
        reasons.len() >= 2,
        "expected at least 2 distinct victory reasons, got {reasons:?}"
    );
    // and the games are not degenerate: on average well inside the root-decision cap
    assert!(total_root / GAMES as u32 <= 80);
}

#[test]
fn same_action_list_replays_identically() {
    // Record one game's action list, then rebuild from the seed and the list alone.
    let mut rng = SplitMix64(0xFEED_C0DE);
    for _ in 0..8 {
        let seed = rng.next_u64();
        let mut g = LotrDuel::new_game(seed, "").unwrap();
        let mut actions: Vec<u32> = vec![];
        while !matches!(g.turn(), Turn::Terminal) {
            let ls = legal(&g);
            let pick = ls[rng.below(ls.len() as u64) as usize];
            g.apply_action(pick).unwrap();
            actions.push(pick);
        }
        let end_state = g.engine_state_json().unwrap();
        let mut h = LotrDuel::new_game(seed, "").unwrap();
        for &a in &actions {
            h.apply_action(a).unwrap();
        }
        assert_eq!(h.engine_state_json().as_deref(), Some(end_state.as_str()));
        assert_eq!(h.returns(), g.returns());
    }
}
