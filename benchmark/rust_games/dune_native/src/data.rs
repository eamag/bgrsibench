//! Loader for the oracle data pack (`data/oracle_sweep/static_data.json`), produced by
//! `tools/sweep_oracle.cjs` from the pinned engine. The pack is embedded in the build and checked
//! by tests so the referee and the bot sandbox use the same rules data.

use std::collections::{BTreeMap, BTreeSet};
use std::sync::OnceLock;

use serde::Deserialize;

use crate::types::{CardDef, ConflictDef, ConflictRank, Reward, SpaceDef};

#[derive(Debug, Default, Deserialize)]
#[serde(default)]
pub struct StaticData {
    /// Raw `boardSpaces` objects from an oracle state (22 expected; base costs, variants noted).
    #[serde(rename = "boardSpaces")]
    pub board_spaces: Vec<RawSpace>,
    /// Raw `reserves` entry list (starter card definitions in play order slots).
    pub reserves: Vec<serde_json::Value>,
    /// Starter imperium deck per player: {key, count} (identical multiset for all seats; sweep-verified).
    #[serde(rename = "starterDeckComposition")]
    pub starter_deck: Vec<RawCount>,
    /// All 67 Imperium cards before dealing the starting row.
    #[serde(rename = "imperiumFullSetComposition")]
    pub imperium_deck: Vec<RawCount>,
    #[serde(rename = "cardCatalogue")]
    card_catalogue: RawCatalogue,
    /// The intrigue deck composition as observed ({key, count}); exact duplicates tracked by a red gate.
    #[serde(rename = "intrigueDeckComposition")]
    pub intrigue_deck: Vec<RawCount>,
    /// All 18 conflicts by key.
    pub conflicts: std::collections::BTreeMap<String, RawConflict>,
    /// Leader keys with passive/signet text (upcoming leader-setup slice).
    pub leaders: std::collections::BTreeMap<String, serde_json::Value>,
    /// Leader-driven setup deviations observed across the sweep ({player, leader, zoneKeyCounts}).
    #[serde(rename = "starterDeckAnnotatedExceptions")]
    pub starter_exceptions: Vec<serde_json::Value>,
}

#[derive(Debug, Deserialize)]
pub struct RawCount {
    pub key: String,
    pub count: u32,
}

#[derive(Debug, Default, Deserialize)]
struct RawCatalogue {
    imperium: BTreeMap<String, RawCard>,
}

// The pinned pack supplies every field below. CardDef also represents incomplete
// runtime observations, so its permissive defaults are unsuitable for setup input.
#[derive(Debug, Deserialize)]
#[serde(rename_all = "camelCase")]
struct RawCard {
    key: String,
    name: String,
    acquire_cost: u32,
    agent_icons: Vec<String>,
    agent_rewards: RawAgentReward,
    reveal_rewards: RawCardReward,
    reveal_persuasion: u32,
    reveal_swords: u32,
    faction: Option<String>,
}

#[derive(Debug, Deserialize)]
struct RawAgentReward {
    cards: u32,
    #[serde(flatten)]
    resources: RawCardReward,
}

#[derive(Debug, Deserialize)]
struct RawCardReward {
    solari: u32,
    spice: u32,
    water: u32,
    troops: u32,
}

impl RawCardReward {
    fn reward(&self, cards: u32) -> Reward {
        Reward {
            cards,
            solari: self.solari,
            spice: self.spice,
            water: self.water,
            troops: self.troops,
        }
    }
}

impl From<&RawCard> for CardDef {
    fn from(card: &RawCard) -> Self {
        Self {
            key: card.key.clone(),
            name: card.name.clone(),
            acquire_cost: card.acquire_cost,
            agent_icons: card.agent_icons.clone(),
            agent_rewards: card
                .agent_rewards
                .resources
                .reward(card.agent_rewards.cards),
            reveal_rewards: card.reveal_rewards.reward(0),
            reveal_persuasion: card.reveal_persuasion,
            reveal_swords: card.reveal_swords,
            faction: card.faction.clone(),
        }
    }
}

#[derive(Debug, Deserialize)]
pub struct RawSpace {
    pub key: String,
    #[serde(default)]
    pub name: String,
    #[serde(default)]
    pub icon: String,
    #[serde(default)]
    pub faction: Option<String>,
    #[serde(default)]
    pub combat: bool,
    #[serde(default)]
    pub rewards: serde_json::Value,
    pub cost: serde_json::Value,
    #[serde(default)]
    pub maker_bonus: u64,
}

#[derive(Debug, Deserialize)]
pub struct RawConflict {
    pub key: String,
    pub name: String,
    pub tier: usize,
    pub rewards: Vec<ConflictRank>,
}

/// Parse and cache the embedded static data pack.
pub fn load() -> Option<&'static StaticData> {
    static PACK: OnceLock<Option<StaticData>> = OnceLock::new();
    PACK.get_or_init(|| {
        serde_json::from_str(include_str!("../data/oracle_sweep/static_data.json")).ok()
    }).as_ref()
}

impl StaticData {
    pub fn starting_card_decks(&self) -> Result<(Vec<CardDef>, Vec<CardDef>), String> {
        // The sweep catalogue covers the market only. These seven definitions
        // come from the starter zones of games_raw/seed_{7,42}_initial.json.
        static STARTERS: OnceLock<Result<Vec<RawCard>, serde_json::Error>> = OnceLock::new();
        let starter_cards = STARTERS
            .get_or_init(|| {
                serde_json::from_str(include_str!(
                    "../data/oracle_sweep/starter_card_definitions.json"
                ))
            })
            .as_ref()
            .map_err(|e| format!("invalid starter card definitions: {e}"))?;
        let starters = Self::defined_deck(
            "starter",
            &self.starter_deck,
            starter_cards.iter().map(|card| (card.key.as_str(), card)),
            7,
            10,
        )?;
        let market = Self::defined_deck(
            "Imperium",
            &self.imperium_deck,
            self.card_catalogue
                .imperium
                .iter()
                .map(|(key, card)| (key.as_str(), card)),
            43,
            67,
        )?;
        Ok((starters, market))
    }

    fn defined_deck<'a>(
        label: &str,
        counts: &[RawCount],
        cards: impl Iterator<Item = (&'a str, &'a RawCard)>,
        unique: usize,
        total: usize,
    ) -> Result<Vec<CardDef>, String> {
        let definitions = cards.collect::<BTreeMap<_, _>>();
        if definitions.len() != unique || counts.len() != unique {
            return Err(format!(
                "{label} deck requires {unique} unique card definitions and counts"
            ));
        }
        let sum: u64 = counts.iter().map(|entry| u64::from(entry.count)).sum();
        if sum != total as u64 {
            return Err(format!("{label} deck requires {total} cards, got {sum}"));
        }

        let mut deck = Vec::with_capacity(total);
        let mut seen = BTreeSet::new();
        for entry in counts {
            if entry.count == 0 || !seen.insert(entry.key.as_str()) {
                return Err(format!(
                    "{label} deck has an invalid count entry for {}",
                    entry.key
                ));
            }
            let card = definitions
                .get(entry.key.as_str())
                .filter(|card| card.key == entry.key && !card.name.trim().is_empty())
                .ok_or_else(|| format!("{label} deck has no valid definition for {}", entry.key))?;
            deck.extend(std::iter::repeat(CardDef::from(*card)).take(entry.count as usize));
        }
        Ok(deck)
    }

    pub fn space_defs(&self) -> Vec<SpaceDef> {
        self.board_spaces
            .iter()
            .map(|s| SpaceDef {
                key: s.key.clone(),
                name: s.name.clone(),
                icon: s.icon.clone(),
                faction: s.faction.clone(),
                combat: s.combat,
                rewards: serde_json::from_value(s.rewards.clone()).unwrap_or_default(),
                cost: serde_json::from_value(s.cost.clone()).unwrap_or_default(),
                maker_bonus: s.maker_bonus,
            })
            .collect()
    }

    pub fn conflicts_by_tier(&self) -> Result<[Vec<ConflictDef>; 3], String> {
        let mut tiers = [Vec::new(), Vec::new(), Vec::new()];
        for (key, card) in &self.conflicts {
            let tier = (1..=3)
                .contains(&card.tier)
                .then(|| &mut tiers[card.tier - 1])
                .ok_or_else(|| format!("invalid tier {} for conflict {key}", card.tier))?;
            if key != &card.key
                || card.name.trim().is_empty()
                || !card.rewards.iter().map(|reward| reward.rank).eq(1..=3)
            {
                return Err(format!("invalid conflict definition for {key}"));
            }
            tier.push(ConflictDef {
                key: key.clone(),
                name: card.name.clone(),
                rewards: card.rewards.clone(),
            });
        }
        let counts = tiers.each_ref().map(Vec::len);
        if counts != [4, 10, 4] {
            return Err(format!("expected 4, 10, and 4 conflicts by tier, got {counts:?}"));
        }
        Ok(tiers)
    }

    /// The three reserve piles (foldspace 6, arrakis_liaison 8, the_spice_must_flow 10),
    /// with full card definitions from the pack's `reserves` field.
    pub fn reserve_piles(&self) -> Option<Vec<crate::types::ReservePile>> {
        let piles: Vec<crate::types::ReservePile> = self
            .reserves
            .iter()
            .map(|r| serde_json::from_value::<crate::types::ReservePile>(r.clone()).ok())
            .collect::<Option<Vec<_>>>()?;
        if piles.len() != 3 {
            return None;
        }
        Some(piles)
    }

    pub fn starter_keys(&self) -> Vec<String> {
        self.starter_deck
            .iter()
            .flat_map(|RawCount { key, count }| {
                std::iter::repeat(key.clone()).take(*count as usize)
            })
            .collect()
    }
}
