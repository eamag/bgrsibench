//! A fixed-length vector of rules-derived statistics (no weights): see [`feature_names`] / [`feature_docs`].
//!
//! Layout: global block, the player's own block (`me_*`), the same block for the next seat (`opp_*`), one block
//! per hand slot of the player (`me_hand{0..3}_*`), one block per market slot (`market{0..4}_*`).
//! "Missing" counts use 13 for "no card / no possible placement" (a real placement never misses more than 12).

use std::sync::OnceLock;

use harmonies::cards::get_card;
use harmonies::state::{GameState, EMPTY_CARD_SLOT};
use harmonies::types::TokenColor;

use crate::cards::{hand_scan, market_scan};
use crate::eval::board_eval;
use crate::tables::{MissTable, Scan};

/// Value of a "missing tokens" feature when there is no card or no possible placement.
pub const NO_PLACEMENT: f32 = 13.0;

macro_rules! block {
    ($m:ident { $($name:ident : $doc:literal),* $(,)? }) => {
        #[allow(non_upper_case_globals, dead_code)]
        pub mod $m {
            #[allow(non_camel_case_types, clippy::upper_case_acronyms)]
            #[repr(usize)]
            enum I { $($name),*, __N }
            $(pub const $name: usize = I::$name as usize;)*
            pub const N: usize = I::__N as usize;
            pub const NAMES: [&str; N] = [$(stringify!($name)),*];
            pub const DOCS: [&str; N] = [$($doc),*];
        }
    };
}

block!(g {
    round: "round number (1-based)",
    me_to_move: "1 if the player is the one to move",
    me_starting_player: "1 if the player started the game (the other seat plays last in every round)",
    tokens_taken_this_turn: "1 if the mover has taken a depot this turn",
    pending_tokens: "tokens the mover has taken but not placed",
    card_taken_this_turn: "1 if the mover has taken an animal card this turn",
    end_game_triggered: "1 once the end is triggered (the round is then finished)",
    pouch_total: "tokens left in the pouch",
    pouch_blue: "blue tokens in the pouch (public)",
    pouch_grey: "grey tokens in the pouch",
    pouch_brown: "brown tokens in the pouch",
    pouch_green: "green tokens in the pouch",
    pouch_yellow: "yellow tokens in the pouch",
    pouch_red: "red tokens in the pouch",
    depot_blue: "blue tokens in the central depots",
    depot_grey: "grey tokens in the central depots",
    depot_brown: "brown tokens in the central depots",
    depot_green: "green tokens in the central depots",
    depot_yellow: "yellow tokens in the central depots",
    depot_red: "red tokens in the central depots",
    depots_available: "depots holding tokens",
    pending_blue: "blue tokens taken but not placed",
    pending_grey: "grey tokens taken but not placed",
    pending_brown: "brown tokens taken but not placed",
    pending_green: "green tokens taken but not placed",
    pending_yellow: "yellow tokens taken but not placed",
    pending_red: "red tokens taken but not placed",
    deck_remaining: "animal cards left in the deck",
    market_cards: "face-up animal cards",
});

block!(p {
    score_trees: "tree points (green on 0/1/2 brown: 1/3/7)",
    score_mountains: "mountain points (grey next to grey: 1/3/7 by height)",
    score_fields: "field points (5 per yellow group of 2+)",
    score_buildings: "building points (5 per height-2 red with 3+ colours around)",
    score_water: "water points (side A: longest river 0,2,5,8,11,15,+4 each)",
    score_cards: "animal-card points (reached numbers, completed cards included)",
    score_total: "total score (equals the engine's)",
    empty_spaces: "empty spaces (2 or fewer at the end of a turn triggers the end)",
    tokens_on_board: "tokens on the board (sum of stack heights)",
    cubes_placed: "animal cubes placed (the tie-break)",
    stacks_blue1: "blue stacks",
    stacks_grey1: "grey stacks of height 1",
    stacks_grey2: "grey stacks of height 2",
    stacks_grey3: "grey stacks of height 3",
    stacks_brown1: "bare trunks of height 1 (one brown)",
    stacks_brown2: "bare trunks of height 2 (two brown)",
    stacks_green1: "trees of height 1",
    stacks_green2: "trees of height 2",
    stacks_green3: "trees of height 3",
    stacks_yellow1: "yellow stacks",
    stacks_red1: "single red tokens (not a building yet)",
    stacks_red2: "height-2 buildings",
    tree_finish_points: "points if every bare trunk got its green (3 per 1-brown, 7 per 2-brown)",
    grey_isolated: "grey stacks with no grey neighbour (score 0 now)",
    grey_isolated_points: "points those isolated grey stacks would score once linked",
    grey_stackable: "grey stacks of height 1-2 without a cube",
    fields_scoring: "yellow groups of 2+ (each scores 5)",
    lone_yellows: "yellow tokens with no yellow neighbour",
    lone_yellows_extendable: "lone yellow tokens with an empty neighbour",
    yellow_frontier: "empty spaces next to a yellow token",
    longest_river: "tokens in the longest river (shortest path between its two ends)",
    blue_groups: "connected groups of blue",
    river_frontier: "empty spaces next to a blue token",
    buildings_scoring: "height-2 buildings with 3+ colours around",
    buildings_unscored: "height-2 buildings with fewer than 3 colours around",
    building_bases_ready: "height-1 brown/grey/red without cube and with 3+ colours around (one red scores 5)",
    building_empty_ready: "empty spaces with 3+ colours around",
    hand_cards: "unfinished animal cards in hand",
    completed_cards: "completed animal cards",
    hand_cubes_left: "cubes still on the cards in hand",
    hand_points: "points the cards in hand score now",
    cube_actions_now: "cube placements legal now (card x cube space)",
    cards_ready: "cards in hand that can take a cube now",
    cube_points_now: "sum over those cards of the points their next cube adds",
    cards_one_away: "cards in hand whose closest incomplete habitat misses exactly 1 token",
    cards_two_away: "cards in hand whose closest incomplete habitat misses exactly 2 tokens",
    hand_next_missing_min: "fewest tokens missing over the incomplete habitats of all cards in hand (13 = none)",
});

block!(s {
    present: "1 if this hand slot holds a card",
    cubes_left: "cubes still on the card",
    next_cube_points: "points its next cube adds",
    min_missing: "fewest tokens missing for a habitat (0 = cube possible now; 13 = no card/impossible)",
    placements_at_min: "placements (cube space x rotation) at that minimum",
    ready_hexes: "cube spaces available now",
    next_missing: "fewest tokens missing over the incomplete habitats (13 = none)",
    placements_at_next: "placements at that number",
});

block!(m {
    present: "1 if this market slot holds a card",
    cubes: "cubes the card has",
    first_points: "points of its first cube",
    full_points: "points when complete",
    me_min_missing: "fewest tokens missing on the player's board (0 = a cube could go now; 13 = no card/impossible)",
    me_placements_at_min: "placements at that minimum on the player's board",
    opp_min_missing: "the same number on the opponent's board",
});

pub const OFF_G: usize = 0;
pub const OFF_ME: usize = OFF_G + g::N;
pub const OFF_OPP: usize = OFF_ME + p::N;
pub const OFF_SLOTS: usize = OFF_OPP + p::N;
pub const OFF_MARKET: usize = OFF_SLOTS + 4 * s::N;
pub const N_FEATURES: usize = OFF_MARKET + 5 * m::N;

fn names_and_docs() -> &'static (Vec<&'static str>, Vec<&'static str>) {
    static T: OnceLock<(Vec<&'static str>, Vec<&'static str>)> = OnceLock::new();
    T.get_or_init(|| {
        let mut names: Vec<String> = Vec::with_capacity(N_FEATURES);
        let mut docs: Vec<String> = Vec::with_capacity(N_FEATURES);
        for i in 0..g::N {
            names.push(g::NAMES[i].to_string());
            docs.push(g::DOCS[i].to_string());
        }
        for (pre, who) in [("me", "player"), ("opp", "opponent")] {
            for i in 0..p::N {
                names.push(format!("{pre}_{}", p::NAMES[i]));
                docs.push(format!("{who}: {}", p::DOCS[i]));
            }
        }
        for slot in 0..4 {
            for i in 0..s::N {
                names.push(format!("me_hand{slot}_{}", s::NAMES[i]));
                docs.push(format!("player's hand slot {slot}: {}", s::DOCS[i]));
            }
        }
        for slot in 0..5 {
            for i in 0..m::N {
                names.push(format!("market{slot}_{}", m::NAMES[i]));
                docs.push(format!("market slot {slot}: {}", m::DOCS[i]));
            }
        }
        assert_eq!(names.len(), N_FEATURES);
        let leak = |v: Vec<String>| v.into_iter().map(|s| &*Box::leak(s.into_boxed_str())).collect::<Vec<&'static str>>();
        (leak(names), leak(docs))
    })
}

/// Names of the features, in vector order.
pub fn feature_names() -> &'static [&'static str] {
    &names_and_docs().0
}

/// One-line meaning of each feature, in vector order.
pub fn feature_docs() -> &'static [&'static str] {
    &names_and_docs().1
}

#[inline(always)]
fn color_slot(c: TokenColor) -> Option<usize> {
    match c {
        TokenColor::None => None,
        c => Some(c as usize - 1),
    }
}

#[inline(always)]
fn miss_f(x: Option<u16>) -> f32 {
    match x {
        Some(v) => v as f32,
        None => NO_PLACEMENT,
    }
}

fn fill_global(st: &GameState, player: usize, o: &mut [f32]) {
    let o = &mut o[OFF_G..OFF_G + g::N];
    o[g::round] = st.round_number as f32;
    o[g::me_to_move] = (st.current_player as usize == player) as u8 as f32;
    o[g::me_starting_player] = (st.starting_player as usize == player) as u8 as f32;
    o[g::tokens_taken_this_turn] = st.tokens_drafted as u8 as f32;
    o[g::pending_tokens] = st.drafted_mask.count_ones() as f32;
    o[g::card_taken_this_turn] = st.has_drafted_card_this_turn as u8 as f32;
    o[g::end_game_triggered] = st.end_game_triggered as u8 as f32;
    o[g::pouch_total] = st.pouch_total as f32;
    for c in 0..6 {
        o[g::pouch_blue + c] = st.pouch_counts[c + 1] as f32;
    }
    let mut depot = [0u32; 6];
    let mut available = 0;
    for d in &st.central_tokens {
        let mut any = false;
        for &t in d {
            if let Some(i) = color_slot(t) {
                depot[i] += 1;
                any = true;
            }
        }
        available += any as u32;
    }
    let mut pending = [0u32; 6];
    for k in 0..3 {
        if st.drafted_mask & (1 << k) != 0 {
            if let Some(i) = color_slot(st.drafted_tokens[k]) {
                pending[i] += 1;
            }
        }
    }
    for c in 0..6 {
        o[g::depot_blue + c] = depot[c] as f32;
        o[g::pending_blue + c] = pending[c] as f32;
    }
    o[g::depots_available] = available as f32;
    o[g::deck_remaining] = st.deck_len.saturating_sub(st.deck_head) as f32;
    o[g::market_cards] = st.market_cards.iter().filter(|&&c| c != EMPTY_CARD_SLOT).count() as f32;
}

/// The player block plus, for the player themself, the per-slot block. Returns the miss table for reuse.
fn fill_player(st: &GameState, who: usize, off: usize, slots: bool, o: &mut [f32]) -> MissTable {
    let pl = &st.players[who];
    let e = board_eval(pl);
    let t = MissTable::new(&pl.board);
    let h = hand_scan(pl, &t);
    {
        let o = &mut o[off..off + p::N];
        let s = &e.score;
        o[p::score_trees] = s.trees as f32;
        o[p::score_mountains] = s.mountains as f32;
        o[p::score_fields] = s.fields as f32;
        o[p::score_buildings] = s.buildings as f32;
        o[p::score_water] = s.water as f32;
        o[p::score_cards] = s.cards as f32;
        o[p::score_total] = s.total as f32;
        o[p::empty_spaces] = e.empty as f32;
        o[p::tokens_on_board] = e.tokens as f32;
        o[p::cubes_placed] = pl.total_cubes_placed as f32;
        for k in 0..12 {
            o[p::stacks_blue1 + k] = e.kind_counts[k] as f32;
        }
        o[p::tree_finish_points] = e.tree_finish_points as f32;
        o[p::grey_isolated] = e.grey_isolated as f32;
        o[p::grey_isolated_points] = e.grey_isolated_points as f32;
        o[p::grey_stackable] = e.grey_stackable as f32;
        o[p::fields_scoring] = e.fields_scoring as f32;
        o[p::lone_yellows] = e.lone_yellows as f32;
        o[p::lone_yellows_extendable] = e.lone_yellows_extendable as f32;
        o[p::yellow_frontier] = e.yellow_frontier as f32;
        o[p::longest_river] = e.longest_river as f32;
        o[p::blue_groups] = e.blue_groups as f32;
        o[p::river_frontier] = e.river_frontier as f32;
        o[p::buildings_scoring] = e.buildings_scoring as f32;
        o[p::buildings_unscored] = e.buildings_unscored as f32;
        o[p::building_bases_ready] = e.building_bases_ready as f32;
        o[p::building_empty_ready] = e.building_empty_ready as f32;

        let (mut cards, mut cubes_left, mut hand_points) = (0u32, 0u32, 0u32);
        let (mut actions, mut ready, mut ready_points, mut one, mut two) = (0u32, 0u32, 0u32, 0u32, 0u32);
        let mut next_min: Option<u16> = None;
        for slot in 0..4 {
            if !h.present[slot] {
                continue;
            }
            cards += 1;
            cubes_left += h.cubes_left[slot] as u32;
            hand_points += pl.cards[slot].current_score() as u32;
            let sc = &h.scans[slot];
            let r = sc.ready.count_ones();
            actions += r;
            if r > 0 {
                ready += 1;
                ready_points += h.next_points[slot] as u32;
            }
            if let Some(n) = sc.next_missing() {
                one += (n == 1) as u32;
                two += (n == 2) as u32;
                next_min = Some(next_min.map_or(n, |x| x.min(n)));
            }
        }
        o[p::hand_cards] = cards as f32;
        o[p::completed_cards] = pl.completed_cards_mask.count_ones() as f32;
        o[p::hand_cubes_left] = cubes_left as f32;
        o[p::hand_points] = hand_points as f32;
        o[p::cube_actions_now] = actions as f32;
        o[p::cards_ready] = ready as f32;
        o[p::cube_points_now] = ready_points as f32;
        o[p::cards_one_away] = one as f32;
        o[p::cards_two_away] = two as f32;
        o[p::hand_next_missing_min] = miss_f(next_min);
    }
    if slots {
        for slot in 0..4 {
            let base = OFF_SLOTS + slot * s::N;
            let o = &mut o[base..base + s::N];
            let sc: &Scan = &h.scans[slot];
            let live = h.present[slot] && h.cubes_left[slot] > 0;
            o[s::present] = h.present[slot] as u8 as f32;
            o[s::cubes_left] = h.cubes_left[slot] as f32;
            o[s::next_cube_points] = h.next_points[slot] as f32;
            o[s::min_missing] = if live { miss_f(sc.min_missing()) } else { NO_PLACEMENT };
            o[s::placements_at_min] = if live { sc.at_min() as f32 } else { 0.0 };
            o[s::ready_hexes] = sc.ready.count_ones() as f32;
            o[s::next_missing] = if live { miss_f(sc.next_missing()) } else { NO_PLACEMENT };
            o[s::placements_at_next] = sc.n_next as f32;
        }
    }
    t
}

fn fill_market(st: &GameState, me: usize, t_me: &MissTable, opp: usize, t_opp: &MissTable, o: &mut [f32]) {
    let ms = market_scan(st, &st.players[me].board, t_me);
    let opp_market = market_scan(st, &st.players[opp].board, t_opp);
    for slot in 0..5 {
        let base = OFF_MARKET + slot * m::N;
        let o = &mut o[base..base + m::N];
        let id = st.market_cards[slot];
        match (get_card(id), ms[slot]) {
            (Some(card), Some(sc)) => {
                o[m::present] = 1.0;
                o[m::cubes] = card.cubes as f32;
                o[m::first_points] = card.points_track[0] as f32;
                o[m::full_points] = *card.points_track.last().unwrap_or(&0) as f32;
                o[m::me_min_missing] = miss_f(sc.min_missing());
                o[m::me_placements_at_min] = sc.at_min() as f32;
                o[m::opp_min_missing] = miss_f(opp_market[slot].and_then(|s| s.min_missing()));
            }
            _ => {
                o.fill(0.0);
                o[m::me_min_missing] = NO_PLACEMENT;
                o[m::opp_min_missing] = NO_PLACEMENT;
            }
        }
    }
}

/// The feature vector of `state` from `player`'s point of view, written into `out` (len >= N_FEATURES).
pub fn features_into(state: &GameState, player: usize, out: &mut [f32]) {
    let out = &mut out[..N_FEATURES];
    let opp = if state.num_players >= 2 { (player + 1) % state.num_players as usize } else { player };
    fill_global(state, player, out);
    let t_me = fill_player(state, player, OFF_ME, true, out);
    let t_opp = fill_player(state, opp, OFF_OPP, false, out);
    fill_market(state, player, &t_me, opp, &t_opp, out);
}

/// The feature vector of `state` from `player`'s point of view.
pub fn features(state: &GameState, player: usize) -> [f32; N_FEATURES] {
    let mut out = [0f32; N_FEATURES];
    features_into(state, player, &mut out);
    out
}

/// Rewrite only the parts that depend on `player`'s own board and hand (`me_*`, `me_hand*`, `market*_me_*`).
/// `out` must already hold the features of a state that differs from `state` only on `player`'s board.
pub fn refresh_own_board(state: &GameState, player: usize, out: &mut [f32]) {
    let out = &mut out[..N_FEATURES];
    let t_me = fill_player(state, player, OFF_ME, true, out);
    let ms = market_scan(state, &state.players[player].board, &t_me);
    for slot in 0..5 {
        let base = OFF_MARKET + slot * m::N;
        if let Some(sc) = ms[slot] {
            out[base + m::me_min_missing] = miss_f(sc.min_missing());
            out[base + m::me_placements_at_min] = sc.at_min() as f32;
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use harmonies::BoardSide;

    #[test]
    fn features_are_available_for_every_seat_at_a_full_table() {
        let state = GameState::new(4, BoardSide::SideA, 147038);
        for player in 0..4 {
            let values = features(&state, player);
            assert!(values.iter().all(|value| value.is_finite()));
        }
    }
}
