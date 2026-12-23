//! Breakthrough on 8x8: iterative-deepening alpha-beta, evaluated by material and advancement.
//! The observation string is eight rank rows of "b", "w", "." and a file line.
//! Action names are "from" + "to" squares, with "*" on captures.

use arena_sdk::{export_policy, fuel_left, Observation, Rng};

const NOT_A: u64 = 0xfefe_fefe_fefe_fefe;
const NOT_H: u64 = 0x7f7f_7f7f_7f7f_7f7f;
const WIN: i32 = 10_000;

fn square(name: &[u8]) -> usize {
    (name[1] - b'1') as usize * 8 + (name[0] - b'a') as usize
}

/// `up`: the side moves towards rank 8.
fn forward(b: u64, up: bool) -> u64 {
    if up {
        b << 8
    } else {
        b >> 8
    }
}

fn goal(up: bool) -> u64 {
    if up {
        0xff << 56
    } else {
        0xff
    }
}

fn value(mut pieces: u64, up: bool) -> i32 {
    let mut total = 0;
    while pieces != 0 {
        let i = pieces.trailing_zeros();
        pieces &= pieces - 1;
        let advance = if up { i / 8 } else { 7 - i / 8 } as i32;
        total += 10 + advance * advance;
    }
    total
}

struct Search {
    nodes: u64,
    floor: u64,
    stop: bool,
}

impl Search {
    fn negamax(&mut self, me: u64, them: u64, up: bool, depth: u32, mut alpha: i32, beta: i32) -> i32 {
        self.nodes += 1;
        if self.nodes % 512 == 0 && fuel_left() < self.floor {
            self.stop = true;
        }
        if self.stop {
            return 0;
        }
        // The opponent's last move reached our back rank, or took our last piece.
        if them & goal(!up) != 0 || me == 0 {
            return -WIN - depth as i32;
        }
        if depth == 0 {
            return value(me, up) - value(them, !up);
        }
        let ahead = forward(me, up);
        let sets = [
            (((ahead << 1) & NOT_A) & !me, 1i32),
            (((ahead >> 1) & NOT_H) & !me, -1),
            (ahead & !me & !them, 0),
        ];
        let step = if up { 8 } else { -8 };
        for (mut targets, shift) in sets {
            while targets != 0 {
                let to = targets & targets.wrapping_neg();
                targets ^= to;
                let from = 1u64 << (to.trailing_zeros() as i32 - step - shift);
                let score = -self.negamax(them & !to, me ^ from ^ to, !up, depth - 1, -beta, -alpha);
                if score >= beta {
                    return score;
                }
                alpha = alpha.max(score);
            }
        }
        // Breakthrough always has a move while a side has pieces.
        alpha
    }
}

fn choose(obs: &Observation, seed: u64) -> usize {
    let moves: Vec<(u64, u64)> = obs
        .names
        .iter()
        .map(|n| (1u64 << square(&n.as_bytes()[0..2]), 1u64 << square(&n.as_bytes()[2..4])))
        .collect();
    let (from, to) = moves[0];
    let up = to > from;
    let (mut black, mut white) = (0u64, 0u64);
    for line in obs.state.lines() {
        let row = line.as_bytes();
        if row.len() == 9 && row[0].is_ascii_digit() {
            let rank = (row[0] - b'1') as usize;
            for (file, &c) in row[1..].iter().enumerate() {
                match c {
                    b'b' => black |= 1 << (rank * 8 + file),
                    b'w' => white |= 1 << (rank * 8 + file),
                    _ => {}
                }
            }
        }
    }
    let (me, them) = if black & from != 0 { (black, white) } else { (white, black) };
    let mut order: Vec<usize> = (0..moves.len()).collect();
    let mut rng = Rng(seed);
    for i in (1..order.len()).rev() {
        order.swap(i, rng.below(i + 1));
    }
    let mut search = Search { nodes: 0, floor: fuel_left() / 5 * 2, stop: false };
    let mut best = order[0];
    for depth in 1..40 {
        let (mut alpha, mut pick) = (-2 * WIN, best);
        for &i in &order {
            let (from, to) = moves[i];
            let score = -search.negamax(them & !to, me ^ from ^ to, !up, depth - 1, -2 * WIN, -alpha);
            if search.stop {
                return best;
            }
            if score > alpha {
                (alpha, pick) = (score, i);
            }
        }
        best = pick;
        if alpha.abs() >= WIN {
            break;
        }
        let at = order.iter().position(|&i| i == best).unwrap_or(0);
        order[..=at].rotate_right(1);
    }
    best
}

export_policy!(choose);
