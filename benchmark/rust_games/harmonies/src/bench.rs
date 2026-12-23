//! `benchgame::Game` for Harmonies (2 players).
//!
//! Hidden information in the engine's `GameState`: the order of the remaining animal-card deck
//! (`deck[deck_head..deck_len]`) and the PRNG (`rng_state`) that draws tokens from the pouch and drives every
//! future draw. The pouch *contents* (`pouch_counts`) are public: every token that ever left the pouch was seen
//! by both players (on a board, in a depot, or discarded face up), so the counts follow from the public record;
//! which token comes out next is decided only by `rng_state`. `seat_view` therefore shuffles the unseen deck
//! cards and reseeds the PRNG; everything else (boards, depots, market, hands, scores, turn state) is kept.

use benchgame::{Game, SplitMix64, Turn};
use serde_json::{json, Value};

use crate::actions::{Action, ACTION_SPACE_SIZE};
use crate::cards::{get_card, BASE_CARDS};
use crate::geometry::{get_neighbor, hex_to_axial, INVALID_HEX};
use crate::rules::{generate_legal_action_mask, step};
use crate::scoring::{calculate_score, winners};
use crate::state::{GameState, EMPTY_CARD_SLOT};
use crate::types::{BoardSide, HexDir, TokenColor};

#[derive(Clone, Copy, Debug)]
pub struct Harmonies {
    pub state: GameState,
}

pub fn color_name(c: TokenColor) -> &'static str {
    match c {
        TokenColor::None => "none",
        TokenColor::Blue => "blue",
        TokenColor::Grey => "grey",
        TokenColor::Brown => "brown",
        TokenColor::Green => "green",
        TokenColor::Yellow => "yellow",
        TokenColor::Red => "red",
    }
}

fn side_name(s: BoardSide) -> &'static str {
    match s {
        BoardSide::SideA => "A",
        BoardSide::SideB => "B",
        BoardSide::WideRoute => "wide",
    }
}

fn card_name(id: u8) -> &'static str {
    get_card(id).map(|c| c.name).unwrap_or("?")
}

impl Harmonies {
    pub fn from_state(state: GameState) -> Self {
        Self { state }
    }

    fn stack_json(st: crate::board::HexStack) -> Vec<&'static str> {
        let h = st.height();
        let mut v = Vec::with_capacity(3);
        if h >= 1 {
            v.push(color_name(st.bottom()));
        }
        if h >= 2 {
            v.push(color_name(st.middle()));
        }
        if h >= 3 {
            v.push(color_name(st.top()));
        }
        v
    }
}

impl Game for Harmonies {
    const NAME: &'static str = "harmonies";

    fn new_game(seed: u64, config: &str) -> Result<Self, String> {
        let mut side = BoardSide::SideA;
        for kv in config.split(',').map(str::trim).filter(|s| !s.is_empty()) {
            let (k, v) = kv.split_once('=').ok_or_else(|| format!("bad option {kv:?}"))?;
            match (k.trim(), v.trim()) {
                ("side", "A") | ("side", "a") => side = BoardSide::SideA,
                ("side", "B") | ("side", "b") => side = BoardSide::SideB,
                ("side", "wide") => side = BoardSide::WideRoute,
                _ => return Err(format!("unknown option {kv:?} (supported: side=A|B|wide)")),
            }
        }
        // Spread the benchmark's small integer seeds over the 64-bit xorshift state (never 0).
        let mut sm = SplitMix64(seed);
        let mut s = sm.next_u64();
        if s == 0 {
            s = 0x853c_49e6_748f_ea9b;
        }
        Ok(Self { state: GameState::new(2, side, s) })
    }

    fn num_players(&self) -> usize {
        self.state.num_players as usize
    }

    fn num_distinct_actions(&self) -> usize {
        ACTION_SPACE_SIZE
    }

    #[inline]
    fn turn(&self) -> Turn {
        if self.state.is_game_over {
            Turn::Terminal
        } else {
            Turn::Seat(self.state.current_player as usize)
        }
    }

    #[inline]
    fn legal_actions(&self, out: &mut Vec<u32>) {
        if self.state.is_game_over {
            return;
        }
        let mask = generate_legal_action_mask(&self.state);
        for (w, &bits) in mask.0.iter().enumerate() {
            let mut b = bits;
            while b != 0 {
                let t = b.trailing_zeros();
                out.push((w as u32) * 64 + t);
                b &= b - 1;
            }
        }
    }

    fn action_name(&self, action: u32) -> String {
        let s = &self.state;
        let p = s.current_player_state();
        match Action::from_id(action as usize) {
            Some(Action::DraftTokens(d)) => {
                let t = s.central_tokens[d as usize];
                format!("take depot {d} [{}, {}, {}]", color_name(t[0]), color_name(t[1]), color_name(t[2]))
            }
            Some(Action::PlaceToken { slot, hex }) => {
                format!("place {} (token {slot}) on hex {hex}", color_name(s.drafted_tokens[slot as usize]))
            }
            Some(Action::PickAnimalCard(m)) => {
                let id = s.market_cards[m as usize];
                format!("take card {m}: {} (#{id})", card_name(id))
            }
            Some(Action::PlaceCube { card_slot, hex }) => {
                let id = p.cards[card_slot as usize].card_id;
                format!("cube from hand card {card_slot} ({}) on hex {hex}", card_name(id))
            }
            Some(Action::EndTurn) => "end turn".to_string(),
            None => format!("invalid action {action}"),
        }
    }

    #[inline]
    fn apply_action(&mut self, action: u32) -> Result<(), String> {
        let a = Action::from_id(action as usize).ok_or_else(|| format!("action id {action} out of range"))?;
        step(&mut self.state, a).map(|_| ()).map_err(|e| format!("{e:?}"))
    }

    fn returns(&self) -> Vec<f64> {
        let n = self.num_players();
        if !self.state.is_game_over {
            return vec![0.0; n];
        }
        let w = winners(&self.state);
        if w.len() == n {
            return vec![0.0; n];
        }
        (0..n).map(|i| if w.contains(&(i as u8)) { 1.0 } else { -1.0 }).collect()
    }

    fn scores(&self) -> Vec<f64> {
        (0..self.num_players()).map(|i| calculate_score(&self.state.players[i]).total as f64).collect()
    }

    fn observation_json(&self, seat: usize) -> String {
        let s = &self.state;
        let n = s.num_players as usize;
        let hex_count = s.players[0].board.hex_count();
        let players: Vec<Value> = (0..n)
            .map(|i| {
                let p = &s.players[i];
                let board: Vec<Value> = (0..hex_count)
                    .map(|h| {
                        let st = p.board.stacks[h];
                        json!({"stack": Self::stack_json(st), "cube": st.has_cube()})
                    })
                    .collect();
                let hand: Vec<Value> = p
                    .cards
                    .iter()
                    .enumerate()
                    .filter(|(_, c)| !c.is_empty())
                    .map(|(slot, c)| {
                        json!({"slot": slot, "card_id": c.card_id, "name": card_name(c.card_id),
                               "cubes_placed": c.cubes_placed, "max_cubes": c.max_cubes,
                               "points_now": c.current_score()})
                    })
                    .collect();
                let completed: Vec<u8> = (1..=32u8).filter(|id| p.completed_cards_mask & (1u32 << (id - 1)) != 0).collect();
                json!({
                    "board": board,
                    "hand": hand,
                    "completed_cards": completed,
                    "total_cubes_placed": p.total_cubes_placed,
                    "empty_spaces": p.board.empty_spaces_count(),
                    "score": calculate_score(p),
                })
            })
            .collect();
        let depots: Vec<Vec<&str>> = s.central_tokens.iter().map(|d| d.iter().map(|&t| color_name(t)).collect()).collect();
        let market: Vec<Value> = s
            .market_cards
            .iter()
            .map(|&id| if id == EMPTY_CARD_SLOT { Value::Null } else { json!({"card_id": id, "name": card_name(id)}) })
            .collect();
        let pending: Vec<Value> = (0..3)
            .map(|k| if s.drafted_mask & (1 << k) != 0 { json!(color_name(s.drafted_tokens[k])) } else { Value::Null })
            .collect();
        let pouch = json!({
            "blue": s.pouch_counts[1], "grey": s.pouch_counts[2], "brown": s.pouch_counts[3],
            "green": s.pouch_counts[4], "yellow": s.pouch_counts[5], "red": s.pouch_counts[6],
        });
        json!({
            "seat": seat,
            "side": side_name(s.side),
            "current_player": s.current_player,
            "starting_player": s.starting_player,
            "round": s.round_number,
            "players": players,
            "depots": depots,
            "market": market,
            "pending_tokens": pending,
            "tokens_taken_this_turn": s.tokens_drafted,
            "card_taken_this_turn": s.has_drafted_card_this_turn,
            "pouch_counts": pouch,
            "pouch_total": s.pouch_total,
            "deck_remaining": s.deck_len.saturating_sub(s.deck_head),
            "end_game_triggered": s.end_game_triggered,
            "is_game_over": s.is_game_over,
        })
        .to_string()
    }

    fn seat_view(&self, _seat: usize, seed: u64) -> Self {
        let mut st = self.state;
        let mut rng = SplitMix64(seed ^ 0x6A09_E667_F3BC_C909);
        let head = (st.deck_head as usize).min(st.deck.len());
        let len = (st.deck_len as usize).min(st.deck.len());
        if head < len {
            // Sort first: the sample must not depend on the true order of the unseen tokens.
            st.deck[head..len].sort_unstable();
            rng.shuffle(&mut st.deck[head..len]);
        }
        let mut r = rng.next_u64();
        while r == 0 {
            r = rng.next_u64();
        }
        st.rng_state = r;
        Self { state: st }
    }

    fn game_info_json(&self) -> String {
        let side = self.state.side;
        let hex_count = self.state.players[0].board.hex_count();
        let hexes: Vec<Value> = (0..hex_count as u8)
            .map(|h| {
                let a = hex_to_axial(side, h);
                let nb: Vec<Value> = HexDir::ALL
                    .iter()
                    .map(|&d| {
                        let n = get_neighbor(side, h, d);
                        if n == INVALID_HEX { Value::Null } else { json!(n) }
                    })
                    .collect();
                json!({"hex": h, "q": a.q, "r": a.r, "neighbors": nb})
            })
            .collect();
        let cards: Vec<Value> = BASE_CARDS
            .iter()
            .map(|c| {
                let pat: Vec<Value> = c
                    .pattern
                    .iter()
                    .map(|p| json!({"dq": p.offset.q, "dr": p.offset.r, "top": color_name(p.color),
                                    "height": p.height, "cube_here": p.is_cube_dest}))
                    .collect();
                json!({"card_id": c.id, "name": c.name, "cubes": c.cubes, "points_track": c.points_track, "pattern": pat})
            })
            .collect();
        json!({
            "side": side_name(side),
            "hex_count": hex_count,
            "neighbor_dirs": ["E", "NE", "NW", "W", "SW", "SE"],
            "hexes": hexes,
            "cards": cards,
            "action_ids": {
                "take_depot": "0..=4 (depot index)",
                "place_token": "5 + 30*token_slot + hex (token_slot 0..2, hex 0..29)",
                "take_card": "95 + market slot (0..4)",
                "place_cube": "100 + 30*hand_card_slot + hex (hand slot 0..3)",
                "end_turn": "220",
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
