//! The shared `benchgame::testkit` contract suite: legal-move invariants, illegal-action
//! rejection without mutation, deterministic replay, private observations across seat
//! views, terminal scoring, and `from_engine_state_json` round-trips.

#[test]
fn contract_suite() {
    benchgame::testkit::contract_suite::<lotr_duel::LotrDuel>(&benchgame::testkit::KitCfg {
        seeds: vec![1, 2, 42, 2026, 20261128],
        games_per_seed: 4,
        max_moves: 400,
        view_samples: 8,
        expect_hidden: true,
    });
}
