//! Core domain types for the native engine. Shape mirrors the pinned engine's raw-state JSON so
//! fixtures, observations and the adapter speak one schema (serde names follow the oracle exactly).

use serde::{Deserialize, Serialize};

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, Serialize, Deserialize)]
pub struct Resources {
    #[serde(default)]
    pub solari: u32,
    #[serde(default)]
    pub spice: u32,
    #[serde(default)]
    pub water: u32,
    #[serde(default)]
    pub intrigue: u32,
}

/// The engine's troop model: bench (`garrison`), committed to the round's conflict (`conflict`),
/// combat strength (`strength`) and troop supply pool (`supply`).
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, Serialize, Deserialize)]
pub struct Troops {
    #[serde(default)]
    pub conflict: u32,
    #[serde(default)]
    pub garrison: u32,
    #[serde(default)]
    pub strength: u32,
    #[serde(default)]
    pub supply: u32,
}

/// Any reward vector the engine grants: `cards`/`troops`/`intrigue` are counts; the rest are points.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, Serialize, Deserialize)]
pub struct Reward {
    #[serde(default)]
    pub solari: u32,
    #[serde(default)]
    pub spice: u32,
    #[serde(default)]
    pub water: u32,
    #[serde(default)]
    pub cards: u32,
    #[serde(default)]
    pub troops: u32,
}

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, Serialize, Deserialize)]
pub struct Cost {
    #[serde(default)]
    pub solari: u32,
    #[serde(default)]
    pub spice: u32,
    #[serde(default)]
    pub water: u32,
}

/// A card definition, matching the engine's inline card objects (`reserves`, `deck`, `hand`, row).
#[derive(Clone, Debug, Default, PartialEq, Serialize, Deserialize)]
pub struct CardDef {
    pub key: String,
    #[serde(default)]
    pub name: String,
    #[serde(default, rename = "acquireCost")]
    pub acquire_cost: u32,
    #[serde(default, rename = "agentIcons")]
    pub agent_icons: Vec<String>,
    #[serde(default, rename = "agentRewards")]
    pub agent_rewards: Reward,
    #[serde(default, rename = "revealRewards")]
    pub reveal_rewards: Reward,
    #[serde(default, rename = "revealPersuasion")]
    pub reveal_persuasion: u32,
    #[serde(default, rename = "revealSwords")]
    pub reveal_swords: u32,
    #[serde(default)]
    pub faction: Option<String>,
}

/// One of the 22 board spaces (raw `boardSpaces` entries in fixture states).
#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct SpaceDef {
    pub key: String,
    pub name: String,
    #[serde(default)]
    pub icon: String,
    #[serde(default)]
    pub faction: Option<String>,
    #[serde(default)]
    pub combat: bool,
    #[serde(default)]
    pub rewards: Reward,
    pub cost: Cost,
    #[serde(default, rename = "makerBonus")]
    pub maker_bonus: u64,
}

/// One rank's rewards on a conflict card (`conflict.rewards[]`).
#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct ConflictRank {
    pub rank: u32,
    #[serde(default)]
    pub vp: u32,
    #[serde(default)]
    pub solari: u32,
    #[serde(default)]
    pub spice: u32,
    #[serde(default)]
    pub water: u32,
    #[serde(default)]
    pub troops: u32,
    #[serde(default)]
    pub intrigue: u32,
    #[serde(default, rename = "factionInfluenceAmount")]
    pub faction_influence_amount: u32,
    #[serde(default, rename = "choiceChoose")]
    pub choice_choose: u32,
    #[serde(default, rename = "choiceOptionCount")]
    pub choice_option_count: u32,
    #[serde(default, rename = "choiceText")]
    pub choice_text: String,
    #[serde(default, rename = "factionChoices")]
    pub faction_choices: u32,
    #[serde(default, rename = "trashCards")]
    pub trash_cards: u32,
    #[serde(default, rename = "mentatNextRound")]
    pub mentat_next_round: bool,
    #[serde(default)]
    pub text: String,
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct ConflictDef {
    pub key: String,
    pub name: String,
    /// Ordered by rank (rank 1 = first place at this conflict's top tier ... see oracle data).
    pub rewards: Vec<ConflictRank>,
}

/// The engine's phase strings, exactly as the oracle emits them.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Phase {
    Agent,
    /// Reveal effects fire inside the agent phase; the oracle reports `agent` while they resolve.
    Acquire,
    CombatIntrigue,
    ConflictReward,
    CombatWinIntrigue,
    EndgameIntrigue,
    LeaderSetup,
    #[serde(other)]
    Unknown,
}

/// The oracle's `reveal` struct on each player.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, Serialize, Deserialize)]
pub struct RevealState {
    #[serde(default)]
    pub done: bool,
    #[serde(default)]
    pub persuasion: u32,
    /// `null` when the seat is not the actor / has revealed; `Some` = preview if revealed now.
    #[serde(default)]
    pub preview_persuasion: Option<u32>,
    #[serde(default, rename = "remainingPersuasion")]
    pub remaining_persuasion: u32,
    #[serde(default)]
    pub swords: u32,
    /// Recruitment Mission was played: this round's purchases may go on top of the deck.
    #[serde(default, rename = "topDeck", skip_serializing_if = "std::ops::Not::not")]
    pub top_deck: bool,
}

/// The oracle's `agents` struct on each player (base max 2).
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, Serialize, Deserialize)]
pub struct AgentsState {
    #[serde(default, rename = "highCouncil")]
    pub high_council: bool,
    #[serde(default)]
    pub max: u32,
    #[serde(default)]
    pub placed: u32,
    #[serde(default, rename = "swordmaster")]
    pub swordmaster: bool,
    #[serde(default, rename = "temporaryMentat")]
    pub temporary_mentat: bool,
}

/// Per-source VP accounting, mirroring the oracle's `vpSources`.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, Serialize, Deserialize)]
pub struct VpSources {
    #[serde(default)]
    pub alliance: u32,
    #[serde(default, rename = "card_acquisition")]
    pub card_acquisition: u32,
    #[serde(default)]
    pub combat: u32,
    #[serde(default, rename = "combat_influence")]
    pub combat_influence: u32,
    #[serde(default, rename = "faction_space")]
    pub faction_space: u32,
    #[serde(default)]
    pub intrigue: u32,
    #[serde(default)]
    pub leader: u32,
    #[serde(default, rename = "spice_must_flow")]
    pub spice_must_flow: u32,
    #[serde(default)]
    pub starting: u32,
}

/// What a legal action looks like, per the oracle's `legalActions` entries.
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct ActionInfo {
    pub id: u32,
    pub kind: String,
    pub action_string: String,
    #[serde(default)]
    pub card_key: Option<String>,
    #[serde(default)]
    pub space_key: Option<String>,
    /// "water,spice,solari" in engine action strings.
    #[serde(default)]
    pub cost: Option<String>,
    #[serde(default)]
    pub troops: u32,
    #[serde(default)]
    pub label: String,
    #[serde(default)]
    pub detail: String,
}

/// One reserve pile: a card definition and the remaining copies.
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct ReservePile {
    pub card: CardDef,
    pub count: u32,
}
