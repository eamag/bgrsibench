//! Rule semantics, constructed directly on `GameState` (dune_native TDD style): pricing,
//! conflicts, alliance triggers, ring track, win checks, chapter flow, token effects.

use lotr_duel::data::{CARDS, LANDMARKS, MANEUVER_ACTIONS};
use lotr_duel::rules::{setup, Price, CHOICE_BASE, EXTRA_NONE, EXTRA_PENDING};
use lotr_duel::state::{DiscardCard, GameState};
use lotr_duel::types::*;

fn blank() -> GameState {
    GameState::blank()
}

/// Make exactly `keep` slots available (all others taken).
fn only_slots(s: &mut GameState, keep: &[usize]) {
    for (i, slot) in s.slots.iter_mut().enumerate() {
        slot.taken = !keep.contains(&i);
    }
}

/// Put `card` in slot `i` and make only that slot available.
fn offer_card(s: &mut GameState, i: usize, card: u8) {
    only_slots(s, &[i]);
    s.slots[i].card = card;
    s.slots[i].taken = false;
}

/// Queue exactly one effect.
fn q(s: &mut GameState, e: Effect) {
    s.queue[0] = e;
    s.queue_len = 1;
}

/// Apply the pending choice's option with the given payload.
fn pick(s: &mut GameState, payload: u8) {
    let k = {
        let ch = s.choice.as_ref().expect("pending choice");
        ch.options[..ch.options_len as usize]
            .iter()
            .position(|&v| v == payload)
            .expect("payload among options")
    };
    s.apply(CHOICE_BASE + k as u32).unwrap();
}

/// Apply the trailing skip option of the pending choice.
fn pick_skip(s: &mut GameState) {
    let ch = s.choice.as_ref().expect("pending choice");
    let last = ch.options_len as u32 - 1;
    assert_eq!(ch.options[last as usize], SKIP, "skip is the last option");
    s.apply(CHOICE_BASE + last).unwrap();
}

// ------------------------------------------------------------------
// pricing
// ------------------------------------------------------------------

#[test]
fn price_with_permanent_skills() {
    let mut s = blank();
    s.turn = 0;
    // ch1-21 requires Ruse 1
    assert_eq!(s.price_card(20).coins, 1);
    // played ch1-13 grants Ruse 1 (permanent, reusable — never consumed)
    s.players[0].played[0] = 12;
    s.players[0].played_len = 1;
    assert_eq!(s.price_card(20).coins, 0);
    // the same skill also discounts a different card in the same turn
    assert_eq!(s.price_card(39).coins, 1, "coin part remains (ch2-17: Ruse 1 + 1 coin)");
    // ch2-07 requires Strength 1 + Courage 2
    assert_eq!(s.price_card(29).coins, 3);
    s.players[0].played[1] = 16; // ch1-17: Courage 1
    s.players[0].played_len = 2;
    assert_eq!(s.price_card(29).coins, 2);
}

#[test]
fn price_with_flexible_skill() {
    let mut s = blank();
    s.turn = 0;
    s.players[0].played[0] = 39; // ch2-17: optional Knowledge-or-Leadership
    s.players[0].played_len = 1;
    // ch2-13 requires Leadership 1 → the flex point covers it
    assert_eq!(s.price_card(35).coins, 0);
    // Helm's Deep: Ruse 3, Knowledge 1, Leadership 2 → 6 missing, one covered
    assert_eq!(s.price_landmark(4).coins, 5);
    // two flex points combine (optional ch2-18 + optional ch2-17)
    s.players[0].played[1] = 40; // ch2-18: optional Ruse/Strength/Courage
    s.players[0].played_len = 2;
    assert_eq!(s.price_card(36).coins, 1, "ch2-14: Courage 2, both flexed, + 1 coin");
}

#[test]
fn price_with_any_skill_token() {
    let mut s = blank();
    s.turn = 0;
    s.players[0].tokens[0] = 2; // Elves-2: BENEFIT_FROM_ANY_SKILL
    s.players[0].tokens_len = 1;
    // ch2-17 requires Ruse 1 + 1 coin → any-skill covers the Ruse
    assert_eq!(s.price_card(39).coins, 1);
    // Helm's Deep: 6 missing → 5
    assert_eq!(s.price_landmark(4).coins, 5);
    // the any-skill token stacks with an optional skill card
    s.players[0].played[0] = 40; // ch2-18: optional Ruse/Strength/Courage
    s.players[0].played_len = 1;
    assert_eq!(s.price_card(36).coins, 1, "ch2-14 Courage 2: flex + any-skill, + 1 coin");
}

#[test]
fn landmark_surcharge_and_dwarves_ignore() {
    let mut s = blank();
    s.turn = 0;
    // Bree: Strength 3, Courage 2, Leadership 1 → 6 missing
    assert_eq!(s.price_landmark(6).coins, 6);
    s.forts[5] = 0; // Fellowship owns Arnor's fortress
    s.forts[2] = 0; // and Gondor's
    assert_eq!(s.price_landmark(6).coins, 8, "+1 coin per owned fortress");
    // Dwarves-0 (token 6) ignores the surcharge
    s.players[0].tokens[0] = 6;
    s.players[0].tokens_len = 1;
    assert_eq!(s.price_landmark(6).coins, 6);
    // only the taker's forts count
    s.forts[1] = 1; // Sauron's fortress in Rohan
    assert_eq!(s.price_landmark(6).coins, 6);
}

#[test]
fn chaining_makes_card_free() {
    let mut s = blank();
    s.turn = 0;
    // ch2-01 requires HARP (granted by ch1-01): Courage 1, Knowledge 1, Leadership 1
    assert_eq!(s.price_card(23).coins, 3);
    s.players[0].played[0] = 0; // ch1-01 grants HARP
    s.players[0].played_len = 1;
    assert_eq!(s.price_card(23), Price { coins: 0, chain: true });
    // an unrelated granter does not help: ch1-02 grants ANVIL, ch2-01 wants HARP
    s.players[0].played[0] = 1; // ch1-02
    assert_eq!(s.price_card(23), Price { coins: 3, chain: false });
}

// ------------------------------------------------------------------
// conflicts on the central board
// ------------------------------------------------------------------

#[test]
fn placement_conflict_math() {
    let mut s = blank();
    s.turn = 1; // Sauron places into Fellowship-held Arnor
    s.units[5] = [2, 0];
    q(&mut s, Effect::PlaceUnits { n: 1, split: false, mask: 0x20 });
    s.drain();
    // both sides lose min(2, 1) = 1: [2,1] -> [1,0]
    assert_eq!(s.units[5], [1, 0]);
}

#[test]
fn suicide_move_allowed() {
    let mut s = blank();
    s.turn = 0;
    s.units[5] = [1, 0]; // Arnor: 1 Fellowship
    s.units[4] = [0, 1]; // Rhovanion: 1 Sauron (adjacent)
    q(&mut s, Effect::MoveUnits(1));
    s.drain();
    let ch = s.choice.as_ref().unwrap();
    assert_eq!(ch.kind, ChoiceKind::Move);
    // moving into the enemy region is offered even though the mover dies
    assert!(ch.options[..ch.options_len as usize].contains(&(5 * 8 + 4)));
    pick(&mut s, 5 * 8 + 4);
    assert_eq!(s.units[5], [0, 0], "the mover left Arnor");
    assert_eq!(s.units[4], [0, 0], "both units died in Rhovanion");
}

#[test]
fn fortress_never_fights() {
    let mut s = blank();
    s.turn = 1;
    s.forts[5] = 0; // Fellowship fortress in Arnor, no units there
    q(&mut s, Effect::PlaceUnits { n: 2, split: false, mask: 0x20 });
    s.drain();
    assert_eq!(s.units[5], [0, 2], "placement into a fortress region takes no losses");
    assert_eq!(s.forts[5], 0, "the fortress itself is untouched");
}

// ------------------------------------------------------------------
// alliance triggers
// ------------------------------------------------------------------

#[test]
fn pair_trigger_at_second_symbol() {
    let mut s = blank();
    s.turn = 0;
    s.players[0].races[0] = 1;
    s.players[0].race_order[0] = RACE_ELVES;
    s.players[0].race_order_len = 1;
    q(&mut s, Effect::AddRace(RACE_ELVES));
    s.drain();
    let ch = s.choice.as_ref().unwrap();
    assert_eq!(ch.kind, ChoiceKind::Token);
    assert_eq!(ch.options_len, 2, "top 2 of the stack revealed");
    assert!(!ch.optional, "the pair pick is not skippable");
    assert!(s.stack_known[0][0] && s.stack_known[0][1], "revealed positions known");
    assert!(!s.players[0].trio, "one race: no trio");
}

#[test]
fn pair_trigger_skips_empty_stack() {
    let mut s = blank();
    s.turn = 0;
    s.players[0].races[0] = 1;
    s.players[0].race_order[0] = RACE_ELVES;
    s.players[0].race_order_len = 1;
    s.stacks[0] = [NO_TOKEN; 3];
    q(&mut s, Effect::AddRace(RACE_ELVES));
    s.drain();
    assert!(s.choice.is_none(), "no pair pick from an empty stack");
}

#[test]
fn pair_trigger_fires_exactly_at_two() {
    let mut s = blank();
    s.turn = 0;
    s.players[0].races[0] = 2; // Elves already at 2: a third symbol must not re-trigger
    q(&mut s, Effect::AddRace(RACE_ELVES));
    s.drain();
    assert_eq!(s.players[0].races[0], 3);
    assert!(s.choice.is_none(), "FLAG A: no pair pick at the 3rd symbol");
    assert!(s.quiescent());
}

#[test]
fn trio_fires_once_after_pair() {
    let mut s = blank();
    s.turn = 0;
    s.players[0].races = [1, 1, 1, 0, 0, 0];
    s.players[0].race_order = [RACE_ELVES, RACE_HUMANS, RACE_DWARVES, 0, 0, 0];
    s.players[0].race_order_len = 3;
    q(&mut s, Effect::AddRace(RACE_ELVES)); // 2nd Elves symbol: pair + trio
    s.drain();
    // the pair pick resolves first
    let ch = s.choice.clone().unwrap();
    assert_eq!(ch.kind, ChoiceKind::Token);
    assert_eq!(ch.options_len, 2);
    s.apply(CHOICE_BASE).unwrap();
    // then the trio pick: top 1 of Elves, Humans, Dwarves
    let ch = s.choice.clone().unwrap();
    assert_eq!(ch.options_len, 3);
    s.apply(CHOICE_BASE).unwrap();
    assert!(s.players[0].trio);
    assert!(s.choice.is_none());
    // a later 2nd symbol of a 4th race fires a pair but never a second trio
    s.turn = 0; // the picks above handed the turn over
    s.players[0].races[3] = 1;
    s.players[0].race_order[3] = RACE_WIZARDS;
    s.players[0].race_order_len = 4;
    q(&mut s, Effect::AddRace(RACE_WIZARDS));
    s.drain();
    let ch = s.choice.as_ref().unwrap();
    assert_eq!(ch.options_len, 2, "pair pick only");
    assert_eq!(ch.options[..2], [9, 10], "Wizards stack top 2");
}

#[test]
fn trio_uses_first_support_order() {
    let mut s = blank();
    s.turn = 0;
    // support order: Dwarves, Elves, Humans — the trio reveals these tops in that order
    s.players[0].races = [1, 1, 1, 0, 0, 0];
    s.players[0].race_order = [RACE_DWARVES, RACE_ELVES, RACE_HUMANS, 0, 0, 0];
    s.players[0].race_order_len = 3;
    s.stacks[2] = [2, 0, 1]; // Dwarves top idx 2 -> token 8
    s.stacks[0] = [1, 2, 0]; // Elves top idx 1 -> token 1
    s.stacks[1] = [2, 1, 0]; // Humans top idx 2 -> token 5
    q(&mut s, Effect::AddRace(RACE_HOBBITS)); // first Hobbits symbol: trio, no pair
    s.drain();
    let ch = s.choice.as_ref().unwrap();
    assert_eq!(ch.kind, ChoiceKind::Token);
    assert_eq!(
        ch.options[..ch.options_len as usize],
        [8, 1, 5],
        "insertion order, not race-id order"
    );
}

#[test]
fn grey_havens_reveal_and_skips() {
    let mut s = blank();
    s.turn = 0;
    q(&mut s, Effect::RevealTokens);
    s.drain();
    let ch = s.choice.clone().unwrap();
    assert_eq!(ch.kind, ChoiceKind::RaceReveal);
    assert_eq!(ch.options_len, 7, "6 races + skip");
    s.apply(CHOICE_BASE).unwrap(); // reveal Elves
    let ch = s.choice.clone().unwrap();
    assert_eq!(ch.kind, ChoiceKind::Token);
    assert_eq!(ch.options_len, 2, "2 revealed tokens, no skip: keep 1 is mandatory");
    assert!(!ch.optional);
    assert!(s.stack_known[0][0] && s.stack_known[0][1]);
    pick(&mut s, 0); // take Elves-0
    assert_eq!(s.players[0].tokens[0], 0);
    assert_eq!(s.stacks[0], [1, 2, NO_TOKEN], "compacted");
    assert!(s.stack_known[0][0], "the returned token stays known");

    // the token pick is mandatory: both options are real tokens, no skip offered
    let mut s = blank();
    s.turn = 0;
    q(&mut s, Effect::RevealTokens);
    s.drain();
    s.apply(CHOICE_BASE).unwrap(); // Elves
    let ch = s.choice.as_ref().unwrap();
    assert!(!ch.options[..ch.options_len as usize].contains(&SKIP), "no skip on the mandatory keep");
    pick(&mut s, 1); // the other revealed token is equally valid
    assert_eq!(s.players[0].tokens[0], 1);
    assert_eq!(s.stacks[0], [0, 2, NO_TOKEN], "compacted");

    // skipping the race choice forfeits the whole effect
    let mut s = blank();
    s.turn = 0;
    q(&mut s, Effect::RevealTokens);
    s.drain();
    pick_skip(&mut s);
    assert!(s.choice.is_none());
    assert_eq!(s.players[0].tokens_len, 0);
    assert!(s.stack_known.iter().all(|k| !(k[0] || k[1] || k[2])));
}

// ------------------------------------------------------------------
// ring track
// ------------------------------------------------------------------

#[test]
fn ring_bonus_positions_crossed_or_landed() {
    let mut s = blank();
    s.turn = 0;
    s.players[0].ring = 2;
    q(&mut s, Effect::RingMove(1)); // lands exactly on 3
    s.drain();
    assert_eq!(s.players[0].ring, 3);
    assert_eq!(s.players[0].coins, 4, "+1 coin bonus");

    let mut s = blank();
    s.turn = 0;
    s.players[0].ring = 5;
    q(&mut s, Effect::RingMove(2)); // crosses 6 without landing
    s.drain();
    assert_eq!(s.players[0].ring, 7);
    let ch = s.choice.as_ref().unwrap();
    assert_eq!(ch.kind, ChoiceKind::Place);
    assert_eq!(ch.options_len, 8, "any of 7 regions + skip");
    assert_eq!(ch.mask, 0x7F);

    let mut s = blank();
    s.turn = 0;
    s.players[0].ring = 7;
    q(&mut s, Effect::RingMove(2)); // crosses 9: another turn
    s.drain();
    assert_eq!(s.turn, 0, "ring 9 grants an extra turn (kept through finish)");

    let mut s = blank();
    s.turn = 0;
    s.forts[0] = 1; // Sauron fortress in Mordor
    s.players[0].ring = 11;
    q(&mut s, Effect::RingMove(2)); // crosses 12: remove enemy fortress
    s.drain();
    let ch = s.choice.as_ref().unwrap();
    assert_eq!(ch.kind, ChoiceKind::RemoveFort);
    pick(&mut s, 0);
    assert_eq!(s.forts[0], NO_FORT);
}

#[test]
fn ring_win_at_fourteen() {
    let mut s = blank();
    s.turn = 0;
    s.players[0].ring = 12;
    s.forts[0] = 1; // would-be bonus at position 12 never resolves
    q(&mut s, Effect::RingMove(3));
    s.drain();
    assert_eq!(
        s.victory,
        Some(Victory { reason: WIN_RING_DESTROYED, winner: 0 })
    );
    assert_eq!(s.players[0].ring, 14);
    assert_eq!(s.queue_len, 0, "the win clears the queue before bonuses");
    assert!(s.choice.is_none());

    let mut s = blank();
    s.turn = 1;
    s.players[1].ring = 13;
    q(&mut s, Effect::RingMove(1));
    s.drain();
    assert_eq!(s.victory, Some(Victory { reason: WIN_RING_CAUGHT, winner: 1 }));
}

// ------------------------------------------------------------------
// win checks
// ------------------------------------------------------------------

#[test]
fn win_check_order() {
    // six races beats seven regions (checked first)
    let mut s = blank();
    s.turn = 0;
    s.players[0].races = [1, 1, 1, 1, 1, 1];
    for r in 0..7 {
        s.units[r][0] = 1;
    }
    s.drain();
    assert_eq!(s.victory.unwrap().reason, WIN_SIX_RACES);

    // seven regions with five races
    let mut s = blank();
    s.turn = 0;
    s.players[0].races = [1, 1, 1, 1, 1, 0];
    for r in 0..7 {
        s.units[r][0] = 1;
    }
    s.drain();
    assert_eq!(s.victory.unwrap().reason, WIN_SEVEN_REGIONS);

    // a six-race state pre-empts a queued ring move (check before pop)
    let mut s = blank();
    s.turn = 0;
    s.players[0].races = [1, 1, 1, 1, 1, 1];
    s.players[0].ring = 13;
    q(&mut s, Effect::RingMove(1));
    s.drain();
    assert_eq!(s.victory.unwrap().reason, WIN_SIX_RACES);
    assert_eq!(s.players[0].ring, 13, "the ring move never resolved");

    // without the race win, the ring wins inside its own resolution
    let mut s = blank();
    s.turn = 0;
    s.players[0].ring = 13;
    q(&mut s, Effect::RingMove(1));
    s.drain();
    assert_eq!(s.victory.unwrap().reason, WIN_RING_DESTROYED);

    // only the acting player wins: a queued opponent-favoring effect cannot hand the
    // game over (TakeEnemyCoins cannot complete the opponent's presence)
    let mut s = blank();
    s.turn = 0;
    s.players[1].races = [1, 1, 1, 1, 1, 0];
    for r in 0..7 {
        s.units[r][1] = 1;
    }
    q(&mut s, Effect::TakeEnemyCoins(1));
    s.drain();
    assert!(s.victory.is_none(), "the opponent's win conditions never fire");
}

#[test]
fn eagles_counts_toward_six_races() {
    let mut s = blank();
    s.turn = 0;
    s.players[0].races = [1, 1, 1, 1, 1, 0];
    q(&mut s, Effect::AddRace(RACE_EAGLES));
    s.drain();
    assert_eq!(s.players[0].eagles, 1);
    assert_eq!(s.victory.unwrap().reason, WIN_SIX_RACES);
}

// ------------------------------------------------------------------
// turns and chapter flow
// ------------------------------------------------------------------

#[test]
fn extra_turn_keeps_player_and_does_not_stack() {
    let mut s = blank();
    s.turn = 0;
    s.queue[0] = Effect::TakeAnotherTurn;
    s.queue[1] = Effect::TakeAnotherTurn;
    s.queue_len = 2;
    s.drain();
    assert_eq!(s.turn, 0, "the extra turn keeps the same player");
    let ch = s.choice.clone().unwrap();
    assert_eq!(ch.kind, ChoiceKind::ExtraTurn);
    assert_eq!(ch.options_len, 2, "take or decline, no skip");
    assert!(!ch.optional);
    s.apply(CHOICE_BASE).unwrap(); // take the extra turn
    assert_eq!(s.turn, 0);
    assert!(s.choice.is_none());
    offer_card(&mut s, 0, 8);
    s.apply(0).unwrap(); // one root action consumes the extra turn
    assert_eq!(s.turn, 1, "the grant does not stack: one extra action only");
}

#[test]
fn extra_turn_decline_switches_player() {
    let mut s = blank();
    s.turn = 0;
    q(&mut s, Effect::TakeAnotherTurn);
    s.drain();
    assert_eq!(s.choice.as_ref().unwrap().kind, ChoiceKind::ExtraTurn);
    s.apply(CHOICE_BASE + 1).unwrap(); // decline the extra turn
    assert_eq!(s.turn, 1, "declining hands the turn over");
    assert_eq!(s.extra, EXTRA_NONE);
    assert!(s.choice.is_none());
}

#[test]
fn extra_turn_survives_chapter_transition() {
    let mut s = blank();
    s.turn = 0;
    for slot in s.slots.iter_mut() {
        slot.taken = true;
    }
    s.slots[19].taken = false;
    s.slots[19].card = 8; // ch1-09 yellow
    s.players[0].tokens[0] = 0; // Elves-0: another turn on yellow
    s.players[0].tokens_len = 1;
    s.apply(19).unwrap();
    assert_eq!(s.chapter, 2, "the last ch1 slot was played");
    assert_eq!(s.turn, 0, "the extra turn survives the transition");
    assert!(s.slots.iter().all(|x| !x.taken));
    assert_eq!(s.discard_len, 3);
    assert!(s.discard[..3].iter().all(|d| d.seen == 0), "hidden leftovers");
    assert_eq!(s.market_len, 3);
    assert_eq!(s.landmark_stack_len, 4);
    let ch = s.choice.clone().unwrap();
    assert_eq!(ch.kind, ChoiceKind::ExtraTurn, "the decision waits until the new chapter is set up");
    s.apply(CHOICE_BASE).unwrap(); // take the extra turn after the transition
    assert_eq!(s.turn, 0, "the extra turn plays out in chapter 2");
    assert!(s.choice.is_none());
}

#[test]
fn chapter_transition_switches_turn() {
    let mut s = blank();
    s.turn = 0;
    for slot in s.slots.iter_mut() {
        slot.taken = true;
    }
    s.slots[19].taken = false;
    s.slots[19].card = 12; // ch1-13 gray
    s.apply(19).unwrap();
    assert_eq!(s.chapter, 2);
    assert_eq!(s.turn, 1, "turn passes without an extra turn");
    assert!(s.slots.iter().all(|x| !x.taken));
    assert!(s.slots.iter().all(|x| CARDS[x.card as usize].chapter == 2));
    assert_eq!(s.discard_len, 3);
    assert!(s.discard[..3].iter().all(|d| d.seen == 0));
    assert_eq!(s.market_len, 3);
    assert_eq!(s.landmark_stack_len, 4);
}

#[test]
fn chapter3_fallback_majority_and_draw() {
    let mut s = blank();
    s.chapter = 3;
    s.turn = 0;
    for slot in s.slots.iter_mut() {
        slot.taken = true;
    }
    s.slots[19].taken = false;
    s.slots[19].card = 66; // ch3-21 purple
    s.players[0].coins = 5;
    s.units[0][0] = 1;
    s.units[2][0] = 1;
    s.units[4][0] = 1;
    s.units[6][0] = 1; // Fellowship present in 4 regions
    s.players[1].coins = 2;
    s.apply(19).unwrap();
    let v = s.victory.expect("fallback");
    assert_eq!(v.reason, WIN_CH3_FALLBACK);
    assert_eq!(v.winner, 0);
    assert_eq!(s.players[1].coins, 1, "the card effects still resolved");
    assert_eq!(s.players[0].coins, 1, "4 missing skills paid");

    // an exact tie is a shared draw
    let mut s = blank();
    s.chapter = 3;
    s.turn = 0;
    for slot in s.slots.iter_mut() {
        slot.taken = true;
    }
    s.slots[19].taken = false;
    s.slots[19].card = 66;
    s.players[0].coins = 5;
    s.units[0][0] = 1;
    s.units[2][0] = 1;
    s.units[0][1] = 1;
    s.units[3][1] = 1; // 2 regions each
    s.players[1].coins = 0;
    s.apply(19).unwrap();
    // the purple card asks which enemy units to remove; skipping forfeits both
    pick_skip(&mut s);
    let v = s.victory.unwrap();
    assert_eq!(v.reason, WIN_CH3_FALLBACK);
    assert_eq!(v.winner, -1);
}

// ------------------------------------------------------------------
// economy
// ------------------------------------------------------------------

#[test]
fn discard_income_by_chapter_and_token() {
    let mut s = blank();
    s.turn = 0;
    offer_card(&mut s, 0, 8);
    s.apply(20).unwrap();
    assert_eq!(s.players[0].coins, 4, "chapter 1: +1");
    assert_eq!(s.discard[0], DiscardCard { card: 8, seen: 3 });

    let mut s = blank();
    s.chapter = 2;
    s.turn = 0;
    offer_card(&mut s, 0, 8);
    s.apply(20).unwrap();
    assert_eq!(s.players[0].coins, 5, "chapter 2: +2");

    let mut s = blank();
    s.chapter = 3;
    s.turn = 0;
    offer_card(&mut s, 0, 8);
    s.apply(20).unwrap();
    assert_eq!(s.players[0].coins, 6, "chapter 3: +3");

    // Humans-2 (token 5) doubles the income
    let mut s = blank();
    s.turn = 0;
    s.players[0].tokens[0] = 5;
    s.players[0].tokens_len = 1;
    offer_card(&mut s, 0, 8);
    s.apply(20).unwrap();
    assert_eq!(s.players[0].coins, 5, "chapter 1 x2: +2");
}

#[test]
fn coin_clamps() {
    let mut s = blank();
    s.turn = 0;
    s.players[0].coins = 26;
    s.players[1].coins = 2;
    q(&mut s, Effect::Coins(5));
    s.drain();
    assert_eq!(s.players[0].coins, 28, "map coin cap 30 (the opponent's 2 count too)");

    let mut s = blank();
    s.turn = 0;
    s.players[0].coins = 26;
    s.players[1].coins = 0;
    q(&mut s, Effect::Coins(5));
    s.drain();
    assert_eq!(s.players[0].coins, 30, "map coin cap 30");

    let mut s = blank();
    s.turn = 0;
    s.players[1].coins = 2;
    q(&mut s, Effect::TakeEnemyCoins(5));
    s.drain();
    assert_eq!(s.players[1].coins, 0, "loss clamps at 0");
}

#[test]
fn supply_clamp_at_fifteen() {
    let mut s = blank();
    s.turn = 0;
    s.units[5][0] = 13;
    q(&mut s, Effect::PlaceUnits { n: 3, split: false, mask: 0x20 });
    s.drain();
    assert_eq!(s.units[5][0], 15, "only 2 of 3 placed (supply)");

    // supply exhausted: no choice, no placement
    s.turn = 0; // finish() handed the turn over
    q(&mut s, Effect::PlaceUnits { n: 2, split: false, mask: 0x7F });
    s.drain();
    assert!(s.choice.is_none());
    let total: u16 = s.units.iter().map(|u| u[0] as u16).sum();
    assert_eq!(total, 15);
}

// ------------------------------------------------------------------
// landmarks
// ------------------------------------------------------------------

#[test]
fn landmark_fortress_lock_and_legality() {
    let mut s = blank();
    s.turn = 0;
    s.market = [3, 4, 5]; // Minas Tirith, Helm's Deep, Grey Havens
    s.market_len = 3;
    s.players[0].coins = 9;
    s.forts[2] = 1; // Sauron's fortress blocks Gondor
    let mut ls = vec![];
    s.legal_actions(&mut ls);
    assert!(!ls.contains(&40), "Minas Tirith locked by the enemy fortress");
    assert!(ls.contains(&41) && ls.contains(&42));
    let before = s;
    assert!(s.apply(40).is_err());
    assert_eq!(s, before, "the rejected take does not mutate");
    // with the fortress gone the take is legal
    s.forts[2] = NO_FORT;
    s.apply(40).unwrap();
    assert_eq!(s.forts[2], 0);
    assert_eq!(s.market_len, 2, "no refill before the chapter change");
    assert_eq!(s.market, [4, 5, 0]);
    // Minas Tirith: place 1 unit in Gondor (auto), then ring 2
    assert_eq!(s.units[2][0], 1);
    assert_eq!(s.players[0].ring, 2);
    assert_eq!(s.players[0].coins, 3, "6 missing skills paid");
}

#[test]
fn landmark_take_another_turn_trigger() {
    let mut s = blank();
    s.turn = 0;
    s.market = [2, 0, 0]; // Erebor
    s.market_len = 1;
    s.players[0].coins = 9;
    s.players[0].tokens[0] = 7; // Dwarves-1: another turn on landmark take
    s.players[0].tokens_len = 1;
    s.apply(40).unwrap();
    assert_eq!(s.turn, 0, "the trigger grants an extra turn (kept through finish)");
    assert_eq!(s.players[0].coins, 8, "paid 6 of 9, gained 5 from the tile");
}

// ------------------------------------------------------------------
// interactive effects
// ------------------------------------------------------------------

#[test]
fn discard_enemy_gray_removes_skills() {
    let mut s = blank();
    s.turn = 0;
    s.players[1].played[0] = 12; // ch1-13: Ruse 1
    s.players[1].played_len = 1;
    q(&mut s, Effect::DiscardEnemyGray);
    s.drain();
    let ch = s.choice.clone().unwrap();
    assert_eq!(ch.kind, ChoiceKind::DiscardGray);
    assert_eq!(ch.options_len, 2, "1 gray card + skip");
    s.apply(CHOICE_BASE).unwrap();
    assert_eq!(s.players[1].played_len, 0);
    assert_eq!(s.discard[0], DiscardCard { card: 12, seen: 3 });
    // the skill is gone: Sauron's price for ch1-21 goes back up
    assert_eq!(s.turn, 1);
    assert_eq!(s.price_card(20).coins, 1);
}

#[test]
fn recover_play_free_and_asymmetric_knowledge() {
    let mut s = blank();
    s.turn = 0;
    s.discard[0] = DiscardCard { card: 50, seen: 0 }; // ch3-05 hidden
    s.discard[1] = DiscardCard { card: 30, seen: 0 }; // ch2-08 hidden
    s.discard[2] = DiscardCard { card: 8, seen: 2 }; // known to Sauron only
    s.discard_len = 3;
    s.players[0].coins = 0;
    q(&mut s, Effect::RecoverPlay);
    s.drain();
    let ch = s.choice.clone().unwrap();
    assert_eq!(ch.kind, ChoiceKind::Recover);
    assert_eq!(ch.options_len, 4, "3 cards + skip");
    // the chooser learns the whole discard; Sauron's bit is kept
    assert_eq!(s.discard[0].seen, 1);
    assert_eq!(s.discard[1].seen, 1);
    assert_eq!(s.discard[2].seen, 3);
    // play ch3-05 for free (it needs Ruse 1 + Strength 3 the player does not have)
    s.apply(CHOICE_BASE).unwrap();
    assert_eq!(s.players[0].played[0], 50);
    assert_eq!(s.players[0].played_len, 1);
    assert_eq!(s.players[0].coins, 0, "free: no payment");
    assert_eq!(s.discard_len, 2);
    assert_eq!(s.players[0].ring, 2, "ch3-05 moves the ring 2");
}

#[test]
fn ents_maneuver_sequence_and_skip() {
    assert_eq!(MANEUVER_ACTIONS.len(), 3);
    let mut s = blank();
    s.turn = 0;
    s.units[0][1] = 2; // Sauron units in Mordor
    s.players[1].coins = 3;
    q(&mut s, Effect::Maneuver { left: 3 });
    s.drain();
    let ch = s.choice.clone().unwrap();
    assert_eq!(ch.kind, ChoiceKind::Maneuver);
    assert_eq!(ch.options_len, 4, "3 sub-actions + skip");
    // sub-action 0: remove an enemy unit
    s.apply(CHOICE_BASE).unwrap();
    let ch = s.choice.clone().unwrap();
    assert_eq!(ch.kind, ChoiceKind::RemoveUnit);
    assert_eq!(ch.options_len, 2, "Mordor + skip");
    s.apply(CHOICE_BASE).unwrap();
    assert_eq!(s.units[0][1], 1);
    // back to the maneuver with 2 steps left
    let ch = s.choice.clone().unwrap();
    assert_eq!(ch.kind, ChoiceKind::Maneuver);
    assert_eq!(ch.options_len, 4);
    // sub-action 1: enemy loses 1 coin
    s.apply(CHOICE_BASE + 1).unwrap();
    assert_eq!(s.players[1].coins, 2);
    let ch = s.choice.as_ref().unwrap();
    assert_eq!(ch.options_len, 4, "1 step left");
    // skipping the maneuver forfeits the remaining steps
    pick_skip(&mut s);
    assert!(s.choice.is_none());
    assert_eq!(s.queue_len, 0);
    assert_eq!(s.units[0][1], 1);
    assert_eq!(s.players[1].coins, 2);
}

#[test]
fn move_skip_forfeits_remaining_steps() {
    let mut s = blank();
    s.turn = 0;
    s.units[5][0] = 2; // Arnor
    s.units[6][0] = 1; // Lindon
    q(&mut s, Effect::MoveUnits(2));
    s.drain();
    let ch = s.choice.as_ref().unwrap();
    assert!(ch.options_len >= 5, "several moves + skip");
    pick_skip(&mut s);
    assert_eq!(s.queue_len, 0, "FLAG B: skip forfeits the remaining moves");
    assert_eq!(s.units[5][0], 2);
    assert_eq!(s.units[6][0], 1);
    assert!(s.choice.is_none());
}

#[test]
fn remove_unit_skip_forfeits_remaining() {
    let mut s = blank();
    s.turn = 0;
    s.units[0][1] = 1;
    s.units[2][1] = 1;
    q(&mut s, Effect::TakeEnemyUnits(2));
    s.drain();
    let ch = s.choice.as_ref().unwrap();
    assert_eq!(ch.options_len, 3, "two enemy regions + skip");
    pick_skip(&mut s);
    assert_eq!(s.queue_len, 0);
    assert_eq!(s.units[0][1], 1);
    assert_eq!(s.units[2][1], 1);
}

#[test]
fn split_placement_places_one_at_a_time() {
    let mut s = blank();
    s.turn = 0;
    // Wizards-1 token effect: 2 units, any region each time
    q(&mut s, Effect::PlaceUnits { n: 2, split: true, mask: 0x7F });
    s.drain();
    let ch = s.choice.as_ref().unwrap();
    assert_eq!(ch.kind, ChoiceKind::Place);
    assert_eq!(ch.options_len, 8, "7 regions + skip");
    assert_eq!(ch.n, 2);
    pick(&mut s, 0); // Mordor
    assert_eq!(s.units[0][0], 1);
    let ch = s.choice.as_ref().unwrap();
    assert_eq!(ch.n, 1, "one placement left");
    pick(&mut s, 0); // Mordor again is legal
    assert_eq!(s.units[0][0], 2);
    assert!(s.choice.is_none());
}

// ------------------------------------------------------------------
// token attributes and triggers
// ------------------------------------------------------------------

#[test]
fn red_card_attribute_modifications() {
    let mut s = blank();
    s.turn = 0;
    s.play_card(20, false); // ch1-21: red, place 1 in Gondor|Rohan
    s.drain();
    let ch = s.choice.clone().unwrap();
    assert_eq!(ch.kind, ChoiceKind::Place);
    assert_eq!(ch.options_len, 3, "Gondor, Rohan + skip");
    assert_eq!(ch.mask, 0x06);
    assert_eq!(ch.n, 1);
    s.apply(CHOICE_BASE + 1).unwrap(); // Gondor
    assert_eq!(s.units[2][0], 1);

    // Humans-1 (token 4): +1 unit on red cards
    let mut s = blank();
    s.turn = 0;
    s.players[0].tokens[0] = 4;
    s.players[0].tokens_len = 1;
    s.play_card(20, false);
    s.drain();
    let ch = s.choice.as_ref().unwrap();
    assert_eq!(ch.n, 2, "PLACE_EXTRA_UNIT_FOR_RED_CARD");
    s.apply(CHOICE_BASE).unwrap(); // Rohan
    assert_eq!(s.units[1][0], 2);

    // Elves-1 (token 1): red cards place anywhere
    let mut s = blank();
    s.turn = 0;
    s.players[0].tokens[0] = 1;
    s.players[0].tokens_len = 1;
    s.play_card(20, false);
    s.drain();
    let ch = s.choice.as_ref().unwrap();
    assert_eq!(ch.mask, 0x7F, "PLACE_ANYWHERE_FOR_RED_CARD");
    assert_eq!(ch.options_len, 8);

    // both together: n+1 and anywhere
    let mut s = blank();
    s.turn = 0;
    s.players[0].tokens[0] = 1;
    s.players[0].tokens[1] = 4;
    s.players[0].tokens_len = 2;
    s.play_card(20, false);
    s.drain();
    let ch = s.choice.as_ref().unwrap();
    assert_eq!(ch.n, 2);
    assert_eq!(ch.mask, 0x7F);

    // non-red cards are not modified: a blue ring card still just moves the ring
    let mut s = blank();
    s.turn = 0;
    s.players[0].tokens[0] = 4;
    s.players[0].tokens_len = 1;
    s.play_card(4, false); // ch1-05 blue: ring 1
    s.drain();
    assert_eq!(s.players[0].ring, 1);
    assert!(s.choice.is_none());
}

#[test]
fn token_triggers_use_pre_play_set() {
    let mut s = blank();
    s.turn = 0;
    s.players[0].races[0] = 1;
    s.players[0].race_order[0] = RACE_ELVES;
    s.players[0].race_order_len = 1;
    s.play_card(0, false); // ch1-01 green: 2nd Elves symbol fires the pair pick
    s.drain();
    assert_eq!(s.players[0].races[0], 2);
    let ch = s.choice.clone().unwrap();
    assert_eq!(ch.kind, ChoiceKind::Token);
    pick(&mut s, 0); // take Elves-0 (another turn on yellow) mid-resolution
    assert_eq!(s.players[0].tokens[0], 0);
    // the newly gained token did NOT fire on the green play that created it
    assert_eq!(s.turn, 1, "no extra turn was granted mid-play");

    // owned BEFORE a play, the same token fires
    let mut s = blank();
    s.turn = 0;
    s.players[0].tokens[0] = 0; // Elves-0
    s.players[0].tokens_len = 1;
    s.play_card(8, false); // ch1-09 yellow
    s.drain();
    assert_eq!(s.turn, 0, "the yellow trigger granted an extra turn");
    assert_eq!(s.extra, EXTRA_PENDING, "finish offers the extra-turn choice");
    assert_eq!(s.choice.as_ref().unwrap().kind, ChoiceKind::ExtraTurn);
}

#[test]
fn chaining_symbol_trigger_only_when_chained() {
    let mut s = blank();
    s.turn = 0;
    s.players[0].tokens[0] = 14; // Hobbits-2: +3 coins on chaining
    s.players[0].tokens_len = 1;
    s.players[0].played[0] = 7; // ch1-08 grants HORSE
    s.players[0].played_len = 1;
    s.play_card(28, true); // ch2-06 requires HORSE: chained
    s.drain();
    assert_eq!(s.players[0].ring, 1);
    assert_eq!(s.players[0].coins, 6, "3 + 3 from the chaining trigger");

    let mut s = blank();
    s.turn = 0;
    s.players[0].tokens[0] = 14;
    s.players[0].tokens_len = 1;
    s.play_card(28, false); // unchained
    s.drain();
    assert_eq!(s.players[0].coins, 3, "no chaining trigger without a chain");
}

#[test]
fn hobbits_blue_trigger_places_anywhere() {
    let mut s = blank();
    s.turn = 0;
    s.players[0].tokens[0] = 13; // Hobbits-1: 1 unit anywhere on blue
    s.players[0].tokens_len = 1;
    s.play_card(4, false); // ch1-05 blue
    s.drain();
    let ch = s.choice.as_ref().unwrap();
    assert_eq!(ch.kind, ChoiceKind::Place);
    assert_eq!(ch.options_len, 8);
    assert_eq!(ch.n, 1);
}

#[test]
fn wizards_and_ents_immediate_tokens() {
    // Wizards-0 (token 9): ring 2 immediate
    let mut s = blank();
    s.turn = 0;
    s.players[0].tokens[0] = 9;
    s.players[0].tokens_len = 0;
    q(&mut s, Effect::PickAlliance { races: [(RACE_WIZARDS, 1), (0, 0), (0, 0)], len: 1 });
    s.drain();
    pick(&mut s, 9);
    assert_eq!(s.players[0].ring, 2, "the immediate effect resolved");
    assert!(s.choice.is_none());

    // Ents-0 (token 15): another turn immediate
    let mut s = blank();
    s.turn = 0;
    q(&mut s, Effect::PickAlliance { races: [(RACE_ENTS, 1), (0, 0), (0, 0)], len: 1 });
    s.drain();
    pick(&mut s, 15);
    assert_eq!(s.turn, 0, "the immediate another-turn kept the turn");
}

// ------------------------------------------------------------------
// engine discipline
// ------------------------------------------------------------------

#[test]
fn root_actions_illegal_at_pending_choice() {
    let mut s = blank();
    s.turn = 0;
    s.units[5][0] = 1;
    q(&mut s, Effect::MoveUnits(1));
    s.drain();
    assert!(s.choice.is_some());
    let before = s;
    assert!(s.apply(0).is_err(), "play while a choice is pending");
    assert!(s.apply(20).is_err(), "discard while a choice is pending");
    assert!(s.apply(40).is_err(), "landmark while a choice is pending");
    assert_eq!(s, before, "illegal actions do not mutate");
    assert!(s.apply(123).is_err(), "out of range");
    assert!(s.apply(u32::MAX).is_err());
    assert_eq!(s, before);
    // only the option range is legal, ascending
    let mut ls = vec![];
    s.legal_actions(&mut ls);
    assert_eq!(ls, vec![CHOICE_BASE, CHOICE_BASE + 1, CHOICE_BASE + 2, CHOICE_BASE + 3]);
    s.apply(CHOICE_BASE).unwrap();
    assert!(s.choice.is_none());
}

#[test]
fn choice_option_out_of_range_rejected() {
    let mut s = blank();
    s.turn = 0;
    s.units[5][0] = 1;
    q(&mut s, Effect::MoveUnits(1));
    s.drain();
    let n = s.choice.as_ref().unwrap().options_len;
    let before = s;
    assert!(s.apply(CHOICE_BASE + n as u32).is_err());
    assert_eq!(s, before);
}

#[test]
fn terminal_state_has_no_actions() {
    let mut s = blank();
    s.turn = 0;
    s.players[0].races = [1, 1, 1, 1, 1, 1];
    s.drain();
    assert!(s.victory.is_some());
    let mut ls = vec![];
    s.legal_actions(&mut ls);
    assert!(ls.is_empty());
    assert!(s.apply(0).is_err());
    assert!(s.apply(CHOICE_BASE).is_err());
}

#[test]
fn setup_is_deterministic_and_shaped() {
    let a = setup(42);
    let b = setup(42);
    assert_eq!(a, b, "same seed, same state");
    assert_ne!(setup(43), setup(42), "different seeds shuffle differently");
    assert_eq!(a.chapter, 1);
    assert_eq!(a.turn, SAURON);
    assert_eq!(a.players[0].coins, 3);
    assert_eq!(a.players[1].coins, 2);
    assert_eq!(a.units[5][0], 2, "Arnor: 2 Fellowship units");
    assert_eq!(a.units[0][1], 2, "Mordor: 2 Sauron units");
    assert_eq!(a.market_len, 3);
    assert_eq!(a.landmark_stack_len, 4);
    assert!(a.slots.iter().all(|s| !s.taken));
    // 20 distinct chapter-1 cards on the display + 3 hidden leftovers
    let mut seen = [false; 69];
    for slot in &a.slots {
        assert!(!seen[slot.card as usize]);
        assert_eq!(CARDS[slot.card as usize].chapter, 1);
        seen[slot.card as usize] = true;
    }
    assert_eq!(a.discard_len, 3);
    for d in &a.discard[..3] {
        assert_eq!(d.seen, 0, "leftovers hidden from both");
        assert!(!seen[d.card as usize]);
        assert_eq!(CARDS[d.card as usize].chapter, 1);
        seen[d.card as usize] = true;
    }
    // each race stack is a permutation of {0,1,2}
    for r in 0..6 {
        for idx in 0..3 {
            assert!(a.stacks[r].contains(&(idx as u8)));
        }
    }
    // market + stack is a permutation of the 7 landmarks
    let mut all_lms: Vec<u8> = a.market[..3].to_vec();
    all_lms.extend_from_slice(&a.landmark_stack[..4]);
    all_lms.sort();
    assert_eq!(all_lms, vec![0, 1, 2, 3, 4, 5, 6]);
    // bottom row available, top rows covered
    let mut ls = vec![];
    a.legal_actions(&mut ls);
    assert!(!ls.is_empty());
    assert!(ls.windows(2).all(|w| w[0] < w[1]));
    assert!(ls.iter().any(|&x| x < 20));
    // every landmark's fortress region matches the region table
    for lm in &LANDMARKS {
        assert_eq!(lm.region, landmark_region(lm.id));
    }
}

fn landmark_region(lm: u8) -> u8 {
    match lm {
        0 => 0, // Barad-dur -> Mordor
        1 => 3, // Isengard -> Enedwaith
        2 => 4, // Erebor -> Rhovanion
        3 => 2, // Minas Tirith -> Gondor
        4 => 1, // Helm's Deep -> Rohan
        5 => 6, // Grey Havens -> Lindon
        6 => 5, // Bree -> Arnor
        _ => unreachable!(),
    }
}
