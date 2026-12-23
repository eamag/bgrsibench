//! Game-specific hidden-information assertions beyond the shared contract suite:
//! seat views keep every public field and the observation identical while actually
//! re-randomising what the seat cannot see (facedown slots, unseen discard, unknown
//! alliance tokens), and the RecoverPlay / pair-pick knowledge asymmetries hold.

use benchgame::Game;
use lotr_duel::rules::CHOICE_BASE;
use lotr_duel::state::{DiscardCard, GameState};
use lotr_duel::types::*;
use lotr_duel::LotrDuel;

fn facedown_cards(s: &GameState) -> Vec<u8> {
    (0..20)
        .filter(|&i| !s.slots[i].taken && !s.slot_visible(i))
        .map(|i| s.slots[i].card)
        .collect()
}

#[test]
fn views_keep_public_state_and_observation() {
    let g = LotrDuel::new_game(7, "").unwrap();
    assert!(!facedown_cards(&g.state).is_empty(), "the setup state has facedown slots");
    for seat in 0..2 {
        let obs = g.observation_json(seat);
        for k in 0..16u64 {
            let v = g.seat_view(seat, k.wrapping_mul(7919).wrapping_add(3));
            assert_eq!(v.observation_json(seat), obs, "observation identical");
            // public fields stay fixed
            assert_eq!(v.state.chapter, g.state.chapter);
            assert_eq!(v.state.turn, g.state.turn);
            assert_eq!(v.state.players, g.state.players);
            assert_eq!(v.state.units, g.state.units);
            assert_eq!(v.state.forts, g.state.forts);
            assert_eq!(v.state.market, g.state.market);
            assert_eq!(v.state.market_len, g.state.market_len);
            assert_eq!(v.state.landmark_stack_len, g.state.landmark_stack_len);
            assert_eq!(v.state.discard_len, g.state.discard_len);
            assert_eq!(v.state.choice, g.state.choice);
            assert_eq!(v.state.extra, g.state.extra);
            assert_eq!(v.state.victory, g.state.victory);
            assert_eq!(v.state.rng_state != 0, true);
            // per-entry public knowledge
            for d in 0..g.state.discard_len as usize {
                assert_eq!(v.state.discard[d].seen, g.state.discard[d].seen);
                if g.state.discard[d].seen & (1 << seat) != 0 {
                    assert_eq!(v.state.discard[d].card, g.state.discard[d].card);
                }
            }
            for i in 0..20 {
                assert_eq!(v.state.slots[i].taken, g.state.slots[i].taken);
                if g.state.slot_visible(i) {
                    assert_eq!(v.state.slots[i].card, g.state.slots[i].card);
                }
            }
            assert_eq!(v.state.stack_known, g.state.stack_known);
            for r in 0..6 {
                assert_eq!(v.state.stack_len(r as u8), g.state.stack_len(r as u8));
                for pos in 0..g.state.stack_len(r as u8) {
                    if g.state.stack_known[r][pos] {
                        assert_eq!(v.state.stacks[r][pos], g.state.stacks[r][pos]);
                    }
                }
            }
            // contract-relevant behaviours identical
            let (mut la, mut lb) = (Vec::new(), Vec::new());
            v.legal_actions(&mut la);
            g.legal_actions(&mut lb);
            assert_eq!(la, lb);
            assert_eq!(v.scores(), g.scores());
            assert_eq!(v.game_info_json(), g.game_info_json());
            assert_eq!(v.turn(), g.turn());
        }
    }
}

#[test]
fn facedown_slot_identities_resample() {
    let g = LotrDuel::new_game(11, "").unwrap();
    let truth = facedown_cards(&g.state);
    assert!(truth.len() >= 3, "several facedown slots");
    let mut saw_diff = false;
    for k in 0..64u64 {
        let v = g.seat_view(0, k.wrapping_mul(104729).wrapping_add(1));
        if facedown_cards(&v.state) != truth {
            saw_diff = true;
            break;
        }
    }
    assert!(saw_diff, "facedown slot identities actually resample");
    // card conservation: the seat cannot tell the facedown display cards from the
    // hidden chapter leftovers, so the union of the two is a permutation of the truth's
    fn hidden_cards(s: &GameState, seat: usize) -> Vec<u8> {
        let mut v = facedown_cards(s);
        v.extend(
            s.discard[..s.discard_len as usize]
                .iter()
                .filter(|d| d.seen & (1 << seat) == 0)
                .map(|d| d.card),
        );
        v.sort();
        v
    }
    let v = g.seat_view(0, 4242);
    assert_eq!(hidden_cards(&v.state, 0), hidden_cards(&g.state, 0), "the unseen pool is conserved");
}

#[test]
fn recover_choice_knowledge_asymmetry() {
    let mut s = GameState::blank();
    s.turn = 0; // Fellowship resolves the RecoverPlay effect
    s.discard[0] = DiscardCard { card: 50, seen: 0 }; // hidden from both
    s.discard[1] = DiscardCard { card: 28, seen: 2 }; // known to Sauron only
    s.discard[2] = DiscardCard { card: 30, seen: 0 }; // hidden from both
    s.discard_len = 3;
    s.queue[0] = Effect::RecoverPlay;
    s.queue_len = 1;
    s.drain();
    assert_eq!(s.choice.as_ref().unwrap().kind, ChoiceKind::Recover);
    // at choice creation the acting seat learned the whole discard
    assert_eq!(s.discard[0].seen, 1);
    assert_eq!(s.discard[1].seen, 3);
    assert_eq!(s.discard[2].seen, 1);
    let g = LotrDuel::from_state(s);

    // the chooser's view keeps every discard identity fixed
    for k in 0..32u64 {
        let v = g.seat_view(0, k.wrapping_mul(15485863).wrapping_add(5));
        for d in 0..3 {
            assert_eq!(v.state.discard[d].card, g.state.discard[d].card);
        }
        assert_eq!(v.observation_json(0), g.observation_json(0));
    }

    // the opponent keeps what it saw and resamples the rest
    let mut saw_resample = false;
    for k in 0..64u64 {
        let v = g.seat_view(1, k.wrapping_mul(2654435761).wrapping_add(9));
        assert_eq!(v.state.discard[1].card, g.state.discard[1].card, "seen by seat 1");
        let got: Vec<u8> = [0usize, 2].iter().map(|&d| v.state.discard[d].card).collect();
        let truth: Vec<u8> = [0usize, 2].iter().map(|&d| g.state.discard[d].card).collect();
        if got != truth {
            saw_resample = true;
        }
        assert_eq!(v.observation_json(1), g.observation_json(1));
    }
    assert!(saw_resample, "the opponent's view resamples the unseen discard");
}

#[test]
fn pair_pick_revealed_tokens_stay_known() {
    let mut s = GameState::blank();
    s.turn = 0;
    s.players[0].races[0] = 1;
    s.players[0].race_order[0] = RACE_ELVES;
    s.players[0].race_order_len = 1;
    s.stacks[0] = [2, 0, 1]; // Elves top 2: token ids 2 and 0 revealed
    s.queue[0] = Effect::AddRace(RACE_ELVES);
    s.queue_len = 1;
    s.drain();
    let ch = s.choice.clone().unwrap();
    assert_eq!(ch.kind, ChoiceKind::Token);
    assert_eq!(ch.options[..2], [2, 0], "global token ids revealed in stack order");
    assert!(s.stack_known[0][0] && s.stack_known[0][1]);
    // take the top token; the other revealed one returns to the top, still known
    s.apply(CHOICE_BASE).unwrap();
    assert_eq!(s.stacks[0], [0, 1, NO_TOKEN]);
    assert!(s.stack_known[0][0], "the returned top stays known");
    assert!(!s.stack_known[0][1], "the bottom was never revealed");
    let g = LotrDuel::from_state(s);
    for seat in 0..2 {
        for k in 0..32u64 {
            let v = g.seat_view(seat, k.wrapping_mul(31337).wrapping_add(11));
            assert_eq!(
                v.state.stacks[0][0], g.state.stacks[0][0],
                "the revealed-and-returned top stays fixed in every view"
            );
            assert_eq!(v.state.stack_len(0), g.state.stack_len(0));
            assert_eq!(v.observation_json(seat), g.observation_json(seat));
        }
    }
}
