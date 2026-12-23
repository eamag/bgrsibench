//! Animal-card progress and cube placements.

use harmonies::cards::get_card;
use harmonies::state::{GameState, PlayerState, EMPTY_CARD_SLOT};
use harmonies::types::TokenColor;

use crate::tables::{scan, side_tables, MissTable, Place, Scan, SideTables, IMP, KINDS};

/// Points the next cube on a card adds (0 if the card is complete or unknown).
#[inline]
pub fn next_cube_points(card_id: u8, cubes_placed: u8) -> u16 {
    let Some(card) = get_card(card_id) else { return 0 };
    let t = card.points_track;
    let i = cubes_placed as usize;
    if i >= t.len() {
        return 0;
    }
    t[i] - if i == 0 { 0 } else { t[i - 1] }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum CardSource {
    Hand,
    Market,
}

/// One habitat space that still needs tokens.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Need {
    pub hex: u8,
    /// required top colour and full stack height
    pub color: TokenColor,
    pub height: u8,
    /// tokens still to add on this space (1..=3)
    pub tokens: u8,
    /// this space takes the cube
    pub cube_space: bool,
}

/// One incomplete placement of a habitat.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Placement {
    /// the space that takes the cube
    pub cube_hex: u8,
    /// rotation 0..5 (`AxialCoord::orient`)
    pub orientation: u8,
    /// total tokens missing
    pub missing: u8,
    pub needs: Vec<Need>,
}

#[derive(Clone, Debug)]
pub struct CardProgress {
    pub source: CardSource,
    /// hand slot 0..3 (the `c` of cube action 100 + 30*c + hex) or market slot 0..4
    pub slot: u8,
    pub card_id: u8,
    pub name: &'static str,
    pub cubes_placed: u8,
    pub cubes_total: u8,
    pub cubes_left: u8,
    pub points_now: u16,
    pub next_cube_points: u16,
    /// fewest tokens missing over every cube space and rotation (0 = a cube can go now; None = impossible)
    pub min_missing: Option<u8>,
    /// placements (cube space x rotation) at `min_missing`
    pub placements_at_min: u16,
    /// cube spaces with a complete habitat now (bit per hex)
    pub ready_hexes: u32,
    /// fewest tokens missing over the incomplete placements, and how many placements reach it
    pub next_missing: Option<u8>,
    pub placements_at_next: u16,
    /// up to `top` incomplete placements, fewest missing first (ties: cube space, then rotation)
    pub best: Vec<Placement>,
}

fn placement_detail(t: &MissTable, p: &Place, missing: u16) -> Placement {
    let mut needs = Vec::with_capacity(p.n as usize);
    for i in 0..p.n as usize {
        let m = t.at(p.idx[i]);
        if m > 0 {
            let (hex, kind, cube_space) = p.space(i);
            let (color, height) = KINDS[kind];
            needs.push(Need { hex, color, height, tokens: m as u8, cube_space });
        }
    }
    Placement { cube_hex: p.anchor, orientation: p.orient, missing: missing as u8, needs }
}

fn progress_one(
    t: &MissTable,
    tabs: &SideTables,
    source: CardSource,
    slot: u8,
    card_id: u8,
    cubes_placed: u8,
    top: usize,
) -> CardProgress {
    let card = get_card(card_id);
    let cubes_total = card.map(|c| c.cubes).unwrap_or(0);
    let done = cubes_placed >= cubes_total;
    let places = tabs.card(card_id);
    let sc = if done { Scan { next_min: IMP, ..Default::default() } } else { scan(t, tabs, card_id) };
    let mut best = Vec::new();
    if top > 0 && !done && sc.next_min < IMP {
        let mut cand: Vec<(u16, u8, u8, usize)> = Vec::new();
        for (i, p) in places.iter().enumerate() {
            let s: u16 = p.idx.iter().map(|&x| t.at(x)).sum();
            if s > 0 && s < IMP {
                cand.push((s, p.anchor, p.orient, i));
            }
        }
        cand.sort_unstable();
        best = cand.iter().take(top).map(|&(s, _, _, i)| placement_detail(t, &places[i], s)).collect();
    }
    let points_now = if cubes_placed == 0 {
        0
    } else {
        card.map(|c| c.points_track[(cubes_placed as usize - 1).min(c.points_track.len() - 1)]).unwrap_or(0)
    };
    CardProgress {
        source,
        slot,
        card_id,
        name: card.map(|c| c.name).unwrap_or("?"),
        cubes_placed,
        cubes_total,
        cubes_left: cubes_total.saturating_sub(cubes_placed),
        points_now,
        next_cube_points: next_cube_points(card_id, cubes_placed),
        min_missing: if done { None } else { sc.min_missing().map(|m| m as u8) },
        placements_at_min: if done { 0 } else { sc.at_min() },
        ready_hexes: sc.ready,
        next_missing: sc.next_missing().map(|m| m as u8),
        placements_at_next: sc.n_next,
        best,
    }
}

/// Progress of every card in `player`'s hand (and of the face-up market cards on `player`'s board if
/// `include_market`), with up to 3 incomplete placements each. See [`card_progress_top`].
pub fn card_progress(state: &GameState, player: usize, include_market: bool) -> Vec<CardProgress> {
    card_progress_top(state, player, include_market, 3)
}

pub fn card_progress_top(state: &GameState, player: usize, include_market: bool, top: usize) -> Vec<CardProgress> {
    let p = &state.players[player];
    let tabs = side_tables(p.board.side);
    let t = MissTable::new(&p.board);
    let mut out = Vec::with_capacity(9);
    for (slot, c) in p.cards.iter().enumerate() {
        if c.is_empty() {
            continue;
        }
        out.push(progress_one(&t, tabs, CardSource::Hand, slot as u8, c.card_id, c.cubes_placed, top));
    }
    if include_market {
        for (slot, &id) in state.market_cards.iter().enumerate() {
            if id == EMPTY_CARD_SLOT || get_card(id).is_none() {
                continue;
            }
            out.push(progress_one(&t, tabs, CardSource::Market, slot as u8, id, 0, top));
        }
    }
    out
}

/// A cube placement that is legal for `player` (on their turn) and what it scores.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct CubeOption {
    /// action id 100 + 30*card_slot + hex
    pub action: u32,
    pub card_slot: u8,
    pub hex: u8,
    pub card_id: u8,
    /// points the cube adds now (the card's next number minus its current one)
    pub points: u16,
}

/// Every cube placement `player` could make now, in action-id order. These are exactly the `PlaceCube` actions
/// of the engine's legal mask when `player` is to move (cubes may be placed at any point of a turn).
pub fn cube_options(state: &GameState, player: usize) -> Vec<CubeOption> {
    let p = &state.players[player];
    let tabs = side_tables(p.board.side);
    let t = MissTable::new(&p.board);
    let mut out = Vec::new();
    for (slot, c) in p.cards.iter().enumerate() {
        if c.is_empty() || c.cubes_placed >= c.max_cubes || get_card(c.card_id).is_none() {
            continue;
        }
        let sc = scan(&t, tabs, c.card_id);
        let points = next_cube_points(c.card_id, c.cubes_placed);
        for hex in crate::eval::bits(sc.ready) {
            out.push(CubeOption {
                action: 100 + 30 * slot as u32 + hex as u32,
                card_slot: slot as u8,
                hex: hex as u8,
                card_id: c.card_id,
                points,
            });
        }
    }
    out
}

/// Scans of a player's hand (by slot), for the features.
#[derive(Clone, Copy, Debug, Default)]
pub struct HandScan {
    pub present: [bool; 4],
    pub cubes_left: [u8; 4],
    pub next_points: [u16; 4],
    pub scans: [Scan; 4],
}

pub fn hand_scan(p: &PlayerState, t: &MissTable) -> HandScan {
    let tabs = side_tables(p.board.side);
    let mut h = HandScan::default();
    for (slot, c) in p.cards.iter().enumerate() {
        h.scans[slot] = Scan { next_min: IMP, ..Default::default() };
        if c.is_empty() || get_card(c.card_id).is_none() {
            continue;
        }
        h.present[slot] = true;
        h.cubes_left[slot] = c.max_cubes.saturating_sub(c.cubes_placed);
        if h.cubes_left[slot] == 0 {
            continue;
        }
        h.next_points[slot] = next_cube_points(c.card_id, c.cubes_placed);
        h.scans[slot] = scan(t, tabs, c.card_id);
    }
    h
}

/// Scans of the market cards (by market slot) on one board.
pub fn market_scan(state: &GameState, side_board: &harmonies::board::PlayerBoard, t: &MissTable) -> [Option<Scan>; 5] {
    let tabs = side_tables(side_board.side);
    let mut out = [None; 5];
    for (slot, &id) in state.market_cards.iter().enumerate() {
        if id != EMPTY_CARD_SLOT && get_card(id).is_some() {
            out[slot] = Some(scan(t, tabs, id));
        }
    }
    out
}
