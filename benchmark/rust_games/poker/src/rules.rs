//! Heads-Up No-Limit Texas Hold'em adapter over `rs_poker` (`rs_poker::arena::GameState`
//! and `rs_poker::core::Rankable`), implementing `benchgame::Game`.
//!
//! All core poker state transitions (blinds, antes, heads-up turn order, min-raise tracking,
//! active/all-in bitsets, bet validation) and hand evaluation (50M+ hands/sec perfect-hash
//! `Rankable::rank()`) come directly from `rs_poker`.
//!
//! Configurable via `config` string (`hands=50,stack=200,sb=1,bb=2,ante=0,reset_stacks=1,max_raises=0`):
//! - Default match: 50-hand cash match, 100 BB stacks (`stack=200, sb=1, bb=2`), stacks reset
//!   each hand, alternating button, unlimited raises (`max_raises=0`).
//! - Use `hands=1` in offline RL / self-play for ultra-fast single-hand episodes.
//! - Use `reset_stacks=0` for freezeout / Sit & Go play until bust or `hands`.

use benchgame::{Game, SplitMix64, Turn};
use rs_poker::arena::game_state::{BoardVec, PlayerVec, Round, RoundData};
use rs_poker::arena::{GameState, GameStateBuilder};
use rs_poker::core::{Card, CoreRank, Hand, PlayerBitSet, Rank, Rankable, Suit, Value};
use serde::{Deserialize, Serialize};
use serde_json::json;

pub const DEFAULT_HANDS: u16 = 50;
pub const DEFAULT_STACK: u16 = 200; // 100 BB with sb=1, bb=2
pub const DEFAULT_SB: u16 = 1;
pub const DEFAULT_BB: u16 = 2;

pub const ACTION_FOLD: u32 = 0;
pub const ACTION_CHECK_CALL: u32 = 1;
// Bet / Raise-to `target` on the current street is encoded as `action = 1 + target`
// (`target` in `1..=initial_stack`, so `action` in `2..=initial_stack + 1`).

/// Card ID encoding: `id = rank * 4 + suit` where `rank` is `0..13` (`2..A`) and
/// `suit` is `0=c, 1=d, 2=h, 3=s`.
#[inline]
pub fn card_to_id(c: Card) -> u8 {
    let r = c.value as u8;
    let s = match c.suit {
        Suit::Club => 0,
        Suit::Diamond => 1,
        Suit::Heart => 2,
        Suit::Spade => 3,
    };
    r * 4 + s
}

#[inline]
pub fn id_to_card(id: u8) -> Card {
    let value = Value::from_u8(id >> 2);
    let suit = match id & 3 {
        0 => Suit::Club,
        1 => Suit::Diamond,
        2 => Suit::Heart,
        _ => Suit::Spade,
    };
    Card::new(value, suit)
}

pub fn card_id_to_string(id: u8) -> String {
    let c = id_to_card(id);
    format!("{}{}", char::from(c.value), char::from(c.suit))
}

fn rank_category_name(rank: Rank) -> &'static str {
    match rank.category() {
        CoreRank::HighCard => "High Card",
        CoreRank::OnePair => "One Pair",
        CoreRank::TwoPair => "Two Pair",
        CoreRank::ThreeOfAKind => "Three of a Kind",
        CoreRank::Straight => "Straight",
        CoreRank::Flush => "Flush",
        CoreRank::FullHouse => "Full House",
        CoreRank::FourOfAKind => "Four of a Kind",
        CoreRank::StraightFlush => "Straight Flush",
    }
}

fn round_street_index(round: Round) -> u8 {
    match round {
        Round::Starting | Round::Ante | Round::DealPreflop | Round::Preflop => 0,
        Round::DealFlop | Round::Flop => 1,
        Round::DealTurn | Round::Turn => 2,
        Round::DealRiver | Round::River | Round::Showdown | Round::Complete => 3,
    }
}

fn round_street_name(round: Round) -> &'static str {
    match round_street_index(round) {
        0 => "preflop",
        1 => "flop",
        2 => "turn",
        _ => "river",
    }
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct HandAction {
    pub street: u8,
    pub seat: u8,
    pub action: u32,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct LastHandSummary {
    pub hand_number: u16,
    pub button: u8,
    pub pot: i32,
    pub delta: [i32; 2],
    pub showdown: bool,
    pub board: Vec<u8>,
    /// Populated only when `showdown == true` (folded hands are never revealed).
    pub shown_hands: Option<[[u8; 2]; 2]>,
    pub hand_categories: Option<[String; 2]>,
}

/// Exact serializable snapshot of `Poker` (including all `rs_poker::arena::GameState` fields)
/// for `engine_state_json()` / `from_engine_state_json()` round-trips.
#[derive(Clone, Debug, Serialize, Deserialize)]
struct PokerSnapshot {
    max_hands: u16,
    initial_stack: u16,
    sb: u16,
    bb: u16,
    ante: u16,
    reset_stacks: bool,
    max_raises: Option<u8>,

    hand_number: u16,
    button: u8,
    cum_chips: [i32; 2],
    persist_stack: [u16; 2],
    terminal: bool,

    // rs_poker::arena::GameState fields
    gs_active_mask: u16,
    gs_all_in_mask: u16,
    gs_total_pot: f32,
    gs_stacks: [f32; 2],
    gs_starting_stacks: [f32; 2],
    gs_player_bet: [f32; 2],
    gs_player_winnings: [f32; 2],
    gs_dealer_idx: usize,
    gs_round: Round,
    gs_round_before: Round,
    gs_board: Vec<u8>,
    gs_bb_posted: bool,
    gs_sb_posted: bool,

    // rs_poker::arena::game_state::RoundData fields
    rd_starting_active_mask: u16,
    rd_needs_action_mask: u16,
    rd_min_raise: f32,
    rd_bet: f32,
    rd_player_bet: [f32; 2],
    rd_total_bet_count: u8,
    rd_total_raise_count: u8,
    rd_forced_bet_count: u8,
    rd_to_act_idx: usize,

    hand_history: Vec<HandAction>,
    last_hand: Option<LastHandSummary>,

    // Hidden state (redrawn by seat_view)
    hole: [[u8; 2]; 2],
    deck: Vec<u8>,
    rng_state: u64,
}

fn bitset_to_u16(bs: PlayerBitSet) -> u16 {
    let mut mask = 0u16;
    for i in bs.ones() {
        mask |= 1u16 << i;
    }
    mask
}

fn u16_to_bitset(mask: u16) -> PlayerBitSet {
    let mut bs = PlayerBitSet::default();
    for i in 0..16 {
        if (mask & (1u16 << i)) != 0 {
            bs.enable(i);
        }
    }
    bs
}

#[derive(Clone, Debug)]
pub struct Poker {
    // Match configuration
    pub max_hands: u16,
    pub initial_stack: u16,
    pub sb: u16,
    pub bb: u16,
    pub ante: u16,
    pub reset_stacks: bool,
    pub max_raises: Option<u8>,

    // Match progress (public)
    pub hand_number: u16,
    pub button: u8,
    pub cum_chips: [i32; 2],
    pub persist_stack: [u16; 2],
    pub terminal: bool,

    // Current hand engine state (rs_poker::arena::GameState)
    pub gs: GameState,
    pub hand_history: Vec<HandAction>,
    pub last_hand: Option<LastHandSummary>,

    // Hidden state (redrawn in `seat_view`)
    pub hole: [[u8; 2]; 2],
    pub deck: Vec<u8>, // undealt cards only
    pub rng_state: u64,
}

impl Poker {
    fn parse_config(config: &str) -> Result<(u16, u16, u16, u16, u16, bool, Option<u8>), String> {
        let mut hands = DEFAULT_HANDS;
        let mut stack = DEFAULT_STACK;
        let mut sb = DEFAULT_SB;
        let mut bb = DEFAULT_BB;
        let mut ante = 0u16;
        let mut reset_stacks = true;
        let mut max_raises: Option<u8> = None;

        for raw in config.split(',') {
            let item = raw.trim();
            if item.is_empty() {
                continue;
            }
            let (k, v) = item
                .split_once('=')
                .ok_or_else(|| format!("invalid poker config item {item:?}; expected key=value"))?;
            let k = k.trim();
            let v = v.trim();
            match k {
                "hands" => {
                    hands = v
                        .parse::<u16>()
                        .map_err(|_| format!("invalid hands={v:?}"))?;
                    if hands == 0 || hands > 10_000 {
                        return Err(format!("hands must be in 1..=10000, got {hands}"));
                    }
                }
                "stack" => {
                    stack = v
                        .parse::<u16>()
                        .map_err(|_| format!("invalid stack={v:?}"))?;
                    if stack < 4 || stack > 2_000 {
                        return Err(format!("stack must be in 4..=2000, got {stack}"));
                    }
                }
                "sb" => {
                    sb = v.parse::<u16>().map_err(|_| format!("invalid sb={v:?}"))?;
                    if sb == 0 {
                        return Err("sb must be >= 1".to_string());
                    }
                }
                "bb" => {
                    bb = v.parse::<u16>().map_err(|_| format!("invalid bb={v:?}"))?;
                    if bb == 0 {
                        return Err("bb must be >= 1".to_string());
                    }
                }
                "ante" => {
                    ante = v
                        .parse::<u16>()
                        .map_err(|_| format!("invalid ante={v:?}"))?;
                }
                "reset_stacks" => {
                    reset_stacks = match v {
                        "1" | "true" | "yes" => true,
                        "0" | "false" | "no" => false,
                        _ => return Err(format!("invalid reset_stacks={v:?}")),
                    };
                }
                "max_raises" => {
                    let mr = v
                        .parse::<u8>()
                        .map_err(|_| format!("invalid max_raises={v:?}"))?;
                    max_raises = if mr == 0 { None } else { Some(mr) };
                }
                other => return Err(format!("unknown poker config key {other:?}")),
            }
        }

        if bb < sb {
            return Err(format!("bb ({bb}) must be >= sb ({sb})"));
        }
        if stack < bb + ante {
            return Err(format!("stack ({stack}) must be >= bb + ante ({})", bb + ante));
        }
        Ok((hands, stack, sb, bb, ante, reset_stacks, max_raises))
    }

    fn build_empty_gs(initial_stack: u16, sb: u16, bb: u16, ante: u16, max_raises: Option<u8>) -> GameState {
        GameStateBuilder::new()
            .stacks([initial_stack as f32, initial_stack as f32])
            .blinds(bb as f32, sb as f32)
            .ante(ante as f32)
            .dealer_idx(0)
            .max_raises_per_round(max_raises)
            .build()
            .expect("valid default GameState")
    }

    /// Mirrors `HoldemSimulation::needs_action` + `run_betting_round` check:
    /// whether a player still has a legal decision on the current betting street.
    fn round_needs_decision(&self) -> bool {
        if !matches!(
            self.gs.round,
            Round::Preflop | Round::Flop | Round::Turn | Round::River
        ) {
            return false;
        }
        if self.gs.player_active.count() < 2 {
            let has_unmatched_bet = self.gs.player_active.ones().any(|idx| {
                self.gs.round_data.player_bet[idx] + 1e-4 < self.gs.round_data.bet
            });
            if !has_unmatched_bet {
                return false;
            }
        }
        !(self.gs.player_active & self.gs.round_data.needs_action).empty()
    }

    /// Maximum meaningful street bet for `seat` (capped at effective stack & `initial_stack`).
    fn effective_max_bet(&self, seat: usize) -> u16 {
        let opp = 1 - seat;
        let my_cap = (self.gs.round_data.player_bet[seat] + self.gs.stacks[seat]).round() as i32;
        let opp_cap = (self.gs.round_data.player_bet[opp] + self.gs.stacks[opp]).round() as i32;
        my_cap.min(opp_cap).clamp(0, self.initial_stack as i32) as u16
    }

    fn current_bet_u16(&self) -> u16 {
        self.gs.round_data.bet.round().max(0.0) as u16
    }

    fn min_raise_to_u16(&self) -> u16 {
        (self.gs.round_data.bet + self.gs.round_data.min_raise)
            .round()
            .max(0.0) as u16
    }

    fn raise_range(&self, seat: usize) -> Option<(u16, u16)> {
        let cur = self.current_bet_u16();
        let max_b = self.effective_max_bet(seat);
        if max_b <= cur {
            return None;
        }
        if self.gs.is_raise_capped() {
            // Mirror rs_poker: when raises are capped, only all-in is allowed as a raise.
            return Some((max_b, max_b));
        }
        let min_r = self.min_raise_to_u16();
        if min_r <= max_b {
            Some((min_r, max_b))
        } else {
            // Short all-in raise smaller than a full min-raise is legal.
            Some((max_b, max_b))
        }
    }

    fn is_action_legal(&self, action: u32) -> bool {
        if self.terminal {
            return false;
        }
        let p = self.gs.to_act_idx();
        let facing_bet = self.gs.round_data.player_bet[p] + 1e-4 < self.gs.round_data.bet;
        match action {
            ACTION_FOLD => facing_bet,
            ACTION_CHECK_CALL => true,
            a => {
                let target = a - 1;
                if target > self.initial_stack as u32 {
                    return false;
                }
                let t = target as u16;
                match self.raise_range(p) {
                    Some((lo, hi)) => t >= lo && t <= hi,
                    None => false,
                }
            }
        }
    }

    /// Deal `count` community cards from `self.deck` into `self.gs.board` and every `self.gs.hands[i]`,
    /// mirroring `HoldemSimulation::deal_comunity_cards`.
    fn deal_community_cards(&mut self, count: usize) {
        let mut dealt = Vec::with_capacity(count);
        for _ in 0..count {
            let cid = self.deck.pop().expect("deck has enough cards");
            dealt.push(id_to_card(cid));
        }
        for h in &mut self.gs.hands {
            for &c in &dealt {
                h.insert(c);
            }
        }
        for &c in &dealt {
            self.gs.board.push(c);
        }
    }

    /// Resolve showdown using `rs_poker::core::Rankable` and the exact side-pot / split-pot
    /// algorithm from `rs_poker::arena::HoldemSimulation::showdown`.
    fn resolve_showdown(&mut self) {
        let active = self.gs.player_active | self.gs.player_all_in;
        let mut bets = self.gs.player_bet.clone();

        let mut ranked_players: Vec<(Rank, usize)> = active
            .ones()
            .map(|idx| (self.gs.hands[idx].rank(), idx))
            .collect();
        ranked_players.sort_by(|a, b| {
            b.0.cmp(&a.0)
                .then_with(|| bets[a.1].partial_cmp(&bets[b.1]).unwrap())
        });

        let mut folded_pot: f32 = bets
            .iter()
            .enumerate()
            .filter(|(idx, _)| !active.get(*idx))
            .map(|(_, b)| *b)
            .sum();
        for (idx, b) in bets.iter_mut().enumerate() {
            if !active.get(idx) {
                *b = 0.0;
            }
        }

        let mut group_start = 0;
        while group_start < ranked_players.len() {
            let rank = ranked_players[group_start].0;
            let mut group_end = group_start + 1;
            while group_end < ranked_players.len() && ranked_players[group_end].0 == rank {
                group_end += 1;
            }
            let mut start_idx = group_start;
            while start_idx < group_end {
                let max_wager = bets[ranked_players[start_idx].1];
                let mut pot: f64 = f64::from(folded_pot);
                folded_pot = 0.0;
                if max_wager <= 0.0 {
                    start_idx += 1;
                    continue;
                }
                for b in bets.iter_mut() {
                    let w = (*b).min(max_wager);
                    *b -= w;
                    pot += w as f64;
                }
                let num_winners = (group_end - start_idx) as f64;
                let split = pot / num_winners;
                for &(_, idx) in &ranked_players[start_idx..group_end] {
                    self.gs.award(idx, split as f32);
                }
                start_idx += 1;
            }
            group_start = group_end;
        }

        let cats = [
            rank_category_name(self.gs.hands[0].rank()).to_string(),
            rank_category_name(self.gs.hands[1].rank()).to_string(),
        ];
        self.gs.complete();
        self.finish_hand(true, Some(self.hole), Some(cats));
    }

    fn resolve_fold_win(&mut self) {
        let left = self.gs.player_active | self.gs.player_all_in;
        if let Some(winner) = left.ones().next() {
            let total_pot = self.gs.total_pot;
            self.gs.award(winner, total_pot);
        }
        self.gs.complete();
        self.finish_hand(false, None, None);
    }

    fn finish_hand(
        &mut self,
        showdown: bool,
        shown_hands: Option<[[u8; 2]; 2]>,
        hand_categories: Option<[String; 2]>,
    ) {
        // Compute integer chip delta; in 2-player NLHE with integer chips, matched pots are even
        // so rewards are exact integers (on rare odd-ante ties, award the odd 1 chip to out-of-position).
        let mut d0 = self.gs.player_reward(0).round() as i32;
        let mut d1 = self.gs.player_reward(1).round() as i32;
        if d0 + d1 != 0 {
            // Exact chip conservation on odd-pot split (e.g. odd ante): odd chip to first left of button.
            let oop = 1 - (self.button as usize);
            let total_err = d0 + d1;
            if oop == 0 {
                d1 -= total_err;
            } else {
                d0 -= total_err;
            }
            let _ = (d0, d1);
        }
        let delta = [d0, d1];

        self.cum_chips[0] += delta[0];
        self.cum_chips[1] += delta[1];
        if !self.reset_stacks {
            self.persist_stack[0] = (self.persist_stack[0] as i32 + delta[0]).max(0) as u16;
            self.persist_stack[1] = (self.persist_stack[1] as i32 + delta[1]).max(0) as u16;
        }

        let board_ids: Vec<u8> = self.gs.board.iter().map(|&c| card_to_id(c)).collect();
        self.last_hand = Some(LastHandSummary {
            hand_number: self.hand_number,
            button: self.button,
            pot: self.gs.total_pot.round() as i32,
            delta,
            showdown,
            board: board_ids,
            shown_hands,
            hand_categories,
        });

        self.hand_number += 1;
        self.button = 1 - self.button;
        if self.hand_number >= self.max_hands
            || (!self.reset_stacks && (self.persist_stack[0] == 0 || self.persist_stack[1] == 0))
        {
            self.terminal = true;
            self.deck.clear();
        }
    }

    /// Drive `rs_poker::arena::GameState` forward through non-decision phases (Antes, Dealing,
    /// Blinds, All-in runouts, Showdown) until either a player has a decision or the match ends.
    fn advance_until_decision_or_terminal(&mut self) {
        loop {
            if self.terminal {
                return;
            }
            match self.gs.round {
                Round::Starting => {
                    self.gs.advance_round();
                }
                Round::Ante => {
                    if self.ante > 0 {
                        while self.gs.current_round_num_active_players() > 0 {
                            let idx = self.gs.to_act_idx();
                            let _ = self.gs.do_bet(self.ante as f32, true);
                            self.gs.round_data.needs_action.disable(idx);
                        }
                    }
                    self.gs.advance_round();
                }
                Round::DealPreflop => {
                    // Hole cards are dealt into `self.hole` & `self.gs.hands` at hand start.
                    self.gs.advance_round();
                }
                Round::Preflop => {
                    if !self.gs.sb_posted {
                        let sb = self.gs.small_blind;
                        let _ = self.gs.do_bet(sb, true);
                        self.gs.sb_posted = true;
                    }
                    if !self.gs.bb_posted {
                        let bb = self.gs.big_blind;
                        let _ = self.gs.do_bet(bb, true);
                        self.gs.bb_posted = true;
                    }
                    if self.round_needs_decision() {
                        return;
                    }
                    self.gs.advance_round();
                }
                Round::DealFlop => {
                    self.deal_community_cards(3);
                    self.gs.advance_round();
                }
                Round::DealTurn | Round::DealRiver => {
                    self.deal_community_cards(1);
                    self.gs.advance_round();
                }
                Round::Flop | Round::Turn | Round::River => {
                    if self.round_needs_decision() {
                        return;
                    }
                    self.gs.advance_round();
                }
                Round::Showdown => {
                    self.resolve_showdown();
                    if !self.terminal {
                        self.deal_new_hand();
                    }
                }
                Round::Complete => {
                    if !self.terminal {
                        self.deal_new_hand();
                    } else {
                        return;
                    }
                }
            }
        }
    }

    fn deal_new_hand(&mut self) {
        if self.hand_number >= self.max_hands
            || (!self.reset_stacks && (self.persist_stack[0] == 0 || self.persist_stack[1] == 0))
        {
            self.terminal = true;
            self.deck.clear();
            return;
        }

        let stacks = if self.reset_stacks {
            [self.initial_stack as f32, self.initial_stack as f32]
        } else {
            [self.persist_stack[0] as f32, self.persist_stack[1] as f32]
        };

        let mut deck: Vec<u8> = (0u8..52u8).collect();
        let mut sm = SplitMix64(self.rng_state);
        sm.shuffle(&mut deck);
        self.rng_state = sm.0;

        let mut hole0 = [deck.pop().unwrap(), deck.pop().unwrap()];
        if hole0[0] < hole0[1] {
            hole0.swap(0, 1);
        }
        let mut hole1 = [deck.pop().unwrap(), deck.pop().unwrap()];
        if hole1[0] < hole1[1] {
            hole1.swap(0, 1);
        }
        self.hole = [hole0, hole1];
        self.deck = deck;
        self.hand_history.clear();

        let mut h0 = Hand::default();
        h0.insert(id_to_card(hole0[0]));
        h0.insert(id_to_card(hole0[1]));
        let mut h1 = Hand::default();
        h1.insert(id_to_card(hole1[0]));
        h1.insert(id_to_card(hole1[1]));

        self.gs = GameStateBuilder::new()
            .stacks(stacks)
            .blinds(self.bb as f32, self.sb as f32)
            .ante(self.ante as f32)
            .dealer_idx(self.button as usize)
            .max_raises_per_round(self.max_raises)
            .hands([h0, h1])
            .build()
            .expect("valid GameState");
    }

    fn to_snapshot(&self) -> PokerSnapshot {
        let gs = &self.gs;
        let rd = &gs.round_data;
        PokerSnapshot {
            max_hands: self.max_hands,
            initial_stack: self.initial_stack,
            sb: self.sb,
            bb: self.bb,
            ante: self.ante,
            reset_stacks: self.reset_stacks,
            max_raises: self.max_raises,
            hand_number: self.hand_number,
            button: self.button,
            cum_chips: self.cum_chips,
            persist_stack: self.persist_stack,
            terminal: self.terminal,
            gs_active_mask: bitset_to_u16(gs.player_active),
            gs_all_in_mask: bitset_to_u16(gs.player_all_in),
            gs_total_pot: gs.total_pot,
            gs_stacks: [gs.stacks[0], gs.stacks[1]],
            gs_starting_stacks: [gs.starting_stacks[0], gs.starting_stacks[1]],
            gs_player_bet: [gs.player_bet[0], gs.player_bet[1]],
            gs_player_winnings: [gs.player_winnings[0], gs.player_winnings[1]],
            gs_dealer_idx: gs.dealer_idx,
            gs_round: gs.round,
            gs_round_before: gs.round_before,
            gs_board: gs.board.iter().map(|&c| card_to_id(c)).collect(),
            gs_bb_posted: gs.bb_posted,
            gs_sb_posted: gs.sb_posted,
            rd_starting_active_mask: bitset_to_u16(rd.starting_player_active),
            rd_needs_action_mask: bitset_to_u16(rd.needs_action),
            rd_min_raise: rd.min_raise,
            rd_bet: rd.bet,
            rd_player_bet: [rd.player_bet[0], rd.player_bet[1]],
            rd_total_bet_count: rd.total_bet_count,
            rd_total_raise_count: rd.total_raise_count,
            rd_forced_bet_count: rd.forced_bet_count,
            rd_to_act_idx: rd.to_act_idx,
            hand_history: self.hand_history.clone(),
            last_hand: self.last_hand.clone(),
            hole: self.hole,
            deck: self.deck.clone(),
            rng_state: self.rng_state,
        }
    }

    fn from_snapshot(s: PokerSnapshot) -> Self {
        let board_cards: BoardVec = s.gs_board.iter().map(|&id| id_to_card(id)).collect();
        let mut hands: PlayerVec<Hand> = PlayerVec::new();
        for seat in 0..2 {
            let mut h = Hand::default();
            if !s.terminal {
                h.insert(id_to_card(s.hole[seat][0]));
                h.insert(id_to_card(s.hole[seat][1]));
                for &c in &board_cards {
                    h.insert(c);
                }
            }
            hands.push(h);
        }

        let round_data = RoundData {
            starting_player_active: u16_to_bitset(s.rd_starting_active_mask),
            needs_action: u16_to_bitset(s.rd_needs_action_mask),
            min_raise: s.rd_min_raise,
            bet: s.rd_bet,
            player_bet: PlayerVec::from_slice(&s.rd_player_bet),
            total_bet_count: s.rd_total_bet_count,
            total_raise_count: s.rd_total_raise_count,
            forced_bet_count: s.rd_forced_bet_count,
            to_act_idx: s.rd_to_act_idx,
        };

        let gs = GameState {
            num_players: 2,
            player_active: u16_to_bitset(s.gs_active_mask),
            player_all_in: u16_to_bitset(s.gs_all_in_mask),
            total_pot: s.gs_total_pot,
            stacks: PlayerVec::from_slice(&s.gs_stacks),
            starting_stacks: PlayerVec::from_slice(&s.gs_starting_stacks),
            player_bet: PlayerVec::from_slice(&s.gs_player_bet),
            player_winnings: PlayerVec::from_slice(&s.gs_player_winnings),
            big_blind: s.bb as f32,
            small_blind: s.sb as f32,
            ante: s.ante as f32,
            hands,
            dealer_idx: s.gs_dealer_idx,
            round: s.gs_round,
            round_before: s.gs_round_before,
            round_data,
            board: board_cards,
            bb_posted: s.gs_bb_posted,
            sb_posted: s.gs_sb_posted,
            max_raises_per_round: s.max_raises,
        };

        Self {
            max_hands: s.max_hands,
            initial_stack: s.initial_stack,
            sb: s.sb,
            bb: s.bb,
            ante: s.ante,
            reset_stacks: s.reset_stacks,
            max_raises: s.max_raises,
            hand_number: s.hand_number,
            button: s.button,
            cum_chips: s.cum_chips,
            persist_stack: s.persist_stack,
            terminal: s.terminal,
            gs,
            hand_history: s.hand_history,
            last_hand: s.last_hand,
            hole: s.hole,
            deck: s.deck,
            rng_state: s.rng_state,
        }
    }
}

impl Game for Poker {
    const NAME: &'static str = "poker";

    fn new_game(seed: u64, config: &str) -> Result<Self, String> {
        let (max_hands, initial_stack, sb, bb, ante, reset_stacks, max_raises) =
            Self::parse_config(config)?;
        let rng_state = SplitMix64(seed ^ 0x504F_4B45_5200_0001).next_u64();
        let mut g = Self {
            max_hands,
            initial_stack,
            sb,
            bb,
            ante,
            reset_stacks,
            max_raises,
            hand_number: 0,
            button: 0,
            cum_chips: [0, 0],
            persist_stack: [initial_stack, initial_stack],
            terminal: false,
            gs: Self::build_empty_gs(initial_stack, sb, bb, ante, max_raises),
            hand_history: Vec::with_capacity(16),
            last_hand: None,
            hole: [[0, 0], [0, 0]],
            deck: Vec::with_capacity(52),
            rng_state,
        };
        g.deal_new_hand();
        g.advance_until_decision_or_terminal();
        Ok(g)
    }

    fn num_players(&self) -> usize {
        2
    }

    fn num_distinct_actions(&self) -> usize {
        self.initial_stack as usize + 2
    }

    #[inline]
    fn turn(&self) -> Turn {
        if self.terminal {
            Turn::Terminal
        } else {
            Turn::Seat(self.gs.to_act_idx())
        }
    }

    fn legal_actions(&self, out: &mut Vec<u32>) {
        if self.terminal {
            return;
        }
        let p = self.gs.to_act_idx();
        if self.gs.round_data.player_bet[p] + 1e-4 < self.gs.round_data.bet {
            out.push(ACTION_FOLD);
        }
        out.push(ACTION_CHECK_CALL);
        if let Some((lo, hi)) = self.raise_range(p) {
            for target in lo..=hi {
                out.push(target as u32 + 1);
            }
        }
    }

    fn action_name(&self, action: u32) -> String {
        if action == ACTION_FOLD {
            return "fold".to_string();
        }
        if action == ACTION_CHECK_CALL {
            if !self.terminal {
                let p = self.gs.to_act_idx();
                if self.gs.round_data.player_bet[p] + 1e-4 < self.gs.round_data.bet {
                    let to_call = (self.gs.round_data.bet - self.gs.round_data.player_bet[p])
                        .min(self.gs.stacks[p])
                        .round() as u16;
                    return format!("call {to_call}");
                }
            }
            return "check".to_string();
        }
        let target = action - 1;
        if !self.terminal {
            let p = self.gs.to_act_idx();
            let max_b = self.effective_max_bet(p) as u32;
            if target == max_b {
                return format!("all_in {target}");
            }
            if self.current_bet_u16() == 0 {
                return format!("bet {target}");
            }
            return format!("raise_to {target}");
        }
        format!("bet_to {target}")
    }

    fn apply_action(&mut self, action: u32) -> Result<(), String> {
        if !self.is_action_legal(action) {
            return Err(format!("illegal action {action}"));
        }
        let p = self.gs.to_act_idx();
        let street_idx = round_street_index(self.gs.round);
        self.hand_history.push(HandAction {
            street: street_idx,
            seat: p as u8,
            action,
        });

        match action {
            ACTION_FOLD => {
                self.gs.fold();
                let left = self.gs.player_active | self.gs.player_all_in;
                if left.count() <= 1 {
                    self.resolve_fold_win();
                    if !self.terminal {
                        self.deal_new_hand();
                    }
                }
            }
            ACTION_CHECK_CALL => {
                let call_amount = self.gs.current_round_bet();
                self.gs
                    .do_bet(call_amount, false)
                    .map_err(|e| format!("rs_poker call error: {e:?}"))?;
            }
            a => {
                let target = (a - 1) as f32;
                self.gs
                    .do_bet(target, false)
                    .map_err(|e| format!("rs_poker bet error: {e:?}"))?;
            }
        }

        self.advance_until_decision_or_terminal();
        Ok(())
    }

    fn returns(&self) -> Vec<f64> {
        if !self.terminal {
            return vec![0.0, 0.0];
        }
        if self.cum_chips[0] > self.cum_chips[1] {
            vec![1.0, -1.0]
        } else if self.cum_chips[1] > self.cum_chips[0] {
            vec![-1.0, 1.0]
        } else {
            vec![0.0, 0.0]
        }
    }

    fn scores(&self) -> Vec<f64> {
        vec![self.cum_chips[0] as f64, self.cum_chips[1] as f64]
    }

    fn score_margin(&self, seat: usize) -> f64 {
        self.cum_chips[seat] as f64
    }

    fn observation_json(&self, seat: usize) -> String {
        let board_ids: Vec<u8> = self.gs.board.iter().map(|&c| card_to_id(c)).collect();
        let board_strs: Vec<String> = board_ids.iter().map(|&id| card_id_to_string(id)).collect();
        let hole_ids = if self.terminal {
            Vec::new()
        } else {
            vec![self.hole[seat][0], self.hole[seat][1]]
        };
        let hole_strs: Vec<String> = hole_ids.iter().map(|&id| card_id_to_string(id)).collect();

        let (to_call, min_raise_to, max_bet) = if self.terminal {
            (0u16, 0u16, 0u16)
        } else {
            let p = self.gs.to_act_idx();
            let tc = (self.gs.round_data.bet - self.gs.round_data.player_bet[p])
                .max(0.0)
                .round() as u16;
            let (mr, mb) = self.raise_range(p).unwrap_or((0, 0));
            (tc, mr, mb)
        };

        let history: Vec<[u32; 3]> = self
            .hand_history
            .iter()
            .map(|h| [h.street as u32, h.seat as u32, h.action])
            .collect();

        let last_hand = self.last_hand.as_ref().map(|lh| {
            let lh_board: Vec<String> = lh.board.iter().map(|&id| card_id_to_string(id)).collect();
            let shown = lh.shown_hands.map(|sh| {
                [
                    [card_id_to_string(sh[0][0]), card_id_to_string(sh[0][1])],
                    [card_id_to_string(sh[1][0]), card_id_to_string(sh[1][1])],
                ]
            });
            json!({
                "hand_number": lh.hand_number,
                "button": lh.button,
                "pot": lh.pot,
                "delta": lh.delta,
                "showdown": lh.showdown,
                "board": lh_board,
                "board_ids": lh.board,
                "shown_hands": shown,
                "shown_hand_ids": lh.shown_hands,
                "hand_categories": lh.hand_categories,
            })
        });

        let stacks = [
            self.gs.stacks[0].round() as i32,
            self.gs.stacks[1].round() as i32,
        ];
        let street_bets = [
            self.gs.round_data.player_bet[0].round() as i32,
            self.gs.round_data.player_bet[1].round() as i32,
        ];
        let total_commits = [
            self.gs.player_bet[0].round() as i32,
            self.gs.player_bet[1].round() as i32,
        ];

        json!({
            "seat": seat,
            "current_player": if self.terminal { -4 } else { self.gs.to_act_idx() as i32 },
            "terminal": self.terminal,
            "hand_number": self.hand_number,
            "max_hands": self.max_hands,
            "hands_remaining": self.max_hands.saturating_sub(self.hand_number),
            "button": self.button,
            "sb": self.sb,
            "bb": self.bb,
            "ante": self.ante,
            "initial_stack": self.initial_stack,
            "reset_stacks": self.reset_stacks,
            "street": round_street_name(self.gs.round),
            "street_index": round_street_index(self.gs.round),
            "hole_cards": hole_strs,
            "hole_card_ids": hole_ids,
            "board": board_strs,
            "board_ids": board_ids,
            "stacks": stacks,
            "street_bets": street_bets,
            "total_commits": total_commits,
            "pot": self.gs.total_pot.round() as i32,
            "current_bet": self.current_bet_u16(),
            "to_call": to_call,
            "min_raise_to": min_raise_to,
            "max_bet": max_bet,
            "cum_chips": self.cum_chips,
            "action_history": history,
            "last_hand": last_hand,
        })
        .to_string()
    }

    fn seat_view(&self, seat: usize, seed: u64) -> Self {
        let mut copy = self.clone();
        let mut sm = SplitMix64(seed ^ 0x5EA7_504F_4B45_5201);
        if !copy.terminal {
            let mut known = [false; 52];
            known[copy.hole[seat][0] as usize] = true;
            known[copy.hole[seat][1] as usize] = true;
            for &c in &copy.gs.board {
                known[card_to_id(c) as usize] = true;
            }
            let mut pool: Vec<u8> = (0u8..52u8).filter(|&id| !known[id as usize]).collect();
            sm.shuffle(&mut pool);
            let mut opp_hole = [pool.pop().unwrap(), pool.pop().unwrap()];
            if opp_hole[0] < opp_hole[1] {
                opp_hole.swap(0, 1);
            }
            let opp = 1 - seat;
            copy.hole[opp] = opp_hole;
            let mut opp_hand = Hand::default();
            opp_hand.insert(id_to_card(opp_hole[0]));
            opp_hand.insert(id_to_card(opp_hole[1]));
            for &c in &copy.gs.board {
                opp_hand.insert(c);
            }
            copy.gs.hands[opp] = opp_hand;
            copy.deck = pool;
        }
        copy.rng_state = sm.next_u64();
        copy
    }

    fn game_info_json(&self) -> String {
        json!({
            "game": "poker",
            "engine": "rs_poker 5.1",
            "variant": "heads_up_no_limit_texas_holdem",
            "max_hands": self.max_hands,
            "initial_stack": self.initial_stack,
            "sb": self.sb,
            "bb": self.bb,
            "ante": self.ante,
            "reset_stacks": self.reset_stacks,
            "max_raises": self.max_raises,
            "card_encoding": "card = rank * 4 + suit (rank 0..12 = 2..A, suit 0..3 = c,d,h,s)",
            "actions": {
                "fold": ACTION_FOLD,
                "check_or_call": ACTION_CHECK_CALL,
                "bet_or_raise_to": "action_id = target_street_bet + 1 (for target_street_bet in 1..=initial_stack)"
            }
        })
        .to_string()
    }

    fn engine_state_json(&self) -> Option<String> {
        serde_json::to_string(&self.to_snapshot()).ok()
    }

    fn from_engine_state_json(json: &str) -> Option<Self> {
        let snap: PokerSnapshot = serde_json::from_str(json).ok()?;
        Some(Self::from_snapshot(snap))
    }
}
