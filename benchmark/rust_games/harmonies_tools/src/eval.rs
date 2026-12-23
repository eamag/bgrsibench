//! Score breakdown and board statistics for one player, from the bitboards (no allocation).
//!
//! `board_eval` re-derives the engine's scoring (`harmonies::scoring::calculate_score`) so that the river length
//! and the other intermediate quantities come out of the same pass; `score_breakdown` calls the engine itself.

use harmonies::board::PlayerBoard;
use harmonies::cards::get_card;
use harmonies::geometry::{SideAGeometry, SideBGeometry};
use harmonies::scoring::{calculate_score, river_points, ScoreBreakdown};
use harmonies::state::{GameState, PlayerState};
use harmonies::types::BoardSide;

/// Per-category points exactly as the engine scores them (it calls `harmonies::scoring::calculate_score`).
pub fn score_breakdown(state: &GameState, player: usize) -> ScoreBreakdown {
    calculate_score(&state.players[player])
}

#[inline(always)]
pub fn neighbor_masks(side: BoardSide) -> &'static [u32] {
    match side {
        BoardSide::SideA => &SideAGeometry::NEIGHBOR_MASKS,
        BoardSide::SideB | BoardSide::WideRoute => &SideBGeometry::NEIGHBOR_MASKS,
    }
}

#[inline(always)]
pub fn height_points(height: u8) -> u16 {
    match height {
        1 => 1,
        2 => 3,
        3 => 7,
        _ => 0,
    }
}

#[inline(always)]
pub fn bits(mut mask: u32) -> impl Iterator<Item = usize> {
    std::iter::from_fn(move || {
        if mask == 0 {
            None
        } else {
            let h = mask.trailing_zeros() as usize;
            mask &= mask - 1;
            Some(h)
        }
    })
}

/// Union of the neighbourhoods of `mask`.
#[inline(always)]
pub fn adjacent(nm: &[u32], mask: u32) -> u32 {
    let mut a = 0;
    for h in bits(mask) {
        a |= nm[h];
    }
    a
}

#[inline(always)]
fn flood(nm: &[u32], start: usize, within: u32) -> u32 {
    let mut group = 1u32 << start;
    let mut frontier = group;
    while frontier != 0 {
        let h = frontier.trailing_zeros() as usize;
        frontier &= frontier - 1;
        let grown = nm[h] & within & !group;
        group |= grown;
        frontier |= grown;
    }
    group
}

/// Tokens on the longest "shortest path between two ends" of any river (the engine's definition).
pub fn longest_river(nm: &[u32], water: u32) -> u32 {
    let mut best = 0;
    let mut rest = water;
    while rest != 0 {
        let comp = flood(nm, rest.trailing_zeros() as usize, water);
        rest &= !comp;
        if comp.count_ones() <= best {
            continue; // a component can never beat its own size
        }
        for start in bits(comp) {
            let mut visited = 1u32 << start;
            let mut frontier = visited;
            let mut length = 1;
            loop {
                let next = adjacent(nm, frontier) & comp & !visited;
                if next == 0 {
                    break;
                }
                visited |= next;
                frontier = next;
                length += 1;
            }
            best = best.max(length);
        }
    }
    best
}

/// Different top colours on the spaces around a hex with neighbour mask `n`.
#[inline(always)]
pub fn colors_around(b: &PlayerBoard, n: u32) -> u32 {
    ((b.top_blue & n) != 0) as u32
        + ((b.top_grey & n) != 0) as u32
        + ((b.top_brown & n) != 0) as u32
        + ((b.top_green & n) != 0) as u32
        + ((b.top_yellow & n) != 0) as u32
        + ((b.top_red & n) != 0) as u32
}

/// Animal-card points: the reached number on every card in hand plus the last number of every completed card.
pub fn card_points(p: &PlayerState) -> u16 {
    let mut cards: u16 = p.cards.iter().map(|c| c.current_score()).sum();
    for i in bits(p.completed_cards_mask) {
        if let Some(card) = get_card(i as u8 + 1) {
            cards += *card.points_track.last().unwrap_or(&0);
        }
    }
    cards
}

/// Everything about one board the features need, from one pass.
#[derive(Clone, Copy, Debug, Default)]
pub struct BoardEval {
    pub score: ScoreBreakdown,
    pub empty: u32,
    pub tokens: u32,
    pub cubes_on_board: u32,
    /// stacks per kind (see `tables::KINDS`)
    pub kind_counts: [u32; 12],
    pub tree_finish_points: u32,
    pub grey_isolated: u32,
    pub grey_isolated_points: u32,
    pub grey_stackable: u32,
    pub fields_scoring: u32,
    pub lone_yellows: u32,
    pub lone_yellows_extendable: u32,
    pub yellow_frontier: u32,
    pub longest_river: u32,
    pub blue_groups: u32,
    pub river_frontier: u32,
    pub buildings_scoring: u32,
    pub buildings_unscored: u32,
    pub building_bases_ready: u32,
    pub building_empty_ready: u32,
}

pub fn board_eval(p: &PlayerState) -> BoardEval {
    let b = &p.board;
    let side = b.side;
    let nm = neighbor_masks(side);
    let all = b.board_mask();
    let empty = all & !b.occupied_mask;
    let (h1, h2, h3) = (b.height_1, b.height_2, b.height_3);
    let mut e = BoardEval {
        empty: empty.count_ones(),
        tokens: h1.count_ones() + 2 * h2.count_ones() + 3 * h3.count_ones(),
        cubes_on_board: b.cube_mask.count_ones(),
        ..Default::default()
    };
    e.kind_counts = [
        (b.top_blue & h1).count_ones(),
        (b.top_grey & h1).count_ones(),
        (b.top_grey & h2).count_ones(),
        (b.top_grey & h3).count_ones(),
        (b.top_brown & h1).count_ones(),
        (b.top_brown & h2).count_ones(),
        (b.top_green & h1).count_ones(),
        (b.top_green & h2).count_ones(),
        (b.top_green & h3).count_ones(),
        (b.top_yellow & h1).count_ones(),
        (b.top_red & h1).count_ones(),
        (b.top_red & h2).count_ones(),
    ];

    // Trees.
    let g = b.top_green;
    let trees = (g & h1).count_ones() + 3 * (g & h2).count_ones() + 7 * (g & h3).count_ones();
    e.tree_finish_points = 3 * (b.top_brown & h1).count_ones() + 7 * (b.top_brown & h2).count_ones();

    // Mountains.
    let grey = b.top_grey;
    let mut mountains = 0u32;
    for h in bits(grey) {
        let pts = height_points(b.stacks[h].height()) as u32;
        if nm[h] & grey != 0 {
            mountains += pts;
        } else {
            e.grey_isolated += 1;
            e.grey_isolated_points += pts;
        }
    }
    e.grey_stackable = (grey & !h3 & !b.cube_mask).count_ones();

    // Fields.
    let yellow = b.top_yellow;
    let mut rest = yellow;
    while rest != 0 {
        let start = rest.trailing_zeros() as usize;
        let group = flood(nm, start, yellow);
        rest &= !group;
        if group.count_ones() >= 2 {
            e.fields_scoring += 1;
        } else {
            e.lone_yellows += 1;
            if nm[start] & empty != 0 {
                e.lone_yellows_extendable += 1;
            }
        }
    }
    e.yellow_frontier = (adjacent(nm, yellow) & empty).count_ones();

    // Water.
    let water = b.top_blue;
    let mut rest = water;
    while rest != 0 {
        rest &= !flood(nm, rest.trailing_zeros() as usize, water);
        e.blue_groups += 1;
    }
    e.river_frontier = (adjacent(nm, water) & empty).count_ones();
    let water_points = match side {
        BoardSide::SideA | BoardSide::WideRoute => {
            e.longest_river = longest_river(nm, water);
            river_points(e.longest_river) as u32
        }
        BoardSide::SideB => {
            e.longest_river = longest_river(nm, water);
            let mut land = all & !water;
            let mut islands = 0u32;
            while land != 0 {
                land &= !flood(nm, land.trailing_zeros() as usize, land);
                islands += 1;
            }
            islands.max(1) * 5
        }
    };

    // Buildings.
    for h in bits(b.top_red & h2) {
        if colors_around(b, nm[h]) >= 3 {
            e.buildings_scoring += 1;
        } else {
            e.buildings_unscored += 1;
        }
    }
    for h in bits((b.top_brown | b.top_grey | b.top_red) & h1 & !b.cube_mask) {
        if colors_around(b, nm[h]) >= 3 {
            e.building_bases_ready += 1;
        }
    }
    for h in bits(empty) {
        if colors_around(b, nm[h]) >= 3 {
            e.building_empty_ready += 1;
        }
    }

    let cards = card_points(p);
    let s = ScoreBreakdown {
        trees: trees as u16,
        mountains: mountains as u16,
        fields: 5 * e.fields_scoring as u16,
        buildings: 5 * e.buildings_scoring as u16,
        water: water_points as u16,
        cards,
        total: 0,
    };
    e.score = ScoreBreakdown { total: s.trees + s.mountains + s.fields + s.buildings + s.water + s.cards, ..s };
    e
}
