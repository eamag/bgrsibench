//! `benchgame::Game` for the native Dune engine. Seats 0/1 are the benchmark's agent seats;
//! seats 2/3 are built-in seats played by a deterministic native policy (middle legal action),
//! resolved inside `apply_action`/`new_game` via `phases::advance`. Everything here is gated
//! by the dual-impl test suite.

use benchgame::{Game, SplitMix64, Turn};
use serde_json::json;

use crate::state::DuneState;
use crate::types::CardDef;
use crate::ACTION_SPACE_SIZE;

#[derive(Clone, Debug)]
pub struct DuneNative {
    pub state: DuneState,
}

impl Game for DuneNative {
    const NAME: &'static str = "dune_native";

    fn new_game(seed: u64, _config: &str) -> Result<Self, String> {
        let mut state = DuneState::new(seed)?;
        crate::phases::advance(&mut state);
        Ok(DuneNative { state })
    }

    fn num_players(&self) -> usize {
        2
    }

    fn num_distinct_actions(&self) -> usize {
        ACTION_SPACE_SIZE as usize
    }

    fn turn(&self) -> Turn {
        match (self.state.terminal, self.state.current) {
            (true, _) => Turn::Terminal,
            (false, Some(seat)) => Turn::Seat(seat & 1),
            (false, None) => Turn::Terminal,
        }
    }

    fn legal_actions(&self, out: &mut Vec<u32>) {
        out.clear();
        if let (false, Some(seat)) = (self.state.terminal, self.state.current) {
            if seat < 2 {
                if let Ok(legal) = crate::phases::phase_actions(&self.state, seat) {
                    out.extend(legal.ids);
                    out.sort_unstable();
                }
            }
        }
    }

    fn action_name(&self, action: u32) -> String {
        if action == crate::rules::REVEAL_ID {
            return "reveal".to_string();
        }
        if let Some(name) = crate::phases::pass_name(action) {
            return name.to_string();
        }
        if let Some(seat) = self.state.current {
            if let Ok(legal) = crate::phases::phase_actions(&self.state, seat) {
                if let Some(pos) = legal.ids.iter().position(|id| *id == action) {
                    return legal.names[pos].clone();
                }
            }
        }
        if let Some((card_idx, space_idx, choice, trash_slot)) =
            crate::rules::decode_placement_full(action)
        {
            if let (Some(card), Some(space)) = (
                self.state.players[self.state.current.unwrap_or(0)].hand.get(card_idx),
                self.state.spaces.get(space_idx),
            ) {
                let trash = if trash_slot > 0 {
                    self.state.players[self.state.current.unwrap_or(0)]
                        .hand
                        .get(trash_slot as usize - 1)
                } else {
                    None
                };
                return crate::rules::placement_name(card, space, choice, trash);
            }
        }
        format!("dune_native:action:{action}")
    }

    fn apply_action(&mut self, action: u32) -> Result<(), String> {
        let seat = self
            .state
            .current
            .ok_or_else(|| "no current seat at apply".to_string())?;
        crate::phases::apply_phase_action(&mut self.state, seat, action)?;
        crate::phases::advance(&mut self.state);
        Ok(())
    }

    fn returns(&self) -> Vec<f64> {
        if !self.state.terminal {
            return vec![0.0, 0.0];
        }
        let (a, b) = (self.state.players[0].vp, self.state.players[1].vp);
        match a.cmp(&b) {
            std::cmp::Ordering::Greater => vec![1.0, -1.0],
            std::cmp::Ordering::Less => vec![-1.0, 1.0],
            std::cmp::Ordering::Equal => vec![0.0, 0.0],
        }
    }

    fn scores(&self) -> Vec<f64> {
        vec![self.state.players[0].vp as f64, self.state.players[1].vp as f64]
    }

    fn table_result(&self) -> Option<(Vec<usize>, Vec<f64>)> {
        self.state.terminal.then(|| (
            self.state.winners.clone(),
            self.state.players.iter().map(|p| p.vp as f64).collect(),
        ))
    }

    fn observation_json(&self, seat: usize) -> String {
        crate::obs::observation_json(&self.state, seat)
    }

    /// A copy for `seat` with everything the seat cannot see re-randomised from `seed`,
    /// consistent with what it has seen (bridge parity: opponents hide hand + intrigue;
    /// deck identities and order are hidden from everyone; public zones stay).
    fn seat_view(&self, seat: usize, seed: u64) -> Self {
        let mut view = self.clone();
        view.state.rng = SplitMix64(seed ^ 0xA5A5_5A5A_0000_0000);
        let mut intrigue_counts = [0; 4];
        for (i, p) in view.state.players.iter_mut().enumerate() {
            if i == seat {
                let shown_cards = usize::from(view.state.poison_snooper == Some(seat));
                let hidden = p.deck.len().saturating_sub(shown_cards);
                sample_hidden_cards(&mut p.deck[..hidden], &mut view.state.rng);
                continue;
            }
            // Opponents keep the same number of cards in each public zone. Deal
            // replacements so the sampled opponents can play their remaining turn.
            let hand_count = p.hand.len();
            p.deck.append(&mut p.hand);
            sample_hidden_cards(&mut p.deck, &mut view.state.rng);
            p.hand = p.deck.split_off(p.deck.len() - hand_count);
            p.helena_reserved = None;
            intrigue_counts[i] = p.intrigue.len();
            view.state.intrigue_deck.append(&mut p.intrigue);
        }
        sample_hidden_cards(&mut view.state.imperium_deck, &mut view.state.rng);
        sample_hidden_cards(&mut view.state.intrigue_deck, &mut view.state.rng);
        for (p, count) in view.state.players.iter_mut().zip(intrigue_counts) {
            if count > 0 {
                let start = view.state.intrigue_deck.len() - count;
                p.intrigue = view.state.intrigue_deck.split_off(start);
            }
        }
        let tiers = crate::data::load().expect("game already loaded its data pack")
            .conflicts_by_tier().expect("game setup checked conflict definitions");
        view.state.conflicts = crate::rules::sample_conflict_deck(
            tiers, self.state.round, &self.state.revealed_conflicts,
            self.state.current_conflict.as_ref(), &mut view.state.rng,
        );
        crate::phases::resample_intrigue_queue(&mut view.state);
        view
    }

    fn game_info_json(&self) -> String {
        json!({
            "engine": "dune_native",
            "ruleset": "imperium (base, four seats)",
        })
        .to_string()
    }

    fn engine_state_json(&self) -> Option<String> {
        serde_json::to_string(&self.state).ok()
    }

    fn from_engine_state_json(text: &str) -> Option<Self> {
        serde_json::from_str(text).ok().map(|state| Self { state })
    }
}

fn sample_hidden_cards(cards: &mut [CardDef], rng: &mut SplitMix64) {
    // A seat-view seed must sample from the pool without depending on the true hidden order.
    cards.sort_unstable_by(|a, b| a.key.cmp(&b.key));
    rng.shuffle(cards);
}
