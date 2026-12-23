//! Game state. The sweep corpus (`data/oracle_sweep/games*/`) is the ground truth for every
//! transition; this module holds the native state that the rules rewrite under `apply`.

use benchgame::SplitMix64;
use serde::{Deserialize, Serialize};

use crate::types::{AgentsState, CardDef, ConflictDef, Phase, RevealState, ReservePile, VpSources};

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct PlayerState {
    pub leader: Option<String>,
    pub resources: crate::types::Resources,
    pub troops: crate::types::Troops,
    pub influence: std::collections::BTreeMap<String, u32>,
    pub alliances: std::collections::BTreeMap<String, bool>,
    pub vp: u32,
    pub vp_sources: VpSources,
    pub agents: AgentsState,
    /// Set when this seat has revealed in the current round.
    pub revealed_round: bool,
    pub reveal: RevealState,
    /// Cards revealed this round (the engine's `reveal` key list on players).
    pub reveal_cards: Vec<CardDef>,
    pub hand: Vec<CardDef>,
    pub deck: Vec<CardDef>,
    pub played: Vec<CardDef>,
    pub discard: Vec<CardDef>,
    pub intrigue: Vec<CardDef>,
    pub helena_reserved: Option<CardDef>,
    pub trashed: Vec<CardDef>,
}

impl PlayerState {
    /// Combat strength: 2 per troop in the conflict plus 1 per sword; nothing without a troop there.
    pub fn combat_strength(&self) -> u32 {
        match self.troops.conflict {
            0 => 0,
            troops => 2 * troops + self.reveal.swords,
        }
    }
}

impl PlayerState {
    /// The engine's `trashed` zone (cards removed from the deck entirely).
    pub fn trash_zone(&self) -> Vec<CardDef> {
        self.trashed.clone()
    }
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct DuneState {
    #[serde(with = "RngState")]
    pub rng: SplitMix64,
    pub round: u32,
    pub phase: Phase,
    /// The round's starting seat; rotates +1 each round.
    pub first_player: usize,
    pub current: Option<usize>,
    pub terminal: bool,
    pub winners: Vec<usize>,
    pub players: [PlayerState; 4],
    pub spaces: Vec<crate::types::SpaceDef>,
    /// Occupancy per space key: seats with an agent placed there this round.
    pub occupied: std::collections::BTreeMap<String, Vec<usize>>,
    pub imperium_deck: Vec<CardDef>,
    pub imperium_row: Vec<CardDef>,
    pub imperium_discard: Vec<CardDef>,
    pub intrigue_deck: Vec<CardDef>,
    /// Intrigue cards played publicly across the game, in play order.
    pub spent_intrigues: Vec<String>,
    pub conflicts: Vec<ConflictDef>,
    pub current_conflict: Option<ConflictDef>,
    /// Conflict cards shown in earlier rounds, in reveal order.
    pub revealed_conflicts: Vec<String>,
    pub reserves: Vec<ReservePile>,
    /// Seat committed to drawing or trashing its revealed top card.
    pub poison_snooper: Option<usize>,
    // ---- Native turn machinery (not oracle-visible) ----
    /// Seats that still owe a decision in the combat_intrigue phase, in rotation order.
    pub combat_queue: Vec<usize>,
    /// Winners owing a conflict_reward choice, in rank order.
    pub reward_queue: Vec<(usize, usize)>,
    /// Seats that may still play a combat-win intrigue, in rotation order.
    pub win_queue: Vec<usize>,
    /// Seats that still owe an endgame_intrigue decision, in rotation order.
    pub endgame_queue: Vec<usize>,
    /// The seat whose agent-phase turn is open, and whether it placed this turn.
    pub turn_seat: usize,
    pub turn_placed: bool,
    /// Influence gained by a single agent placement (baron passive tracking).
    pub baron_factions: Option<(String, String)>,
    pub baron_triggered: bool,
    /// Pending next-agent bypass (seat, 1=city/landsraad | 2=faction) from a plot intrigue.
    pub pending_bypass: Option<(usize, u8)>,
    /// Set once the round's combat-win intrigue queue has been built (one-shot phase).
    pub win_processed: bool,
}

#[derive(Serialize, Deserialize)]
#[serde(remote = "SplitMix64")]
struct RngState(u64);

impl PlayerState {
    pub fn vp_source_mut(&mut self, key: &str) -> Option<&mut u32> {
        let s = &mut self.vp_sources;
        match key {
            "alliance" => Some(&mut s.alliance),
            "card_acquisition" => Some(&mut s.card_acquisition),
            "combat" => Some(&mut s.combat),
            "combat_influence" => Some(&mut s.combat_influence),
            "faction_space" => Some(&mut s.faction_space),
            "intrigue" => Some(&mut s.intrigue),
            "leader" => Some(&mut s.leader),
            "spice_must_flow" => Some(&mut s.spice_must_flow),
            "starting" => Some(&mut s.starting),
            _ => None,
        }
    }

    /// Persuasion the seat would score by revealing its current hand.
    pub fn preview_persuasion(&self) -> u32 {
        self.hand.iter().map(|c| c.reveal_persuasion).sum()
    }
}

impl DuneState {
    pub fn new(seed: u64) -> Result<Self, String> {
        let data = crate::data::load().ok_or("dune_native: invalid embedded rules data")?;
        crate::rules::setup(seed, data)
    }

    pub fn seat_rotation(&self) -> Vec<usize> {
        (0..4).map(|i| (self.first_player + i) % 4).collect()
    }
}
