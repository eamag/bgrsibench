//! End-of-game scoring ("Tallying points", rulebook pp. 8-9).

use crate::board::PlayerBoard;
use crate::cards::get_card;
use crate::geometry::get_neighbor_mask;
use crate::state::{GameState, PlayerState};
use crate::types::BoardSide;
use serde::{Deserialize, Serialize};

#[derive(Clone, Copy, PartialEq, Eq, Default, Debug, Serialize, Deserialize)]
pub struct ScoreBreakdown {
    pub trees: u16,
    pub mountains: u16,
    pub fields: u16,
    pub buildings: u16,
    pub water: u16,
    pub cards: u16,
    pub total: u16,
}

#[inline(always)]
fn height_points(height: u8) -> u16 {
    match height {
        1 => 1,
        2 => 3,
        3 => 7,
        _ => 0,
    }
}

/// Points for a river of `length` tokens: 0, 2, 5, 8, 11, 15, then +4 per extra token.
#[inline(always)]
pub fn river_points(length: u32) -> u16 {
    match length {
        0 | 1 => 0,
        2 => 2,
        3 => 5,
        4 => 8,
        5 => 11,
        6 => 15,
        n => 15 + 4 * (n as u16 - 6),
    }
}

/// Iterates over the set bits of a hex bitboard.
#[inline(always)]
fn bits(mut mask: u32) -> impl Iterator<Item = u8> {
    std::iter::from_fn(move || {
        if mask == 0 {
            None
        } else {
            let h = mask.trailing_zeros() as u8;
            mask &= mask - 1;
            Some(h)
        }
    })
}

/// The connected group containing `start`, restricted to `within`.
#[inline(always)]
fn flood(side: BoardSide, start: u8, within: u32) -> u32 {
    let mut group = 1u32 << start;
    let mut frontier = group;
    while frontier != 0 {
        let h = frontier.trailing_zeros() as u8;
        frontier &= frontier - 1;
        let grown = get_neighbor_mask(side, h) & within & !group;
        group |= grown;
        frontier |= grown;
    }
    group
}

/// Number of distinct top colours on the spaces around `hex`.
#[inline(always)]
fn colors_around(board: &PlayerBoard, hex: u8) -> u8 {
    let n = get_neighbor_mask(board.side, hex);
    [
        board.top_blue,
        board.top_grey,
        board.top_brown,
        board.top_green,
        board.top_yellow,
        board.top_red,
    ]
    .iter()
    .filter(|&&mask| (mask & n) != 0)
    .count() as u8
}

/// Number of tokens on the shortest path from `start` to the farthest token of its river.
#[inline(always)]
fn farthest_in_river(side: BoardSide, start: u8, river: u32) -> u32 {
    let mut visited = 1u32 << start;
    let mut frontier = visited;
    let mut length = 1;
    loop {
        let mut next = 0u32;
        for h in bits(frontier) {
            next |= get_neighbor_mask(side, h);
        }
        next &= river & !visited;
        if next == 0 {
            return length;
        }
        visited |= next;
        frontier = next;
        length += 1;
    }
}

/// Length in tokens of the best river: the longest "shortest path between two ends".
fn longest_river(board: &PlayerBoard) -> u32 {
    let water = board.top_blue;
    bits(water)
        .map(|start| farthest_in_river(board.side, start, flood(board.side, start, water)))
        .max()
        .unwrap_or(0)
}

/// Side B: every group of non-water spaces separated by water is an island (always at least 1).
fn island_groups(board: &PlayerBoard) -> u16 {
    let mut land = board.board_mask() & !board.top_blue;
    let mut count = 0u16;
    while land != 0 {
        let group = flood(board.side, land.trailing_zeros() as u8, land);
        land &= !group;
        count += 1;
    }
    count.max(1)
}

/// Computes the complete score breakdown for a player.
pub fn calculate_score(player: &PlayerState) -> ScoreBreakdown {
    let board = &player.board;
    let side = board.side;

    // Trees: a green token on 0, 1 or 2 brown tokens scores 1 / 3 / 7.
    let trees: u16 = bits(board.top_green)
        .map(|h| height_points(board.stacks[h as usize].height()))
        .sum();

    // Mountains: 1 / 3 / 7 by height, but only next to another mountain.
    let grey = board.top_grey;
    let mountains: u16 = bits(grey)
        .filter(|&h| (get_neighbor_mask(side, h) & grey) != 0)
        .map(|h| height_points(board.stacks[h as usize].height()))
        .sum();

    // Fields: 5 per separate group of 2 or more yellow tokens.
    let mut fields = 0u16;
    let mut yellow = board.top_yellow;
    while yellow != 0 {
        let group = flood(side, yellow.trailing_zeros() as u8, yellow);
        if group.count_ones() >= 2 {
            fields += 5;
        }
        yellow &= !group;
    }

    // Buildings: 5 each when surrounded by 3 or more different colours.
    let buildings: u16 = bits(board.top_red & board.height_2)
        .filter(|&h| colors_around(board, h) >= 3)
        .count() as u16
        * 5;

    let water = match side {
        BoardSide::SideA | BoardSide::WideRoute => river_points(longest_river(board)),
        BoardSide::SideB => island_groups(board) * 5,
    };

    // Animal cards: the topmost uncovered number, for unfinished and finished cards alike.
    let mut cards = 0u16;
    for card in &player.cards {
        cards += card.current_score();
    }
    for id in 1..=32u8 {
        if (player.completed_cards_mask & (1u32 << (id - 1))) != 0 {
            if let Some(card) = get_card(id) {
                cards += *card.points_track.last().unwrap_or(&0);
            }
        }
    }

    ScoreBreakdown {
        trees,
        mountains,
        fields,
        buildings,
        water,
        cards,
        total: trees + mountains + fields + buildings + water + cards,
    }
}

/// Indices of the winning player(s). Ties are broken by animal cubes placed; a remaining tie
/// is a shared victory.
pub fn winners(state: &GameState) -> Vec<u8> {
    let key = |i: usize| {
        let p = &state.players[i];
        (calculate_score(p).total, p.total_cubes_placed)
    };
    let n = state.num_players as usize;
    let best = (0..n).map(key).max().unwrap_or((0, 0));
    (0..n).filter(|&i| key(i) == best).map(|i| i as u8).collect()
}

// ---------------------------------------------------------------------------------------------
// Explanations for the interface: which spaces score what. Not used on the simulation hot path.
// ---------------------------------------------------------------------------------------------

#[derive(Clone, Debug, Serialize)]
pub struct HexPoints {
    pub hex: u8,
    pub points: u16,
}

#[derive(Clone, Debug, Serialize)]
pub struct GroupPoints {
    pub hexes: Vec<u8>,
    pub points: u16,
}

#[derive(Clone, Debug, Serialize)]
pub struct BuildingPoints {
    pub hex: u8,
    pub points: u16,
    /// Different colours around the building (3 are needed).
    pub colors: u8,
}

#[derive(Clone, Debug, Serialize)]
pub struct ScoreExplanation {
    pub totals: ScoreBreakdown,
    /// Every tree and bare trunk (a trunk without a green top scores 0).
    pub trees: Vec<HexPoints>,
    /// Every mountain; isolated ones score 0.
    pub mountains: Vec<HexPoints>,
    /// Every group of yellow tokens; single tokens score 0.
    pub fields: Vec<GroupPoints>,
    /// Every red-topped stack; a lone red token is not a building yet and scores 0.
    pub buildings: Vec<BuildingPoints>,
    /// Side A: the tokens of the best river, in order from one end to the other.
    pub river: Vec<u8>,
    /// Side B: the islands.
    pub islands: Vec<Vec<u8>>,
}

/// The tokens along the best river, end to end.
fn best_river_path(board: &PlayerBoard) -> Vec<u8> {
    let side = board.side;
    let water = board.top_blue;
    let mut best: Vec<u8> = Vec::new();
    for start in bits(water) {
        let river = flood(side, start, water);
        // Breadth-first search remembering each token's predecessor.
        let mut parent = [u8::MAX; 32];
        let mut visited = 1u32 << start;
        let mut queue = std::collections::VecDeque::from([start]);
        let mut last = start;
        while let Some(h) = queue.pop_front() {
            last = h;
            for n in bits(get_neighbor_mask(side, h) & river & !visited) {
                visited |= 1 << n;
                parent[n as usize] = h;
                queue.push_back(n);
            }
        }
        let mut path = vec![last];
        while parent[*path.last().unwrap() as usize] != u8::MAX {
            path.push(parent[*path.last().unwrap() as usize]);
        }
        if path.len() > best.len() {
            best = path;
        }
    }
    best
}

pub fn explain_score(player: &PlayerState) -> ScoreExplanation {
    let board = &player.board;
    let side = board.side;

    let trees = bits(board.top_green | board.top_brown)
        .map(|hex| {
            let stack = board.stacks[hex as usize];
            let points = if (board.top_green & (1 << hex)) != 0 {
                height_points(stack.height())
            } else {
                0
            };
            HexPoints { hex, points }
        })
        .collect();

    let grey = board.top_grey;
    let mountains = bits(grey)
        .map(|hex| {
            let linked = (get_neighbor_mask(side, hex) & grey) != 0;
            let points = if linked {
                height_points(board.stacks[hex as usize].height())
            } else {
                0
            };
            HexPoints { hex, points }
        })
        .collect();

    let mut fields = Vec::new();
    let mut yellow = board.top_yellow;
    while yellow != 0 {
        let group = flood(side, yellow.trailing_zeros() as u8, yellow);
        yellow &= !group;
        fields.push(GroupPoints {
            hexes: bits(group).collect(),
            points: if group.count_ones() >= 2 { 5 } else { 0 },
        });
    }

    let buildings = bits(board.top_red)
        .map(|hex| {
            let colors = colors_around(board, hex);
            let built = board.stacks[hex as usize].height() == 2;
            BuildingPoints {
                hex,
                points: if built && colors >= 3 { 5 } else { 0 },
                colors,
            }
        })
        .collect();

    let (river, islands) = match side {
        BoardSide::SideA | BoardSide::WideRoute => (best_river_path(board), Vec::new()),
        BoardSide::SideB => {
            let mut groups = Vec::new();
            let mut land = board.board_mask() & !board.top_blue;
            while land != 0 {
                let group = flood(side, land.trailing_zeros() as u8, land);
                land &= !group;
                groups.push(bits(group).collect());
            }
            (Vec::new(), groups)
        }
    };

    ScoreExplanation {
        totals: calculate_score(player),
        trees,
        mountains,
        fields,
        buildings,
        river,
        islands,
    }
}
