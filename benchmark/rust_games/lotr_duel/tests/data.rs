//! Structural tests for the transcribed static data (chapter cards, landmarks, regions,
//! race tokens, layouts, ring bonuses, chaining graph).

use lotr_duel::data::*;
use lotr_duel::types::*;

fn count_by(pred: impl Fn(&CardDef) -> bool, chapter: u8) -> usize {
    CARDS.iter()
        .filter(|c| c.chapter == chapter && pred(c))
        .count()
}

#[test]
fn sixty_nine_cards_in_three_chapters() {
    assert_eq!(CARDS.len(), 69);
    for (i, c) in CARDS.iter().enumerate() {
        assert_eq!(c.id as usize, i, "card ids are compact and in order");
        assert_eq!(c.chapter as usize, i / 23 + 1);
        assert_eq!(card_id_str(c.id), CARD_IDS[i]);
        assert!(c.effects_len <= 4);
        assert!(c.effects_len > 0, "every card has at least one effect");
        for e in &c.effects[..c.effects_len as usize] {
            assert_ne!(*e, EffectSpec::None, "no padding inside effects_len");
        }
        assert!(c.coin_cost <= 3);
        assert!(c.skills.iter().all(|&s| s <= 3));
    }
}

#[test]
fn per_chapter_color_counts() {
    for ch in 1..=3 {
        assert_eq!(count_by(|_| true, ch), 23, "23 cards per chapter");
    }
    let expect = [
        [(COLOR_GREEN, 4usize), (COLOR_BLUE, 4), (COLOR_YELLOW, 4), (COLOR_GRAY, 8), (COLOR_RED, 3), (COLOR_PURPLE, 0)],
        [(COLOR_GREEN, 4), (COLOR_BLUE, 5), (COLOR_YELLOW, 2), (COLOR_GRAY, 7), (COLOR_RED, 5), (COLOR_PURPLE, 0)],
        [(COLOR_GREEN, 4), (COLOR_BLUE, 5), (COLOR_YELLOW, 2), (COLOR_GRAY, 0), (COLOR_RED, 6), (COLOR_PURPLE, 6)],
    ];
    for (ch, row) in expect.iter().enumerate() {
        for &(color, n) in row {
            assert_eq!(
                count_by(|c| c.color == color, ch as u8 + 1),
                n,
                "chapter {} color {}",
                ch + 1,
                COLOR_NAMES[color as usize]
            );
        }
    }
}

#[test]
fn spot_checks_from_the_data_pack() {
    // ch1-06 (id 5) costs 1 coin for 1 ring step
    let c = &CARDS[5];
    assert_eq!(card_id_str(5), "ch1-06");
    assert_eq!(c.coin_cost, 1);
    assert_eq!(c.effects[0], EffectSpec::RingMove(1));
    // ch2-17 (id 39): Ruse 1 + 1 coin, optional Knowledge-or-Leadership skill
    let c = &CARDS[39];
    assert_eq!(card_id_str(39), "ch2-17");
    assert_eq!(c.coin_cost, 1);
    assert_eq!(c.skills, [1, 0, 0, 0, 0]);
    assert_eq!(
        c.effects[0],
        EffectSpec::Skill { skills: [0, 0, 0, 1, 1], optional: true }
    );
    // ch2-18 (id 40): Knowledge 1 + Leadership 1 + 1 coin, grants one of Ruse/Strength/Courage
    let c = &CARDS[40];
    assert_eq!(card_id_str(40), "ch2-18");
    assert_eq!(c.coin_cost, 1);
    assert_eq!(c.skills, [0, 0, 0, 1, 1]);
    assert_eq!(
        c.effects[0],
        EffectSpec::Skill { skills: [1, 1, 1, 0, 0], optional: true }
    );
    // ch3-08 (id 53): 3 coins for 3 ring steps
    let c = &CARDS[53];
    assert_eq!(card_id_str(53), "ch3-08");
    assert_eq!(c.coin_cost, 3);
    assert_eq!(c.effects[0], EffectSpec::RingMove(3));
    // ch3-18 (id 63): Ruse 1, Strength 1, Courage 1, Knowledge 1 (chapter-cards.json)
    let c = &CARDS[63];
    assert_eq!(card_id_str(63), "ch3-18");
    assert_eq!(c.skills, [1, 1, 1, 1, 0]);
    assert_eq!(c.effects[0], EffectSpec::TakeEnemyCoins(1));
    assert_eq!(c.effects[1], EffectSpec::MoveUnits(2));
    // ch3-20 (id 65): take 1 enemy unit + 2 enemy coins
    let c = &CARDS[65];
    assert_eq!(card_id_str(65), "ch3-20");
    assert_eq!(c.effects[0], EffectSpec::TakeEnemyUnits(1));
    assert_eq!(c.effects[1], EffectSpec::TakeEnemyCoins(2));
    // ch3-23 (id 68): 3 movements
    let c = &CARDS[68];
    assert_eq!(card_id_str(68), "ch3-23");
    assert_eq!(c.effects[0], EffectSpec::MoveUnits(3));
    assert_eq!(c.effects_len, 1);
}

#[test]
fn landmark_costs_match_the_spec_table() {
    assert_eq!(LANDMARKS.len(), 7);
    // Barad-dur / Mordor: Courage 3, Knowledge 1, Leadership 2
    assert_eq!(LANDMARKS[0].region, 0);
    assert_eq!(LANDMARKS[0].skills, [0, 0, 3, 1, 2]);
    // Isengard / Enedwaith: Ruse 2, Courage 3, Knowledge 1
    assert_eq!(LANDMARKS[1].region, 3);
    assert_eq!(LANDMARKS[1].skills, [2, 0, 3, 1, 0]);
    // Erebor / Rhovanion: Ruse 1, Strength 2, Courage 1, Knowledge 1, Leadership 1
    assert_eq!(LANDMARKS[2].region, 4);
    assert_eq!(LANDMARKS[2].skills, [1, 2, 1, 1, 1]);
    // Minas Tirith / Gondor: Ruse 3, Strength 1, Knowledge 2
    assert_eq!(LANDMARKS[3].region, 2);
    assert_eq!(LANDMARKS[3].skills, [3, 1, 0, 2, 0]);
    // Helm's Deep / Rohan: Ruse 3, Knowledge 1, Leadership 2
    assert_eq!(LANDMARKS[4].region, 1);
    assert_eq!(LANDMARKS[4].skills, [3, 0, 0, 1, 2]);
    // Grey Havens / Lindon: Strength 3, Knowledge 1, Leadership 2
    assert_eq!(LANDMARKS[5].region, 6);
    assert_eq!(LANDMARKS[5].skills, [0, 3, 0, 1, 2]);
    // Bree / Arnor: Strength 3, Courage 2, Leadership 1
    assert_eq!(LANDMARKS[6].region, 5);
    assert_eq!(LANDMARKS[6].skills, [0, 3, 2, 0, 1]);
    for lm in &LANDMARKS {
        assert!(lm.effects_len > 0);
        assert_eq!(lm.region as usize, REGION_NAMES.iter().position(|n| *n == region_of(lm.id)).unwrap());
    }
}

/// The effects printed on the official Player Aid, as listed in RULES.md.
#[test]
fn landmark_effects_match_the_player_aid() {
    let effects = |lm: usize| -> Vec<Effect> {
        let def = &LANDMARKS[lm];
        def.effects[..def.effects_len as usize].iter().filter_map(|e| e.to_effect()).collect()
    };
    let place = |n: u8, region: u8| Effect::PlaceUnits { n, split: false, mask: 1 << region };
    assert_eq!(effects(0), [Effect::RecoverPlay]); // Barad-dur
    assert_eq!(effects(1), [Effect::DiscardEnemyGray, Effect::RingMove(1)]); // Isengard
    assert_eq!(effects(2), [Effect::MoveUnits(1), Effect::Coins(5)]); // Erebor
    assert_eq!(effects(3), [place(1, 2), Effect::RingMove(2)]); // Minas Tirith
    assert_eq!(effects(4), [place(3, 1)]); // Helm's Deep
    assert_eq!(effects(5), [Effect::RevealTokens]); // Grey Havens
    assert_eq!(effects(6), [place(2, 5), Effect::MoveUnits(2)]); // Bree
}

fn region_of(lm: u8) -> &'static str {
    match lm {
        0 => "Mordor",
        1 => "Enedwaith",
        2 => "Rhovanion",
        3 => "Gondor",
        4 => "Rohan",
        5 => "Lindon",
        6 => "Arnor",
        _ => unreachable!(),
    }
}

#[test]
fn adjacency_degrees() {
    let expect = [2usize, 4, 3, 4, 3, 3, 1];
    for (r, &deg) in expect.iter().enumerate() {
        assert_eq!(
            ADJACENCY[r].count_ones() as usize,
            deg,
            "{} degree",
            REGION_NAMES[r]
        );
    }
    // undirected
    for a in 0..7 {
        for b in 0..7 {
            assert_eq!(
                ADJACENCY[a] & (1 << b) != 0,
                ADJACENCY[b] & (1 << a) != 0,
                "{a} <-> {b}"
            );
        }
    }
    // the 10 printed edges
    let edges = [
        (0, 1),
        (0, 2),
        (1, 2),
        (1, 3),
        (1, 4),
        (2, 3),
        (3, 4),
        (3, 5),
        (4, 5),
        (5, 6),
    ];
    assert_eq!(edges.len(), 10);
    for (a, b) in edges {
        assert!(ADJACENCY[a] & (1 << b) != 0, "edge {a}-{b}");
    }
}

#[test]
fn layouts_shape_and_dependencies() {
    let row_profiles: [&[usize]; 3] = [
        &[2, 3, 4, 5, 6],
        &[6, 5, 4, 3, 2],
        &[2, 3, 4, 2, 4, 3, 2],
    ];
    let faceup_by_row: [&[bool]; 3] = [
        &[true, false, true, false, true],
        &[true, false, true, false, true],
        &[true, false, true, false, true, false, true],
    ];
    for (ci, layout) in LAYOUTS.iter().enumerate() {
        assert_eq!(layout.len(), 20);
        for slot in layout {
            for d in &slot.depends_on[..slot.depends_len as usize] {
                assert!((*d as usize) < 20, "dependency in bounds");
            }
        }
        // consecutive row groups follow the expected profile, uniform and alternating
        let mut groups: Vec<(u8, usize, bool)> = vec![];
        for slot in layout {
            match groups.last_mut() {
                Some((row, n, _)) if *row == slot.row => *n += 1,
                _ => groups.push((slot.row, 1, slot.face_up)),
            }
        }
        let sizes: Vec<usize> = groups.iter().map(|(_, n, _)| *n).collect();
        assert_eq!(sizes, row_profiles[ci], "chapter {} row profile", ci + 1);
        let faceup: Vec<bool> = groups.iter().map(|(_, _, f)| *f).collect();
        assert_eq!(faceup, faceup_by_row[ci], "chapter {} alternation", ci + 1);
        for (row, _, face) in &groups {
            assert!(
                layout.iter().filter(|s| s.row == *row).all(|s| s.face_up == *face),
                "uniform within row {row}"
            );
        }
        // chapter 1 slot 0 depends on slots 2 and 3
        assert_eq!(LAYOUTS[0][0].depends_on, [2, 3]);
        assert_eq!(LAYOUTS[0][0].depends_len, 2);
        assert!(LAYOUTS[0][0].face_up);
        // the bottom rows have no dependencies
        assert_eq!(layout[19].depends_len, 0);
    }
}

#[test]
fn ring_bonuses() {
    assert_eq!(RING_BONUS_POSITIONS, [3, 6, 9, 12]);
    assert_eq!(RING_BONUS_EFFECTS[0], Effect::Coins(1));
    assert_eq!(
        RING_BONUS_EFFECTS[1],
        Effect::PlaceUnits { n: 1, split: false, mask: 0x7F }
    );
    assert_eq!(RING_BONUS_EFFECTS[2], Effect::TakeAnotherTurn);
    assert_eq!(RING_BONUS_EFFECTS[3], Effect::RemoveEnemyFortress);
}

#[test]
fn chain_graph_every_requirement_granted_once() {
    // every requiresForFree symbol is granted by exactly one card of an earlier chapter
    for c in &CARDS {
        if let Some(req) = c.chain_requires {
            let granters: Vec<&CardDef> = CARDS
                .iter()
                .filter(|g| g.chain_grants == Some(req))
                .collect();
            assert_eq!(granters.len(), 1, "{:?} granted exactly once", CHAIN_NAMES[req as usize]);
            let g = granters[0];
            assert!(
                g.chapter < c.chapter,
                "{} chains from {} of an earlier chapter",
                card_id_str(c.id),
                card_id_str(g.id)
            );
            // all chapter-2 requirements chain from chapter 1 (the spec's ch(n-1) rule;
            // the single exception in the data is FISH: granted by ch1-06, required by ch3-06)
            if c.chapter == 2 {
                assert_eq!(g.chapter, 1);
            }
        }
    }
    // the FISH exception is transcribed as printed
    assert_eq!(CARDS[5].chain_grants, Some(CHAIN_FISH));
    assert_eq!(CARDS[51].chain_requires, Some(CHAIN_FISH));
    assert_eq!(card_id_str(51), "ch3-06");
    // grants are unique overall
    for a in &CARDS {
        if let Some(sym) = a.chain_grants {
            let same: Vec<&CardDef> = CARDS.iter().filter(|b| b.chain_grants == Some(sym)).collect();
            assert_eq!(same.len(), 1, "{:?} granted once", CHAIN_NAMES[sym as usize]);
        }
    }
}

#[test]
fn race_tokens_transcribed() {
    assert_eq!(RACE_TOKENS.len(), 18);
    for (i, t) in RACE_TOKENS.iter().enumerate() {
        assert_eq!(t.id as usize, i);
        assert_eq!(token_str(t.id as u8), format!("{}-{}", RACE_NAMES[i / 3], i % 3));
    }
    // Elves: another turn on yellow / place red anywhere / any-skill
    assert_eq!(RACE_TOKENS[0].kind, TokenKind::Event(TRIG_CARD_YELLOW));
    assert_eq!(RACE_TOKENS[0].effect, Some(Effect::TakeAnotherTurn));
    assert_eq!(RACE_TOKENS[1].kind, TokenKind::Attribute(ATTR_PLACE_ANYWHERE_RED));
    assert_eq!(RACE_TOKENS[2].kind, TokenKind::Attribute(ATTR_BENEFIT_ANY_SKILL));
    // Humans: +1 ring on yellow / +1 unit on red / double discard coins
    assert_eq!(RACE_TOKENS[3].effect, Some(Effect::RingMove(1)));
    assert_eq!(RACE_TOKENS[4].kind, TokenKind::Attribute(ATTR_PLACE_EXTRA_UNIT_RED));
    assert_eq!(RACE_TOKENS[5].kind, TokenKind::Event(TRIG_CARD_DISCARD));
    // Dwarves: ignore surcharge / another turn on landmark / 2 moves on green
    assert_eq!(RACE_TOKENS[6].kind, TokenKind::Attribute(ATTR_IGNORE_LANDMARK_COST));
    assert_eq!(RACE_TOKENS[7].effect, Some(Effect::TakeAnotherTurn));
    assert_eq!(RACE_TOKENS[8].effect, Some(Effect::MoveUnits(2)));
    // Wizards: 2 ring / place 2 freely / recover a discard card
    assert_eq!(RACE_TOKENS[9].effect, Some(Effect::RingMove(2)));
    assert_eq!(
        RACE_TOKENS[10].effect,
        Some(Effect::PlaceUnits { n: 2, split: true, mask: 0x7F })
    );
    assert_eq!(RACE_TOKENS[11].effect, Some(Effect::RecoverPlay));
    // Hobbits: Eagles / 1 unit on blue / 3 coins on chaining
    assert_eq!(RACE_TOKENS[12].effect, Some(Effect::AddRace(RACE_EAGLES)));
    assert_eq!(RACE_TOKENS[13].effect, Some(Effect::PlaceUnits { n: 1, split: false, mask: 0x7F }));
    assert_eq!(RACE_TOKENS[14].effect, Some(Effect::Coins(3)));
    // Ents: another turn / remove enemy fortress / 3x maneuver
    assert_eq!(RACE_TOKENS[15].effect, Some(Effect::TakeAnotherTurn));
    assert_eq!(RACE_TOKENS[16].effect, Some(Effect::RemoveEnemyFortress));
    assert_eq!(RACE_TOKENS[17].effect, Some(Effect::Maneuver { left: 3 }));
    assert_eq!(MANEUVER_ACTIONS.len(), 3);
}
