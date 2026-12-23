//! Clobber on 8x8: iterative-deepening alpha-beta over two bitboards, evaluated by mobility.
//! The observation string is eight rank rows ("8xoxoxoxo" .. "1oxoxoxox") and a file line.
//! Action names are "from" + "to" squares, e.g. "b8c8".

use arena_sdk::{export_policy, fuel_left, Observation, Rng};

const NOT_A: u64 = 0xfefe_fefe_fefe_fefe;
const NOT_H: u64 = 0x7f7f_7f7f_7f7f_7f7f;
const WIN: i32 = 10_000;

fn square(name: &[u8]) -> usize {
    (name[1] - b'1') as usize * 8 + (name[0] - b'a') as usize
}

fn neighbours(b: u64) -> u64 {
    ((b << 1) & NOT_A) | ((b >> 1) & NOT_H) | (b << 8) | (b >> 8)
}

/// Number of capturing moves for the side owning `me`.
fn mobility(me: u64, them: u64) -> i32 {
    (((me << 1) & NOT_A & them).count_ones()
        + ((me >> 1) & NOT_H & them).count_ones()
        + ((me << 8) & them).count_ones()
        + ((me >> 8) & them).count_ones()) as i32
}

struct Search {
    nodes: u64,
    floor: u64,
    stop: bool,
}

impl Search {
    fn negamax(&mut self, me: u64, them: u64, depth: u32, mut alpha: i32, beta: i32) -> i32 {
        self.nodes += 1;
        if self.nodes % 512 == 0 && fuel_left() < self.floor {
            self.stop = true;
        }
        if self.stop {
            return 0;
        }
        let moves = mobility(me, them);
        if moves == 0 {
            return -WIN - depth as i32;
        }
        if depth == 0 {
            return moves - mobility(them, me);
        }
        let mut froms = me & neighbours(them);
        while froms != 0 {
            let from = froms & froms.wrapping_neg();
            froms ^= from;
            let mut tos = neighbours(from) & them;
            while tos != 0 {
                let to = tos & tos.wrapping_neg();
                tos ^= to;
                let score = -self.negamax(them ^ to, me ^ from ^ to, depth - 1, -beta, -alpha);
                if score >= beta {
                    return score;
                }
                alpha = alpha.max(score);
            }
        }
        alpha
    }
}

fn choose(obs: &Observation, seed: u64) -> usize {
    let mut grid = [b'.'; 64];
    for line in obs.state.lines() {
        let row = line.as_bytes();
        if row.len() == 9 && row[0].is_ascii_digit() {
            let rank = (row[0] - b'1') as usize;
            grid[rank * 8..rank * 8 + 8].copy_from_slice(&row[1..]);
        }
    }
    let moves: Vec<(u64, u64)> = obs
        .names
        .iter()
        .map(|n| (1u64 << square(&n.as_bytes()[0..2]), 1u64 << square(&n.as_bytes()[2..4])))
        .collect();
    let mine = grid[moves[0].0.trailing_zeros() as usize];
    let (mut me, mut them) = (0u64, 0u64);
    for (i, &c) in grid.iter().enumerate() {
        if c == mine {
            me |= 1 << i;
        } else if c != b'.' {
            them |= 1 << i;
        }
    }
    let mut order: Vec<usize> = (0..moves.len()).collect();
    let mut rng = Rng(seed);
    for i in (1..order.len()).rev() {
        order.swap(i, rng.below(i + 1));
    }
    // Keep 40% of the fuel in reserve.
    let mut search = Search { nodes: 0, floor: fuel_left() / 5 * 2, stop: false };
    let mut best = order[0];
    for depth in 1..40 {
        let (mut alpha, mut pick) = (-2 * WIN, best);
        for &i in &order {
            let (from, to) = moves[i];
            let score = -search.negamax(them ^ to, me ^ from ^ to, depth - 1, -2 * WIN, -alpha);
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
        // Search the best move first on the next iteration.
        let at = order.iter().position(|&i| i == best).unwrap_or(0);
        order[..=at].rotate_right(1);
    }
    best
}

export_policy!(choose);
