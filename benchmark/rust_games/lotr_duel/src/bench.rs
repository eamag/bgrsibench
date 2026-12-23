//! `benchgame::Game` for The Lord of the Rings: Duel for Middle-earth (2 players).
//!
//! Hidden information in the engine's `GameState`: the identities of facedown display
//! slots and of discard cards the seat has not seen (`DiscardCard::seen` bits), the
//! order of the unknown alliance-stack positions, the facedown landmark-stack order, and
//! `rng_state` (which drives the lazy chapter shuffles). Everything else — boards, coins,
//! played cards, units, fortresses, market, ring tracks, the effect queue and the
//! pending choice — is public. `seat_view` re-randomises exactly the hidden parts,
//! consistently with what the seat has seen, so observations, legal actions and scores
//! stay identical to the true state.

use benchgame::{Game, SplitMix64, Turn};
use serde_json::{json, Map, Value};

use crate::data::*;
use crate::rules::{self, ACTION_SPACE, CHOICE_BASE};
use crate::state::{GameState, PlayerState};
use crate::types::*;

/// The public game type (harmonies style: a bare state wrapper).
#[derive(Clone, Copy, Debug)]
pub struct LotrDuel {
    pub state: GameState,
}

impl LotrDuel {
    pub fn from_state(state: GameState) -> Self {
        Self { state }
    }

    fn seat_name(seat: u8) -> &'static str {
        if seat == FELLOWSHIP {
            "Fellowship"
        } else {
            "Sauron"
        }
    }

    fn skills_json(skills: &[u8; 5]) -> Value {
        let mut m = Map::new();
        for (k, &n) in skills.iter().enumerate() {
            if n > 0 {
                m.insert(SKILL_NAMES[k].to_string(), json!(n));
            }
        }
        Value::Object(m)
    }

    fn player_json(p: &PlayerState) -> Value {
        let mut races = Map::new();
        for (r, &n) in p.races.iter().enumerate() {
            if n > 0 {
                races.insert(RACE_NAMES[r].to_string(), json!(n));
            }
        }
        json!({
            "coins": p.coins,
            "played": p.played(),
            "races": races,
            "eagles": p.eagles,
            "tokens": &p.tokens[..p.tokens_len as usize],
            "trio": p.trio,
            "ring": p.ring,
        })
    }
}

impl Game for LotrDuel {
    const NAME: &'static str = "lotr_duel";

    fn new_game(seed: u64, config: &str) -> Result<Self, String> {
        if !config.trim().is_empty() {
            return Err(format!(
                "unknown config {config:?} (lotr_duel takes no options)"
            ));
        }
        Ok(Self { state: rules::setup(seed) })
    }

    fn num_players(&self) -> usize {
        2
    }

    fn num_distinct_actions(&self) -> usize {
        ACTION_SPACE
    }

    #[inline]
    fn turn(&self) -> Turn {
        match self.state.victory {
            Some(_) => Turn::Terminal,
            None => Turn::Seat(self.state.turn as usize),
        }
    }

    #[inline]
    fn legal_actions(&self, out: &mut Vec<u32>) {
        self.state.legal_actions(out);
    }

    fn action_name(&self, action: u32) -> String {
        self.state.action_name(action)
    }

    #[inline]
    fn apply_action(&mut self, action: u32) -> Result<(), String> {
        self.state.apply(action)
    }

    fn returns(&self) -> Vec<f64> {
        match self.state.victory {
            None => vec![0.0, 0.0],
            Some(v) => match v.winner {
                0 => vec![1.0, -1.0],
                1 => vec![-1.0, 1.0],
                _ => vec![0.0, 0.0], // shared draw
            },
        }
    }

    /// The game's own progress metric (no VP exist): regions the seat is present in
    /// (units > 0 or own fortress). This is also the chapter-3 fallback ranking.
    fn scores(&self) -> Vec<f64> {
        vec![
            self.state.presence(0) as f64,
            self.state.presence(1) as f64,
        ]
    }

    fn observation_json(&self, seat: usize) -> String {
        let s = &self.state;
        let players: Vec<Value> = (0..2)
            .map(|i| {
                let mut p = Self::player_json(&s.players[i]).as_object().unwrap().clone();
                p.insert("seat".into(), json!(i));
                p.insert("side".into(), json!(Self::seat_name(i as u8)));
                Value::Object(p)
            })
            .collect();
        let bit = 1u8 << seat;
        let discard: Vec<Value> = s.discard[..s.discard_len as usize]
            .iter()
            .map(|d| {
                if d.seen & bit != 0 {
                    json!(d.card)
                } else {
                    Value::Null
                }
            })
            .collect();
        let slots: Vec<Value> = (0..SLOT_COUNT)
            .map(|i| {
                let visible = s.slot_visible(i);
                json!({
                    "id": i,
                    "taken": s.slots[i].taken,
                    "visible": visible,
                    "card": if visible { json!(s.slots[i].card) } else { Value::Null },
                })
            })
            .collect();
        let stacks: Vec<Value> = (0..6)
            .map(|r| {
                let len = s.stack_len(r as u8);
                let tokens: Vec<Value> = (0..len)
                    .map(|pos| {
                        if s.stack_known[r][pos] {
                            json!(s.stacks[r][pos])
                        } else {
                            Value::Null
                        }
                    })
                    .collect();
                json!({
                    "race": RACE_NAMES[r],
                    "remaining": len,
                    "tokens": tokens,
                })
            })
            .collect();
        let choice = match &s.choice {
            None => Value::Null,
            Some(ch) => {
                let mut obj = Map::new();
                obj.insert("kind".into(), json!(ch.kind.name()));
                obj.insert("optional".into(), json!(ch.optional));
                obj.insert("options_len".into(), json!(ch.options_len));
                if s.turn as usize == seat {
                    let names: Vec<Value> = (0..ch.options_len)
                        .map(|k| json!(s.action_name(CHOICE_BASE + k as u32)))
                        .collect();
                    obj.insert("options".into(), Value::Array(names));
                }
                Value::Object(obj)
            }
        };
        json!({
            "seat": seat,
            "chapter": s.chapter,
            "turn": s.turn,
            "victory": match s.victory {
                None => Value::Null,
                Some(v) => json!({"reason": reason_str(v.reason), "winner": v.winner}),
            },
            "players": players,
            "units": s.units,
            "forts": s.forts,
            "market": &s.market[..s.market_len as usize],
            "landmark_stack_len": s.landmark_stack_len,
            "discard_len": s.discard_len,
            "discard": discard,
            "slots": slots,
            "stacks": stacks,
            "choice": choice,
            "extra_pending": s.extra == rules::EXTRA_PENDING,
        })
        .to_string()
    }

    fn seat_view(&self, seat: usize, seed: u64) -> Self {
        // Work on a copy; reads below touch only fields this function never mutates.
        let mut st = self.state;
        let mut rng = SplitMix64(seed ^ 0x6A09_E667_F3BC_C909);
        let bit = 1u8 << seat;

        // Publicly accounted cards: played cards (both seats), discard cards this seat
        // has seen, and current-chapter slot cards that are taken or visible.
        let mut excluded = [false; CARD_COUNT];
        for p in 0..2 {
            for &c in st.players[p].played() {
                excluded[c as usize] = true;
            }
        }
        for d in &st.discard[..st.discard_len as usize] {
            if d.seen & bit != 0 {
                excluded[d.card as usize] = true;
            }
        }
        for i in 0..SLOT_COUNT {
            if st.slots[i].taken || st.slot_visible(i) {
                excluded[st.slots[i].card as usize] = true;
            }
        }

        // Hidden positions: facedown (not taken, not visible) slots — always cards of
        // the current chapter — and unseen discard entries (chapter leftovers). Chapter
        // membership is public static data, so the resample is chapter-aware: the hidden
        // positions of chapter C are dealt from the not-accounted cards of chapter C
        // (in real states that multiset is exactly what the seat can deduce; future,
        // not-yet-dealt chapters never leak into the sample). The spec's "all 69 minus
        // accounted" pool overcounts in chapters 1-2 because those decks are still
        // undealt — see the README.
        let current = st.chapter;
        // (chapter, is_discard, index) of every hidden position, in dealing order.
        let mut positions: [(u8, bool, u16); SLOT_COUNT + CARD_COUNT] = [(0, false, 0); 89];
        let mut pos_len = 0usize;
        for i in 0..SLOT_COUNT {
            if !st.slots[i].taken && !st.slot_visible(i) {
                positions[pos_len] = (current, false, i as u16);
                pos_len += 1;
            }
        }
        for d in 0..st.discard_len as usize {
            if st.discard[d].seen & bit == 0 {
                let ch = CARDS[st.discard[d].card as usize].chapter;
                positions[pos_len] = (ch, true, d as u16);
                pos_len += 1;
            }
        }
        // Candidates per chapter: not-accounted cards of that chapter, shuffled; hidden
        // positions are dealt per chapter group (facedown slots first, then discard).
        // A shuffled all-candidates list pads groups that run short (only possible in
        // hand-built test states).
        let mut any = [0u8; CARD_COUNT];
        let mut any_len = 0usize;
        for id in 0..CARD_COUNT {
            if !excluded[id] {
                any[any_len] = id as u8;
                any_len += 1;
            }
        }
        rng.shuffle(&mut any[..any_len]);
        let mut any_k = 0usize;
        // The chapters actually present among the hidden positions (real states: a
        // subset of 1..=current; hand-built test states may reach further).
        let mut chapters = [0u8; 4];
        let mut nch = 0usize;
        for pi in 0..pos_len {
            let ch = positions[pi].0;
            if !chapters[..nch].contains(&ch) {
                chapters[nch] = ch;
                nch += 1;
            }
        }
        chapters[..nch].sort_unstable();
        for &ch in &chapters[..nch] {
            let mut cand = [0u8; CARD_COUNT];
            let mut cand_len = 0usize;
            for id in 0..CARD_COUNT {
                if CARDS[id].chapter == ch && !excluded[id] {
                    cand[cand_len] = id as u8;
                    cand_len += 1;
                }
            }
            rng.shuffle(&mut cand[..cand_len]);
            let mut k = 0usize;
            for pi in 0..pos_len {
                if positions[pi].0 != ch {
                    continue;
                }
                let (_, is_discard, idx) = positions[pi];
                let card = if k < cand_len {
                    let c = cand[k];
                    k += 1;
                    c
                } else {
                    let mut picked = None;
                    while any_k < any_len {
                        let c = any[any_k];
                        any_k += 1;
                        if !excluded[c as usize] {
                            picked = Some(c);
                            break;
                        }
                    }
                    match picked {
                        Some(c) => c,
                        None => continue, // utterly degenerate state: leave as-is
                    }
                };
                excluded[card as usize] = true; // never deal the same card twice
                if is_discard {
                    st.discard[idx as usize].card = card;
                } else {
                    st.slots[idx as usize].card = card;
                }
            }
        }

        // Alliance stacks: permute the unknown tokens within each race.
        for r in 0..6 {
            let len = st.stack_len(r as u8);
            let mut unknown = [0u8; 3];
            let mut n = 0usize;
            for pos in 0..len {
                if !st.stack_known[r][pos] {
                    unknown[n] = st.stacks[r][pos];
                    n += 1;
                }
            }
            rng.shuffle(&mut unknown[..n]);
            let mut j = 0usize;
            for pos in 0..len {
                if !st.stack_known[r][pos] {
                    st.stacks[r][pos] = unknown[j];
                    j += 1;
                }
            }
        }

        // Landmark stack: the set is deducible, the order is not.
        rng.shuffle(&mut st.landmark_stack[..st.landmark_stack_len as usize]);

        // Reseed so future chapter shuffles are a fresh sample.
        let mut r = rng.next_u64();
        while r == 0 {
            r = rng.next_u64();
        }
        st.rng_state = r;
        Self { state: st }
    }

    fn game_info_json(&self) -> String {
        let regions: Vec<Value> = REGION_NAMES
            .iter()
            .enumerate()
            .map(|(i, name)| {
                let neighbors: Vec<usize> =
                    (0..7).filter(|&j| ADJACENCY[i] & (1 << j) != 0).collect();
                json!({
                    "id": i, "name": name, "fortress": FORTRESS_NAMES[i],
                    "neighbors": neighbors,
                })
            })
            .collect();
        let landmarks: Vec<Value> = LANDMARKS
            .iter()
            .map(|lm| {
                let effects: Vec<String> = lm.effects[..lm.effects_len as usize]
                    .iter()
                    .map(|e| e.describe())
                    .collect();
                json!({
                    "id": lm.id, "name": LANDMARK_NAMES[lm.id as usize],
                    "region": lm.region, "region_name": REGION_NAMES[lm.region as usize],
                    "skills": Self::skills_json(&lm.skills),
                    "effects": effects,
                    "surcharge": "+1 coin per fortress the taker already owns",
                })
            })
            .collect();
        let cards: Vec<Value> = CARDS
            .iter()
            .map(|c| {
                let effects: Vec<String> = c.effects[..c.effects_len as usize]
                    .iter()
                    .map(|e| e.describe())
                    .collect();
                json!({
                    "num": c.id, "id": card_id_str(c.id), "chapter": c.chapter,
                    "color": COLOR_NAMES[c.color as usize], "coin_cost": c.coin_cost,
                    "skills": Self::skills_json(&c.skills),
                    "chain_grants": c.chain_grants.map(|g| CHAIN_NAMES[g as usize]),
                    "chain_requires_for_free": c.chain_requires.map(|g| CHAIN_NAMES[g as usize]),
                    "effects": effects,
                })
            })
            .collect();
        let races: Vec<Value> = (0..6u8)
            .map(|r| {
                let tokens: Vec<Value> = (0..3u8)
                    .map(|idx| {
                        let t = &RACE_TOKENS[(r * 3 + idx) as usize];
                        let (kind, trigger, attr, effect) = match t.kind {
                            TokenKind::Attribute(a) => (
                                "attribute",
                                Value::Null,
                                json!(match a {
                                    ATTR_PLACE_ANYWHERE_RED => "PLACE_ANYWHERE_FOR_RED_CARD",
                                    ATTR_BENEFIT_ANY_SKILL => "BENEFIT_FROM_ANY_SKILL",
                                    ATTR_PLACE_EXTRA_UNIT_RED => "PLACE_EXTRA_UNIT_FOR_RED_CARD",
                                    ATTR_IGNORE_LANDMARK_COST => "IGNORE_LANDMARK_TILE_COST",
                                    _ => "?",
                                }),
                                Value::Null,
                            ),
                            TokenKind::Event(tr) => (
                                "event",
                                json!(TRIG_NAMES[tr as usize]),
                                Value::Null,
                                t.effect.map(|e| json!(e.describe())).unwrap_or(Value::Null),
                            ),
                            TokenKind::OneTimeImmediate => (
                                "immediate",
                                Value::Null,
                                Value::Null,
                                t.effect.map(|e| json!(e.describe())).unwrap_or(Value::Null),
                            ),
                        };
                        json!({
                            "id": r * 3 + idx, "token": token_str(r * 3 + idx),
                            "kind": kind, "trigger": trigger, "attribute": attr,
                            "effect": effect,
                        })
                    })
                    .collect();
                json!({"id": r, "name": RACE_NAMES[r as usize], "tokens": tokens})
            })
            .collect();
        let bonuses: Vec<Value> = RING_BONUS_POSITIONS
            .iter()
            .zip(RING_BONUS_EFFECTS.iter())
            .map(|(&pos, e)| json!({"position": pos, "effect": e.describe()}))
            .collect();
        json!({
            "name": Self::NAME,
            "players": 2,
            "seats": ["Fellowship", "Sauron"],
            "first_player": 1,
            "skills": SKILL_NAMES,
            "regions": regions,
            "landmarks": landmarks,
            "cards": cards,
            "races": races,
            "ring": {"goal": RING_GOAL, "bonuses": bonuses},
            "rules": {
                "unit_supply": UNIT_SUPPLY,
                "map_coin_cap": MAP_COIN_CAP,
                "discard_income": "coins equal to the chapter number (x2 with the Humans discard token)",
                "scores": "per seat: regions with presence (units > 0 or own fortress); the chapter-3 fallback ranks by this",
            },
            "actions": {
                "play_slot": "0..=19 (slot index)",
                "discard_slot": "20..=39 (slot index)",
                "take_landmark": "40..=42 (market index)",
                "choice_option": "43..=122 (k-th option of the pending choice; the skip option is last when the choice is optional)",
            },
        })
        .to_string()
    }

    fn engine_state_json(&self) -> Option<String> {
        serde_json::to_string(&self.state).ok()
    }

    fn from_engine_state_json(json: &str) -> Option<Self> {
        serde_json::from_str::<GameState>(json).ok().map(Self::from_state)
    }
}
