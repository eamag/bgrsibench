//! Rules semantics: setup, pricing, the effect queue (`drain`), root actions (play /
//! discard / landmark) and pending-choice resolution. A faithful port of the community
//! reference state machine (`scratch/game_rules/playtest_data/engine.mjs`); see the
//! crate README for the flagged decisions.
//!
//! Action id layout (ascending by construction):
//! - `0..=19`  play slot i        (quiescent && available && affordable)
//! - `20..=39` discard slot i     (quiescent && available)
//! - `40..=42` take landmark i    (quiescent && affordable && region has no fortress)
//! - `43..=122` choice option k   (choice pending && k < options_len; the skip option,
//!   when present, is the last one)

use benchgame::SplitMix64;

use crate::data::*;
use crate::state::{DiscardCard, GameState, PlayerState, Slot};
use crate::types::*;

/// Size of the action id space.
pub const ACTION_SPACE: usize = 123;
/// First choice-option action id.
pub const CHOICE_BASE: u32 = 43;

/// Extra-turn states (`GameState::extra`): none pending, the end-of-turn decision
/// pending (a "take another turn" effect was granted — officially optional and
/// non-cumulative, Repos FAQ), or the transient decision results that `finish()`
/// consumes within the same apply.
pub const EXTRA_NONE: u8 = 0;
pub const EXTRA_PENDING: u8 = 1;
pub const EXTRA_TAKEN: u8 = 2;
pub const EXTRA_DECLINED: u8 = 3;

/// A computed price. `chain` marks a play via a chaining symbol (0 coins).
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Price {
    pub coins: u8,
    pub chain: bool,
}

impl GameState {
    // ------------------------------------------------------------------
    // queries
    // ------------------------------------------------------------------

    /// The seat not acting.
    pub fn other(&self) -> u8 {
        1 - self.turn
    }

    /// Root actions are legal only here: no victory, no pending choice, queue drained.
    pub fn quiescent(&self) -> bool {
        self.victory.is_none() && self.choice.is_none() && self.queue_len == 0
    }

    /// A slot can be taken iff it is still on display and every covering slot is taken.
    pub fn slot_available(&self, i: usize) -> bool {
        if self.slots[i].taken {
            return false;
        }
        let layout = &LAYOUTS[(self.chapter - 1) as usize][i];
        (0..layout.depends_len as usize)
            .all(|d| self.slots[layout.depends_on[d] as usize].taken)
    }

    /// Revealing is derived, never stored: a card is visible when it is faceup or
    /// available.
    pub fn slot_visible(&self, i: usize) -> bool {
        if self.slots[i].taken {
            return false;
        }
        let layout = &LAYOUTS[(self.chapter - 1) as usize][i];
        layout.face_up || self.slot_available(i)
    }

    /// Tokens remaining in a race's alliance stack (positions compact from index 0).
    pub fn stack_len(&self, race: u8) -> usize {
        (0..3)
            .find(|&i| self.stacks[race as usize][i] == NO_TOKEN)
            .unwrap_or(3)
    }

    /// Regions the seat is present in (units or fortress).
    pub fn presence(&self, seat: u8) -> u8 {
        (0..7)
            .filter(|&r| self.units[r][seat as usize] > 0 || self.forts[r] == seat)
            .count() as u8
    }

    /// Distinct supported races (Eagles counts).
    pub fn race_count(&self, seat: usize) -> usize {
        let p = &self.players[seat];
        p.races.iter().filter(|&&c| c > 0).count() + usize::from(p.eagles > 0)
    }

    /// Units the acting seat may still place (supply 15 counts units on board).
    pub fn units_left(&self) -> u8 {
        let total: u16 = self
            .units
            .iter()
            .map(|u| u[self.turn as usize] as u16)
            .sum();
        (UNIT_SUPPLY as u16 - total.min(UNIT_SUPPLY as u16)) as u8
    }

    pub fn owns_attribute(&self, seat: usize, attr: u8) -> bool {
        let p = &self.players[seat];
        (0..p.tokens_len as usize).any(|i| {
            RACE_TOKENS[p.tokens[i] as usize].kind == TokenKind::Attribute(attr)
        })
    }

    /// The Humans' discard-income token (chapter coins x2 on discard).
    pub fn has_discard_trigger(&self, seat: usize) -> bool {
        let p = &self.players[seat];
        (0..p.tokens_len as usize).any(|i| {
            RACE_TOKENS[p.tokens[i] as usize].kind == TokenKind::Event(TRIG_CARD_DISCARD)
        })
    }

    fn plays_granter(&self, seat: usize, sym: u8) -> bool {
        self.players[seat]
            .played()
            .iter()
            .any(|&c| CARDS[c as usize].chain_grants == Some(sym))
    }

    // ------------------------------------------------------------------
    // pricing
    // ------------------------------------------------------------------

    /// Price of building `card` for the acting seat: chaining makes it free; otherwise
    /// missing skills (after permanent skills, flexible sets and the any-skill token)
    /// plus the printed coins.
    pub fn price_card(&self, card: u8) -> Price {
        let def = &CARDS[card as usize];
        let seat = self.turn as usize;
        if let Some(req) = def.chain_requires {
            if self.plays_granter(seat, req) {
                return Price { coins: 0, chain: true };
            }
        }
        let mut need = def.skills;
        let missing = self.missing_skills(seat, &mut need);
        Price {
            coins: missing + def.coin_cost,
            chain: false,
        }
    }

    /// Price of landmark `lm`: missing skills plus one coin per fortress the taker
    /// already owns, unless the Dwarves ignore-surcharge token is held.
    pub fn price_landmark(&self, lm: u8) -> Price {
        let def = &LANDMARKS[lm as usize];
        let seat = self.turn as usize;
        let mut need = def.skills;
        let missing = self.missing_skills(seat, &mut need);
        let surcharge = if self.owns_attribute(seat, ATTR_IGNORE_LANDMARK_COST) {
            0
        } else {
            self.forts.iter().filter(|&&f| f == self.turn).count() as u8
        };
        Price {
            coins: missing + surcharge,
            chain: false,
        }
    }

    /// Minimize missing symbols by exhaustive search over the flexible sets (the
    /// reference engine's `missing()`). Non-optional skills subtract first.
    fn missing_skills(&self, seat: usize, need: &mut [u8; 5]) -> u8 {
        let mut flex: [[bool; 5]; 8] = [[false; 5]; 8];
        let mut flex_len = 0usize;
        for &c in self.players[seat].played() {
            let def = &CARDS[c as usize];
            for e in &def.effects[..def.effects_len as usize] {
                if let EffectSpec::Skill { skills, optional } = *e {
                    if optional {
                        if flex_len < flex.len() {
                            for k in 0..5 {
                                flex[flex_len][k] = skills[k] > 0;
                            }
                            flex_len += 1;
                        }
                    } else {
                        for k in 0..5 {
                            need[k] = need[k].saturating_sub(skills[k]);
                        }
                    }
                }
            }
        }
        if self.owns_attribute(seat, ATTR_BENEFIT_ANY_SKILL) && flex_len < flex.len() {
            flex[flex_len] = [true; 5];
            flex_len += 1;
        }
        missing_rec(need, &flex[..flex_len], 0)
    }

    // ------------------------------------------------------------------
    // queue helpers
    // ------------------------------------------------------------------

    /// Insert `es` at the queue front, in order.
    fn front_slice(&mut self, es: &[Effect]) {
        let k = es.len();
        debug_assert!(self.queue_len as usize + k <= 24, "effect queue overflow");
        let n = self.queue_len as usize;
        self.queue.copy_within(0..n, k);
        for (i, e) in es.iter().enumerate() {
            self.queue[i] = *e;
        }
        self.queue_len += k as u8;
    }

    /// Insert `e` at queue position `idx`.
    fn queue_insert(&mut self, idx: usize, e: Effect) {
        debug_assert!((self.queue_len as usize) < 24, "effect queue overflow");
        let n = self.queue_len as usize;
        self.queue.copy_within(idx..n, idx + 1);
        self.queue[idx] = e;
        self.queue_len += 1;
    }

    // ------------------------------------------------------------------
    // small mutations
    // ------------------------------------------------------------------

    /// Coin income, capped so both players' coins never exceed 30 together.
    pub fn money(&mut self, n: u8) {
        let total = self.players[0].coins + self.players[1].coins;
        let gain = n.min(MAP_COIN_CAP.saturating_sub(total));
        self.players[self.turn as usize].coins += gain;
    }

    /// Place `n` units of the acting side in `region` (supply-clamped), then resolve the
    /// conflict: both sides lose `min(fp, sp)` units there.
    pub fn add_units(&mut self, region: u8, n: u8) {
        let seat = self.turn as usize;
        self.units[region as usize][seat] += n.min(self.units_left());
        let r = &mut self.units[region as usize];
        let clash = r[0].min(r[1]);
        r[0] -= clash;
        r[1] -= clash;
    }

    fn place_units_apply(&mut self, region: u8, n: u8, split: bool, mask: u8) {
        self.add_units(region, if split { 1 } else { n });
        if split && n > 1 {
            self.front_slice(&[Effect::PlaceUnits { n: n - 1, split, mask }]);
        }
    }

    /// Build `card` for the acting seat (payment already done): push it to played and
    /// queue its effects (red-card modifications applied), then the
    /// `CHAPTER_CARD_<COLOR>_USED` triggers of the tokens owned before this play and —
    /// only for a chained play — the `CHAINING_SYMBOL_USED` triggers.
    pub fn play_card(&mut self, card: u8, chained: bool) {
        let seat = self.turn as usize;
        let def = &CARDS[card as usize];
        let extra_red = self.owns_attribute(seat, ATTR_PLACE_EXTRA_UNIT_RED);
        let anywhere = self.owns_attribute(seat, ATTR_PLACE_ANYWHERE_RED);
        let mut to_front: Vec<Effect> = Vec::with_capacity(8);
        for e in &def.effects[..def.effects_len as usize] {
            if let Some(ef) = e.to_effect() {
                if def.color == COLOR_RED {
                    if let Effect::PlaceUnits { n, split, mask } = ef {
                        to_front.push(Effect::PlaceUnits {
                            n: n + u8::from(extra_red),
                            split,
                            mask: if anywhere { 0x7F } else { mask },
                        });
                        continue;
                    }
                }
                to_front.push(ef);
            }
        }
        let tokens = self.players[seat].tokens;
        let tokens_len = self.players[seat].tokens_len;
        let trig = TRIG_CARD_GREEN + def.color;
        for i in 0..tokens_len as usize {
            let t = &RACE_TOKENS[tokens[i] as usize];
            if let TokenKind::Event(tr) = t.kind {
                if tr == trig {
                    if let Some(e) = t.effect {
                        to_front.push(e);
                    }
                }
            }
        }
        if chained {
            for i in 0..tokens_len as usize {
                let t = &RACE_TOKENS[tokens[i] as usize];
                if let TokenKind::Event(TRIG_CHAINING) = t.kind {
                    if let Some(e) = t.effect {
                        to_front.push(e);
                    }
                }
            }
        }
        let p = &mut self.players[seat];
        p.played[p.played_len as usize] = card;
        p.played_len += 1;
        self.front_slice(&to_front);
    }

    // ------------------------------------------------------------------
    // drain / win / chapter flow
    // ------------------------------------------------------------------

    /// Win check for the acting seat only: 6 distinct races, then presence in all seven
    /// regions. Returns true once the game is over.
    pub fn check(&mut self) -> bool {
        if self.victory.is_some() {
            return true;
        }
        if self.race_count(self.turn as usize) >= 6 {
            self.win(WIN_SIX_RACES, self.turn as i8);
            return true;
        }
        if self.presence(self.turn) == 7 {
            self.win(WIN_SEVEN_REGIONS, self.turn as i8);
            return true;
        }
        false
    }

    fn win(&mut self, reason: u8, winner: i8) {
        self.victory = Some(Victory { reason, winner });
        self.queue_len = 0;
        self.choice = None;
    }

    /// Resolve queued effects until a choice pauses the queue or the game ends; then
    /// finish (chapter transition / turn hand-off).
    pub fn drain(&mut self) {
        loop {
            if self.choice.is_some() {
                return;
            }
            if self.check() {
                return;
            }
            if self.queue_len == 0 {
                break;
            }
            let e = self.queue[0];
            self.queue_len -= 1;
            let n = self.queue_len as usize;
            self.queue.copy_within(1..n + 1, 0);
            self.resolve(e);
        }
        if self.choice.is_none() && self.victory.is_none() {
            self.finish();
        }
    }

    /// All 20 slots taken: chapter 3 ends the game by region majority (exact tie = draw,
    /// winner -1); otherwise deal the next chapter. Then hand the turn over, unless an
    /// extra turn is pending: it is offered as a mandatory take-or-decline choice here,
    /// after any chapter transition (officially optional and non-cumulative; an extra
    /// turn earned at the end of chapter 3 is lost, the fallback win fires first).
    fn finish(&mut self) {
        if self.slots.iter().all(|s| s.taken) {
            if self.chapter == 3 {
                let a = self.presence(0);
                let b = self.presence(1);
                let winner = if a == b {
                    -1
                } else if a > b {
                    0
                } else {
                    1
                };
                self.win(WIN_CH3_FALLBACK, winner);
                return;
            }
            self.deal_chapter();
        }
        match self.extra {
            EXTRA_PENDING => {
                // "Am I obliged to apply an effect I benefit from? No." (official Repos
                // FAQ): the extra turn is decided by the player, here — option 0 takes
                // it, option 1 declines it.
                self.set_choice(ChoiceKind::ExtraTurn, 0, 0, false, 0, false, &[0, 1]);
            }
            EXTRA_TAKEN => {
                self.extra = EXTRA_NONE; // the same player takes the extra turn
            }
            _ => {
                self.extra = EXTRA_NONE;
                self.turn = self.other();
            }
        }
    }

    /// Shuffle this chapter's 23 cards (lazily, from `rng_state`), deal 20 slots, send
    /// the remaining 3 to the discard hidden from both (`seen = 0`), refill the market
    /// to 3 from the landmark stack.
    fn deal_chapter(&mut self) {
        self.chapter += 1;
        let chapter = self.chapter as usize;
        let mut deck: [u8; 23] = [0; 23];
        let mut k = 0;
        for id in 0..69 {
            if CARDS[id].chapter as usize == chapter {
                deck[k] = id as u8;
                k += 1;
            }
        }
        debug_assert_eq!(k, 23);
        let mut rng = SplitMix64(self.rng_state);
        rng.shuffle(&mut deck);
        self.rng_state = rng.0;
        for i in 0..20 {
            self.slots[i] = Slot { card: deck[i], taken: false };
        }
        for j in 20..23 {
            self.discard[self.discard_len as usize] = DiscardCard { card: deck[j], seen: 0 };
            self.discard_len += 1;
        }
        self.refill_market();
    }

    fn refill_market(&mut self) {
        while self.market_len < 3 && self.landmark_stack_len > 0 {
            let lm = self.landmark_stack[0];
            let n = self.landmark_stack_len as usize;
            self.landmark_stack.copy_within(1..n, 0);
            self.landmark_stack_len -= 1;
            self.landmark_stack[n - 1] = 0;
            self.market[self.market_len as usize] = lm;
            self.market_len += 1;
        }
    }

    // ------------------------------------------------------------------
    // effect resolution
    // ------------------------------------------------------------------

    fn set_choice(
        &mut self,
        kind: ChoiceKind,
        reveal: u8,
        n: u8,
        split: bool,
        mask: u8,
        optional: bool,
        options: &[u8],
    ) {
        if options.is_empty() {
            return;
        }
        debug_assert!(options.len() + usize::from(optional) <= 80, "choice overflow");
        let mut ch = Choice {
            kind,
            reveal,
            n,
            split,
            mask,
            optional,
            options: [0; 80],
            options_len: options.len() as u8,
        };
        ch.options[..options.len()].copy_from_slice(options);
        if optional {
            ch.options[options.len()] = SKIP;
            ch.options_len += 1;
        }
        self.choice = Some(ch);
    }

    fn resolve(&mut self, e: Effect) {
        match e {
            Effect::Coins(n) => self.money(n),
            Effect::TakeEnemyCoins(n) => {
                let opp = self.other() as usize;
                self.players[opp].coins = self.players[opp].coins.saturating_sub(n);
            }
            Effect::TakeAnotherTurn => self.extra = EXTRA_PENDING,
            Effect::RingMove(n) => {
                let seat = self.turn as usize;
                let old = self.players[seat].ring;
                let new_v = old + n;
                if new_v >= RING_GOAL {
                    self.players[seat].ring = RING_GOAL;
                    let reason = if self.turn == SAURON {
                        WIN_RING_CAUGHT
                    } else {
                        WIN_RING_DESTROYED
                    };
                    self.win(reason, self.turn as i8);
                } else {
                    self.players[seat].ring = new_v;
                    let bonuses: Vec<Effect> = RING_BONUS_POSITIONS
                        .iter()
                        .zip(RING_BONUS_EFFECTS.iter())
                        .filter(|(&pos, _)| pos > old && pos <= new_v)
                        .map(|(_, eff)| *eff)
                        .collect();
                    self.front_slice(&bonuses);
                }
            }
            Effect::AddRace(race) => {
                let seat = self.turn as usize;
                if race == RACE_EAGLES {
                    // No alliance stack: never a pair pick, never a trio color; counts
                    // as a distinct race for the six-race win.
                    self.players[seat].eagles += 1;
                    return;
                }
                let p = &mut self.players[seat];
                p.races[race as usize] += 1;
                if p.races[race as usize] == 1 {
                    p.race_order[p.race_order_len as usize] = race;
                    p.race_order_len += 1;
                }
                let count = p.races[race as usize];
                let stack_nonempty = self.stack_len(race) > 0;
                let pair = count == 2 && stack_nonempty;
                if pair {
                    self.front_slice(&[Effect::PickAlliance {
                        races: [(race, 2), (0, 0), (0, 0)],
                        len: 1,
                    }]);
                }
                let mut colors = [0u8; 6];
                let mut colors_len = 0usize;
                for i in 0..self.players[seat].race_order_len as usize {
                    let r = self.players[seat].race_order[i];
                    if self.stack_len(r) > 0 {
                        colors[colors_len] = r;
                        colors_len += 1;
                    }
                }
                if !self.players[seat].trio && colors_len >= 3 {
                    self.players[seat].trio = true;
                    let pick = Effect::PickAlliance {
                        races: [(colors[0], 1), (colors[1], 1), (colors[2], 1)],
                        len: 3,
                    };
                    // the pair pick resolves before the trio pick
                    if pair {
                        self.queue_insert(1, pick);
                    } else {
                        self.queue_insert(0, pick);
                    }
                }
            }
            Effect::PickAlliance { races, len } => {
                let mut options: Vec<u8> = Vec::with_capacity(4);
                for &(race, count) in races[..len as usize].iter() {
                    let n = (count as usize).min(self.stack_len(race));
                    for pos in 0..n {
                        self.stack_known[race as usize][pos] = true;
                        // option payload = global token id (race * 3 + idx)
                        options.push(race * 3 + self.stacks[race as usize][pos]);
                    }
                }
                // taking a revealed token is not skippable
                self.set_choice(ChoiceKind::Token, 0, 0, false, 0, false, &options);
            }
            Effect::RevealTokens => {
                let options: Vec<u8> = (0..6).filter(|&r| self.stack_len(r) > 0).collect();
                self.set_choice(ChoiceKind::RaceReveal, REVEAL_COUNT, 0, false, 0, true, &options);
            }
            Effect::PlaceUnits { n, split, mask } => {
                if self.units_left() == 0 {
                    return;
                }
                let options: Vec<u8> = (0..7).filter(|r| mask & (1 << r) != 0).collect();
                if options.is_empty() {
                    return;
                }
                if options.len() == 1 {
                    // a single printed region places without a decision
                    self.place_units_apply(options[0], n, split, mask);
                } else {
                    self.set_choice(ChoiceKind::Place, 0, n, split, mask, true, &options);
                }
            }
            Effect::MoveUnits(k) => {
                let mut options: Vec<u8> = Vec::with_capacity(16);
                for from in 0..7 {
                    if self.units[from][self.turn as usize] > 0 {
                        for to in 0..7 {
                            if ADJACENCY[from] & (1 << to) != 0 {
                                options.push((from * 8 + to) as u8);
                            }
                        }
                    }
                }
                self.set_choice(ChoiceKind::Move, 0, k, false, 0, true, &options);
            }
            Effect::TakeEnemyUnits(k) => {
                let opp = self.other() as usize;
                let options: Vec<u8> = (0..7)
                    .filter(|&r| self.units[r][opp] > 0)
                    .map(|r| r as u8)
                    .collect();
                self.set_choice(ChoiceKind::RemoveUnit, 0, k, false, 0, true, &options);
            }
            Effect::RemoveEnemyFortress => {
                let opp = self.other();
                let options: Vec<u8> = (0..7)
                    .filter(|&r| self.forts[r] == opp)
                    .map(|r| r as u8)
                    .collect();
                self.set_choice(ChoiceKind::RemoveFort, 0, 0, false, 0, true, &options);
            }
            Effect::DiscardEnemyGray => {
                let opp = self.other() as usize;
                let options: Vec<u8> = (0..self.players[opp].played_len as usize)
                    .filter(|&i| CARDS[self.players[opp].played[i] as usize].color == COLOR_GRAY)
                    .map(|i| i as u8)
                    .collect();
                self.set_choice(ChoiceKind::DiscardGray, 0, 0, false, 0, true, &options);
            }
            Effect::RecoverPlay => {
                // The chooser inspects the whole discard at this moment (asymmetric
                // knowledge); the choice itself is skippable (FLAG D).
                let bit = 1u8 << self.turn;
                for i in 0..self.discard_len as usize {
                    self.discard[i].seen |= bit;
                }
                let options: Vec<u8> = (0..self.discard_len).collect();
                self.set_choice(ChoiceKind::Recover, 0, 0, false, 0, true, &options);
            }
            Effect::Maneuver { left } => {
                self.set_choice(ChoiceKind::Maneuver, 0, left, false, 0, true, &[0, 1, 2]);
            }
        }
    }

    /// Apply the selected (non-skip) option of a pending choice.
    fn apply_choice(&mut self, ch: &Choice, v: u8) {
        match ch.kind {
            ChoiceKind::Token => {
                let race = v / 3;
                let idx = v % 3;
                let len = self.stack_len(race);
                let pos = (0..len)
                    .find(|&i| self.stacks[race as usize][i] == idx)
                    .expect("revealed token must be in its stack");
                let stack = &mut self.stacks[race as usize];
                stack.copy_within(pos + 1..len, pos);
                stack[len - 1] = NO_TOKEN;
                let known = &mut self.stack_known[race as usize];
                known.copy_within(pos + 1..len, pos);
                known[len - 1] = false;
                let seat = self.turn as usize;
                let p = &mut self.players[seat];
                p.tokens[p.tokens_len as usize] = v;
                p.tokens_len += 1;
                let t = &RACE_TOKENS[v as usize];
                if let TokenKind::OneTimeImmediate = t.kind {
                    if let Some(e) = t.effect {
                        self.front_slice(&[e]);
                    }
                }
            }
            ChoiceKind::RaceReveal => {
                let race = v;
                let n = (ch.reveal as usize).min(self.stack_len(race));
                let mut options: Vec<u8> = Vec::with_capacity(2);
                for pos in 0..n {
                    self.stack_known[race as usize][pos] = true;
                    options.push(race * 3 + self.stacks[race as usize][pos]);
                }
                // The follow-up token pick is mandatory: "Choose 1 to place in front of
                // you" (Player Aid; identical in EN/FR/DE). Declining the Grey Havens
                // effect is all-or-nothing at the race choice (official FAQ), so once a
                // race is chosen and its top 2 revealed, exactly 1 is kept.
                self.set_choice(ChoiceKind::Token, 0, 0, false, 0, false, &options);
            }
            ChoiceKind::Place => {
                self.place_units_apply(v, ch.n, ch.split, ch.mask);
            }
            ChoiceKind::Move => {
                let from = (v / 8) as usize;
                let to = v % 8;
                self.units[from][self.turn as usize] -= 1;
                self.add_units(to, 1);
                if ch.n > 1 {
                    self.front_slice(&[Effect::MoveUnits(ch.n - 1)]);
                }
            }
            ChoiceKind::RemoveUnit => {
                let opp = self.other() as usize;
                self.units[v as usize][opp] -= 1;
                if ch.n > 1 {
                    self.front_slice(&[Effect::TakeEnemyUnits(ch.n - 1)]);
                }
            }
            ChoiceKind::RemoveFort => {
                self.forts[v as usize] = NO_FORT;
            }
            ChoiceKind::DiscardGray => {
                let opp = self.other() as usize;
                let p = &mut self.players[opp];
                let idx = v as usize;
                let card = p.played[idx];
                let n = p.played_len as usize;
                p.played.copy_within(idx + 1..n, idx);
                p.played_len -= 1;
                p.played[n - 1] = 0;
                self.discard[self.discard_len as usize] = DiscardCard { card, seen: 3 };
                self.discard_len += 1;
            }
            ChoiceKind::Recover => {
                let idx = v as usize;
                let card = self.discard[idx].card;
                let n = self.discard_len as usize;
                self.discard.copy_within(idx + 1..n, idx);
                self.discard_len -= 1;
                self.discard[n - 1] = DiscardCard { card: 0, seen: 0 };
                // free play: no cost check, no chaining triggers, but color triggers
                // with the pre-play token set do fire
                self.play_card(card, false);
            }
            ChoiceKind::Maneuver => {
                let mut to_front = vec![MANEUVER_ACTIONS[v as usize]];
                if ch.n > 1 {
                    to_front.push(Effect::Maneuver { left: ch.n - 1 });
                }
                self.front_slice(&to_front);
            }
            ChoiceKind::ExtraTurn => {
                self.extra = if v == 0 { EXTRA_TAKEN } else { EXTRA_DECLINED };
            }
        }
    }

    // ------------------------------------------------------------------
    // root actions
    // ------------------------------------------------------------------

    fn apply_play_slot(&mut self, i: usize) -> Result<(), String> {
        if self.slots[i].taken {
            return Err(format!("slot {i} has already left the display"));
        }
        if !self.slot_available(i) {
            return Err(format!("slot {i} is still covered"));
        }
        let card = self.slots[i].card;
        let price = self.price_card(card);
        let seat = self.turn as usize;
        if self.players[seat].coins < price.coins {
            return Err(format!(
                "{} costs {} coins, player {} has {}",
                card_id_str(card),
                price.coins,
                seat,
                self.players[seat].coins
            ));
        }
        self.players[seat].coins -= price.coins;
        self.slots[i].taken = true;
        self.play_card(card, price.chain);
        Ok(())
    }

    fn apply_discard_slot(&mut self, i: usize) -> Result<(), String> {
        if self.slots[i].taken {
            return Err(format!("slot {i} has already left the display"));
        }
        if !self.slot_available(i) {
            return Err(format!("slot {i} is still covered"));
        }
        let card = self.slots[i].card;
        self.slots[i].taken = true;
        self.discard[self.discard_len as usize] = DiscardCard { card, seen: 3 };
        self.discard_len += 1;
        let income = self.chapter
            * if self.has_discard_trigger(self.turn as usize) {
                2
            } else {
                1
            };
        self.money(income);
        Ok(())
    }

    fn apply_take_landmark(&mut self, m: usize) -> Result<(), String> {
        if m >= self.market_len as usize {
            return Err(format!("market slot {m} is empty"));
        }
        let lm = self.market[m];
        let def = &LANDMARKS[lm as usize];
        let region = def.region as usize;
        if self.forts[region] != NO_FORT {
            return Err(format!(
                "{} already has a fortress",
                REGION_NAMES[region]
            ));
        }
        let price = self.price_landmark(lm);
        let seat = self.turn as usize;
        if self.players[seat].coins < price.coins {
            return Err(format!(
                "{} costs {} coins, player {} has {}",
                landmark_name(lm),
                price.coins,
                seat,
                self.players[seat].coins
            ));
        }
        self.players[seat].coins -= price.coins;
        // removed from the market without refilling (refill happens at chapter change)
        let n = self.market_len as usize;
        self.market.copy_within(m + 1..n, m);
        self.market_len -= 1;
        self.market[n - 1] = 0;
        self.forts[region] = self.turn;
        let mut to_front: Vec<Effect> = def.effects[..def.effects_len as usize]
            .iter()
            .filter_map(|e| e.to_effect())
            .collect();
        let tokens = self.players[seat].tokens;
        let tokens_len = self.players[seat].tokens_len;
        for i in 0..tokens_len as usize {
            let t = &RACE_TOKENS[tokens[i] as usize];
            if let TokenKind::Event(TRIG_LANDMARK) = t.kind {
                if let Some(e) = t.effect {
                    to_front.push(e);
                }
            }
        }
        self.front_slice(&to_front);
        Ok(())
    }

    // ------------------------------------------------------------------
    // engine entry points (used by the Game impl)
    // ------------------------------------------------------------------

    /// Legal action ids at this state, ascending. At a pending choice only the option
    /// range is legal; at quiescence only the root ranges; nothing at terminal.
    pub fn legal_actions(&self, out: &mut Vec<u32>) {
        if self.victory.is_some() {
            return;
        }
        if let Some(ch) = &self.choice {
            for k in 0..ch.options_len as u32 {
                out.push(CHOICE_BASE + k);
            }
            return;
        }
        if self.queue_len > 0 {
            return;
        }
        let seat = self.turn as usize;
        let coins = self.players[seat].coins;
        for i in 0..SLOT_COUNT {
            if self.slot_available(i) && coins >= self.price_card(self.slots[i].card).coins {
                out.push(i as u32);
            }
        }
        for i in 0..SLOT_COUNT {
            if self.slot_available(i) {
                out.push(20 + i as u32);
            }
        }
        for m in 0..self.market_len as usize {
            let lm = self.market[m];
            if self.forts[LANDMARKS[lm as usize].region as usize] == NO_FORT
                && coins >= self.price_landmark(lm).coins
            {
                out.push(40 + m as u32);
            }
        }
    }

    /// Apply an action id; illegal actions return Err without mutating the state.
    pub fn apply(&mut self, action: u32) -> Result<(), String> {
        if self.victory.is_some() {
            return Err("the game is over".to_string());
        }
        let a = action as usize;
        if a < CHOICE_BASE as usize {
            if !self.quiescent() {
                if self.choice.is_some() {
                    return Err(format!(
                        "action {action} is a root action but a choice is pending"
                    ));
                }
                return Err(format!(
                    "action {action} is a root action but effects are still resolving"
                ));
            }
            match a {
                0..=19 => self.apply_play_slot(a)?,
                20..=39 => self.apply_discard_slot(a - 20)?,
                _ => self.apply_take_landmark(a - 40)?,
            }
            self.drain();
            Ok(())
        } else if a < ACTION_SPACE {
            let k = a - CHOICE_BASE as usize;
            let Some(ch) = self.choice else {
                return Err(format!(
                    "action {action} is a choice option but no choice is pending"
                ));
            };
            if k >= ch.options_len as usize {
                return Err(format!(
                    "choice option {k} out of range ({} options)",
                    ch.options_len
                ));
            }
            let v = ch.options[k];
            self.choice = None;
            if v != SKIP {
                self.apply_choice(&ch, v);
            }
            self.drain();
            Ok(())
        } else {
            Err(format!("action {action} out of range (0..={})", ACTION_SPACE - 1))
        }
    }

    /// Readable, self-contained action name.
    pub fn action_name(&self, action: u32) -> String {
        let a = action as usize;
        if a < 20 {
            let i = a;
            if self.slots[i].taken || !self.slot_available(i) {
                return format!("play slot {i} (not available)");
            }
            let card = self.slots[i].card;
            let def = &CARDS[card as usize];
            let price = self.price_card(card);
            format!(
                "play {} ({}, {} coins)",
                card_id_str(card),
                COLOR_NAMES[def.color as usize],
                price.coins
            )
        } else if a < 40 {
            let i = a - 20;
            if self.slots[i].taken || !self.slot_available(i) {
                return format!("discard slot {i} (not available)");
            }
            let card = self.slots[i].card;
            let income = self.chapter
                * if self.has_discard_trigger(self.turn as usize) {
                    2
                } else {
                    1
                };
            format!("discard {} (+{income} coins)", card_id_str(card))
        } else if a < 43 {
            let m = a - 40;
            if m >= self.market_len as usize {
                return format!("take landmark {m} (not available)");
            }
            let lm = self.market[m];
            let def = &LANDMARKS[lm as usize];
            let price = self.price_landmark(lm);
            format!(
                "take {} ({}, {} coins)",
                landmark_name(lm),
                REGION_NAMES[def.region as usize],
                price.coins
            )
        } else if a < ACTION_SPACE {
            let Some(ch) = &self.choice else {
                return format!("choose option {} (no pending choice)", a - 43);
            };
            let k = a - 43;
            if k >= ch.options_len as usize {
                return format!("choose option {k} (out of range)");
            }
            let v = ch.options[k];
            if v == SKIP {
                return "skip".to_string();
            }
            match ch.kind {
                ChoiceKind::Token => format!("take {} alliance token", token_str(v)),
                ChoiceKind::RaceReveal => {
                    format!("choose: reveal {} tokens", RACE_NAMES[v as usize])
                }
                ChoiceKind::Place => {
                    let per = if ch.split { 1 } else { ch.n };
                    format!(
                        "choose: place {per} unit(s) in {}",
                        REGION_NAMES[v as usize]
                    )
                }
                ChoiceKind::Move => {
                    let from = (v / 8) as usize;
                    let to = (v % 8) as usize;
                    format!(
                        "choose: move unit {} -> {}",
                        REGION_NAMES[from], REGION_NAMES[to]
                    )
                }
                ChoiceKind::RemoveUnit => {
                    format!("choose: remove enemy unit in {}", REGION_NAMES[v as usize])
                }
                ChoiceKind::RemoveFort => format!(
                    "choose: remove enemy fortress in {}",
                    REGION_NAMES[v as usize]
                ),
                ChoiceKind::DiscardGray => {
                    let opp = self.other() as usize;
                    let card = self.players[opp].played[v as usize];
                    format!(
                        "choose: discard opponent gray card {}",
                        card_id_str(card)
                    )
                }
                ChoiceKind::Recover => {
                    let card = self.discard[v as usize].card;
                    format!("take {} from discard (free)", card_id_str(card))
                }
                ChoiceKind::Maneuver => {
                    format!("choose: maneuver {}", MANEUVER_NAMES[v as usize])
                }
                ChoiceKind::ExtraTurn => {
                    if v == 0 {
                        "take the extra turn".to_string()
                    } else {
                        "decline the extra turn".to_string()
                    }
                }
            }
        } else {
            format!("invalid action {action}")
        }
    }
}

fn missing_rec(need: &mut [u8; 5], flex: &[[bool; 5]], i: usize) -> u8 {
    if i == flex.len() {
        return need.iter().sum();
    }
    let mut best = missing_rec(need, flex, i + 1);
    for k in 0..5 {
        if flex[i][k] && need[k] > 0 {
            need[k] -= 1;
            let v = missing_rec(need, flex, i + 1);
            need[k] += 1;
            if v < best {
                best = v;
            }
        }
    }
    best
}

/// Initial deal: coins [3, 2], starting units (Arnor: 2 Fellowship, Mordor: 2 Sauron),
/// landmark stack = shuffle(7) with the top 3 in the market, each race's 3 alliance
/// tokens shuffled, chapter 1 dealt (20 slots, 3 hidden leftovers), Sauron to act.
/// `rng_state` is the SplitMix64 state after all setup shuffles; chapters 2 and 3 are
/// shuffled lazily from it.
pub fn setup(seed: u64) -> GameState {
    let mut s = GameState::blank();
    // Spread the benchmark's small integer seeds over the 64-bit state (never 0).
    let mut sm = SplitMix64(seed);
    let s0 = sm.next_u64();
    let mut rng = SplitMix64(if s0 == 0 { 0x853c_49e6_748f_ea9b } else { s0 });
    let mut lms = [0u8, 1, 2, 3, 4, 5, 6];
    rng.shuffle(&mut lms);
    s.landmark_stack = lms;
    s.landmark_stack_len = 7;
    for r in 0..6 {
        let mut t = [0u8, 1, 2];
        rng.shuffle(&mut t);
        s.stacks[r] = t;
    }
    s.stack_known = [[false; 3]; 6];
    s.rng_state = rng.0;
    s.chapter = 0;
    s.deal_chapter();
    s.turn = SAURON;
    s.players = [PlayerState::new(3), PlayerState::new(2)];
    s.units = [[0; 2]; 7];
    s.units[5][0] = 2; // Arnor: 2 Fellowship units
    s.units[0][1] = 2; // Mordor: 2 Sauron units
    s
}
