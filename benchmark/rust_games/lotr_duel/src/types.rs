//! Value types: skills, colors, races, chaining symbols, alliance-token triggers,
//! effects (queue entries), static effect specs and pending choices.

use serde::{Deserialize, Serialize};
use std::fmt;
use std::marker::PhantomData;

/// Serde helpers for const arrays larger than the 32-element cap of serde's derive
/// (`played`, `discard`, `Choice::options`). Serialized as sequences of exactly `N`
/// elements; deserialization fails on a different length.
pub mod serde_big {
    use super::*;
    use serde::{Deserializer, Serializer};

    pub fn serialize<T: Serialize, S: Serializer, const N: usize>(
        a: &[T; N],
        s: S,
    ) -> Result<S::Ok, S::Error> {
        s.collect_seq(a.iter())
    }

    pub fn deserialize<'de, T, D, const N: usize>(d: D) -> Result<[T; N], D::Error>
    where
        T: Deserialize<'de> + Default + Copy,
        D: Deserializer<'de>,
    {
        struct V<T, const N: usize>(PhantomData<T>);
        impl<'de, T: Deserialize<'de> + Default + Copy, const N: usize> serde::de::Visitor<'de>
            for V<T, N>
        {
            type Value = [T; N];
            fn expecting(&self, f: &mut fmt::Formatter) -> fmt::Result {
                write!(f, "an array of {N} elements")
            }
            fn visit_seq<A: serde::de::SeqAccess<'de>>(
                self,
                mut seq: A,
            ) -> Result<[T; N], A::Error> {
                let mut arr = [T::default(); N];
                for (i, slot) in arr.iter_mut().enumerate() {
                    *slot = seq
                        .next_element()?
                        .ok_or_else(|| serde::de::Error::invalid_length(i, &self))?;
                }
                Ok(arr)
            }
        }
        d.deserialize_seq(V(PhantomData))
    }
}

/// Seat 0: the Fellowship player (starts with the ring at the Shire end).
pub const FELLOWSHIP: u8 = 0;
/// Seat 1: the Sauron player (moves first).
pub const SAURON: u8 = 1;

/// Skill axes, in the fixed `[u8; 5]` order used everywhere (card costs, landmark costs,
/// skill-gain effects).
pub const SKILL_NAMES: [&str; 5] = ["Ruse", "Strength", "Courage", "Knowledge", "Leadership"];

/// Card colors (also alliance-token trigger ids `TRIG_CARD_*`).
pub const COLOR_GREEN: u8 = 0;
pub const COLOR_BLUE: u8 = 1;
pub const COLOR_YELLOW: u8 = 2;
pub const COLOR_GRAY: u8 = 3;
pub const COLOR_RED: u8 = 4;
pub const COLOR_PURPLE: u8 = 5;
pub const COLOR_NAMES: [&str; 6] = ["green", "blue", "yellow", "gray", "red", "purple"];

/// The six board races, each with a 3-token alliance stack (`stacks[race]`).
pub const RACE_ELVES: u8 = 0;
pub const RACE_HUMANS: u8 = 1;
pub const RACE_DWARVES: u8 = 2;
pub const RACE_WIZARDS: u8 = 3;
pub const RACE_HOBBITS: u8 = 4;
pub const RACE_ENTS: u8 = 5;
/// Pseudo-race of the Hobbits' "Eagles" token: it has no alliance stack (never triggers a
/// pair pick, never feeds the trio colors) but counts as a distinct supported race for
/// the six-race win.
pub const RACE_EAGLES: u8 = 6;
pub const RACE_NAMES: [&str; 6] = ["Elves", "Humans", "Dwarves", "Wizards", "Hobbits", "Ents"];

/// Chaining symbols (ids 0..=16), in spec order.
pub const CHAIN_HARP: u8 = 0;
pub const CHAIN_ANVIL: u8 = 1;
pub const CHAIN_POT: u8 = 2;
pub const CHAIN_HORSESHOE: u8 = 3;
pub const CHAIN_FISH: u8 = 4;
pub const CHAIN_BACKPACK: u8 = 5;
pub const CHAIN_HORSE: u8 = 6;
pub const CHAIN_ACORN: u8 = 7;
pub const CHAIN_SCROLL: u8 = 8;
pub const CHAIN_FIRE: u8 = 9;
pub const CHAIN_BEDROLL: u8 = 10;
pub const CHAIN_ARROW: u8 = 11;
pub const CHAIN_HELMET: u8 = 12;
pub const CHAIN_KNIFE: u8 = 13;
pub const CHAIN_ARMOR: u8 = 14;
pub const CHAIN_AXE: u8 = 15;
pub const CHAIN_TREASURE_CASKET: u8 = 16;
pub const CHAIN_NAMES: [&str; 17] = [
    "HARP",
    "ANVIL",
    "POT",
    "HORSESHOE",
    "FISH",
    "BACKPACK",
    "HORSE",
    "ACORN",
    "SCROLL",
    "FIRE",
    "BEDROLL",
    "ARROW",
    "HELMET",
    "KNIFE",
    "ARMOR",
    "AXE",
    "TREASURE_CASKET",
];

/// Alliance-token attributes (permanent while the token is owned).
pub const ATTR_PLACE_ANYWHERE_RED: u8 = 0;
pub const ATTR_BENEFIT_ANY_SKILL: u8 = 1;
pub const ATTR_PLACE_EXTRA_UNIT_RED: u8 = 2;
pub const ATTR_IGNORE_LANDMARK_COST: u8 = 3;

/// Alliance-token event triggers. `TRIG_CARD_GREEN..TRIG_CARD_PURPLE` line up with
/// `COLOR_*` (a `CHAPTER_CARD_<COLOR>_USED` trigger).
pub const TRIG_CARD_GREEN: u8 = 0;
pub const TRIG_CARD_BLUE: u8 = 1;
pub const TRIG_CARD_YELLOW: u8 = 2;
pub const TRIG_CARD_GRAY: u8 = 3;
pub const TRIG_CARD_RED: u8 = 4;
pub const TRIG_CARD_PURPLE: u8 = 5;
pub const TRIG_CARD_DISCARD: u8 = 6;
pub const TRIG_LANDMARK: u8 = 7;
pub const TRIG_CHAINING: u8 = 8;
pub const TRIG_NAMES: [&str; 9] = [
    "CHAPTER_CARD_GREEN_USED",
    "CHAPTER_CARD_BLUE_USED",
    "CHAPTER_CARD_YELLOW_USED",
    "CHAPTER_CARD_GRAY_USED",
    "CHAPTER_CARD_RED_USED",
    "CHAPTER_CARD_PURPLE_USED",
    "CHAPTER_CARD_DISCARDED",
    "LANDMARK_TILE_USED",
    "CHAINING_SYMBOL_USED",
];

pub const REGION_COUNT: usize = 7;
pub const SLOT_COUNT: usize = 20;
/// Ring-track goal per side: the 14th step ends the game.
pub const RING_GOAL: u8 = 14;
/// Unit supply per side (units on board can never exceed this).
pub const UNIT_SUPPLY: u8 = 15;
/// Hard cap on coins on the map (both players combined).
pub const MAP_COIN_CAP: u8 = 30;
/// `forts[region]` value for "no fortress".
pub const NO_FORT: u8 = 2;
/// Sentinel option payload: the trailing skip option of an optional choice.
pub const SKIP: u8 = 255;
/// Sentinel in `stacks[race]`: no token at this position (stacks compact from index 0).
pub const NO_TOKEN: u8 = 255;

/// A runtime queue entry; mirrors the reference engine's effect list. Skill gains are
/// static (derived from played cards) and are never queued.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub enum Effect {
    /// `GetCoinsFromReserve`: gain coins (capped by the 30-coin map limit).
    Coins(u8),
    /// `TakeEnemyCoins`: the opponent loses coins (clamped at 0).
    TakeEnemyCoins(u8),
    /// `TakeAnotherTurn`: mark "extra" — the same seat plays the next root action.
    TakeAnotherTurn,
    /// `MoveOnTheRingQuestTrack`: advance this side's ring counter; 14 wins.
    RingMove(u8),
    /// `AddSupportOfARace`: gain support of a race (id 0..=5, or `RACE_EAGLES`).
    AddRace(u8),
    /// `PickAlliance`: reveal the top `count` tokens of each listed race and take one.
    /// `races` holds `(race, count)` pairs; forced (not skippable).
    PickAlliance { races: [(u8, u8); 3], len: u8 },
    /// `RevealAllianceTokensAndChooseSome` (Grey Havens): choose a race (skippable),
    /// then take one of its top 2 revealed tokens.
    RevealTokens,
    /// `PlaceUnitsOnCentralBoard`: place `n` units in one region of `mask`; `split`
    /// places them one at a time, region free each time.
    PlaceUnits { n: u8, split: bool, mask: u8 },
    /// `MoveUnitsOnCentralBoard`: move 1 unit to a neighboring region, `remaining` times.
    MoveUnits(u8),
    /// `TakeEnemyUnitFromCentralBoard`: remove 1 enemy unit, `remaining` times.
    TakeEnemyUnits(u8),
    /// `RemoveEnemyFortress`: remove one enemy fortress.
    RemoveEnemyFortress,
    /// `DiscardEnemyGrayCard`: move one opponent played gray card to the discard.
    DiscardEnemyGray,
    /// `PlayDiscardedChapterCard`: play one card from the discard for free.
    RecoverPlay,
    /// `MultiChoice` (Ents): choose `left` times among remove-enemy-unit / enemy-coin /
    /// move-unit.
    Maneuver { left: u8 },
}

/// A static effect as printed on a card, landmark tile or alliance token. `Skill` only
/// exists here (skills are permanent, derived from played cards, never queued);
/// `None` pads the fixed-size effect arrays.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub enum EffectSpec {
    /// `GainSkill`: permanent skill points; `optional` sets are a flexible choice.
    Skill { skills: [u8; 5], optional: bool },
    Coins(u8),
    TakeEnemyCoins(u8),
    TakeAnotherTurn,
    RingMove(u8),
    AddRace(u8),
    RevealTokens,
    PlaceUnits { n: u8, split: bool, mask: u8 },
    MoveUnits(u8),
    TakeEnemyUnits(u8),
    RemoveEnemyFortress,
    DiscardEnemyGray,
    RecoverPlay,
    Maneuver { left: u8 },
    /// Array padding; never counted by `effects_len`.
    None,
}

impl EffectSpec {
    /// The queue entry this static effect becomes when played (skill gains are static).
    pub fn to_effect(&self) -> Option<Effect> {
        match *self {
            EffectSpec::Skill { .. } | EffectSpec::None => None,
            EffectSpec::Coins(n) => Some(Effect::Coins(n)),
            EffectSpec::TakeEnemyCoins(n) => Some(Effect::TakeEnemyCoins(n)),
            EffectSpec::TakeAnotherTurn => Some(Effect::TakeAnotherTurn),
            EffectSpec::RingMove(n) => Some(Effect::RingMove(n)),
            EffectSpec::AddRace(r) => Some(Effect::AddRace(r)),
            EffectSpec::RevealTokens => Some(Effect::RevealTokens),
            EffectSpec::PlaceUnits { n, split, mask } => Some(Effect::PlaceUnits { n, split, mask }),
            EffectSpec::MoveUnits(k) => Some(Effect::MoveUnits(k)),
            EffectSpec::TakeEnemyUnits(k) => Some(Effect::TakeEnemyUnits(k)),
            EffectSpec::RemoveEnemyFortress => Some(Effect::RemoveEnemyFortress),
            EffectSpec::DiscardEnemyGray => Some(Effect::DiscardEnemyGray),
            EffectSpec::RecoverPlay => Some(Effect::RecoverPlay),
            EffectSpec::Maneuver { left } => Some(Effect::Maneuver { left }),
        }
    }

    /// Human-readable description (observation/game-info strings).
    pub fn describe(&self) -> String {
        match *self {
            EffectSpec::Skill { skills, optional } => {
                let names: Vec<String> = (0..5)
                    .filter(|&k| skills[k] > 0)
                    .map(|k| format!("{} {}", SKILL_NAMES[k], skills[k]))
                    .collect();
                if optional {
                    format!("optional skill: {} (one of)", names.join(" or "))
                } else {
                    format!("skill: {}", names.join(", "))
                }
            }
            EffectSpec::Coins(n) => format!("gain {n} coin(s)"),
            EffectSpec::TakeEnemyCoins(n) => format!("opponent loses {n} coin(s)"),
            EffectSpec::TakeAnotherTurn => "take another turn".to_string(),
            EffectSpec::RingMove(n) => format!("advance {n} step(s) on the ring track"),
            EffectSpec::AddRace(r) => format!(
                "gain support of {}",
                if r == RACE_EAGLES { "Eagles" } else { RACE_NAMES[r as usize] }
            ),
            EffectSpec::RevealTokens => {
                "reveal 2 alliance tokens of a chosen race and take 1".to_string()
            }
            EffectSpec::PlaceUnits { n, mask, split } => {
                let regions = region_names(mask);
                if split {
                    format!("place {n} units, one at a time, in any of {regions}")
                } else {
                    format!("place {n} unit(s) in {regions}")
                }
            }
            EffectSpec::MoveUnits(k) => {
                format!("move {k} unit(s) to neighboring regions")
            }
            EffectSpec::TakeEnemyUnits(k) => format!("remove {k} enemy unit(s)"),
            EffectSpec::RemoveEnemyFortress => "remove an enemy fortress".to_string(),
            EffectSpec::DiscardEnemyGray => "discard an opponent's gray card".to_string(),
            EffectSpec::RecoverPlay => "play a card from the discard for free".to_string(),
            EffectSpec::Maneuver { left } => format!(
                "maneuver {left} time(s): remove an enemy unit, opponent loses 1 coin, or move 1 unit"
            ),
            EffectSpec::None => "nothing".to_string(),
        }
    }
}

impl Effect {
    pub fn describe(&self) -> String {
        match *self {
            Effect::Coins(n) => format!("gain {n} coin(s)"),
            Effect::TakeEnemyCoins(n) => format!("opponent loses {n} coin(s)"),
            Effect::TakeAnotherTurn => "take another turn".to_string(),
            Effect::RingMove(n) => format!("advance {n} step(s) on the ring track"),
            Effect::AddRace(r) => format!(
                "gain support of {}",
                if r == RACE_EAGLES { "Eagles" } else { RACE_NAMES[r as usize] }
            ),
            Effect::PickAlliance { races, len } => {
                let parts: Vec<String> = races[..len as usize]
                    .iter()
                    .map(|&(r, c)| format!("{}x{c}", RACE_NAMES[r as usize]))
                    .collect();
                format!("pick an alliance token (reveal {})", parts.join(", "))
            }
            Effect::RevealTokens => {
                "reveal 2 alliance tokens of a chosen race and take 1".to_string()
            }
            Effect::PlaceUnits { n, mask, split } => EffectSpec::PlaceUnits { n, split, mask }.describe(),
            Effect::MoveUnits(k) => EffectSpec::MoveUnits(k).describe(),
            Effect::TakeEnemyUnits(k) => EffectSpec::TakeEnemyUnits(k).describe(),
            Effect::RemoveEnemyFortress => "remove an enemy fortress".to_string(),
            Effect::DiscardEnemyGray => "discard an opponent's gray card".to_string(),
            Effect::RecoverPlay => "play a card from the discard for free".to_string(),
            Effect::Maneuver { left } => EffectSpec::Maneuver { left }.describe(),
        }
    }
}

/// Comma-separated region names for a region bitmask.
pub fn region_names(mask: u8) -> String {
    let names: Vec<&str> = (0..7)
        .filter(|r| mask & (1 << r) != 0)
        .map(|r| crate::data::REGION_NAMES[r])
        .collect();
    names.join(", ")
}

/// The kind of a pending choice; the payload of option `k` is `options[k]`.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub enum ChoiceKind {
    /// Take one revealed alliance token (payload = token id `race*3 + idx`).
    Token,
    /// Grey Havens: pick the race to reveal from (payload = race id).
    RaceReveal,
    /// Place units (payload = region).
    Place,
    /// Move a unit (payload = `from * 8 + to`).
    Move,
    /// Remove an enemy unit (payload = region).
    RemoveUnit,
    /// Remove an enemy fortress (payload = region).
    RemoveFort,
    /// Discard an opponent gray card (payload = index in the opponent's played list).
    DiscardGray,
    /// Play a discard card for free (payload = index into the discard).
    Recover,
    /// Ents maneuver (payload = 0..2 sub-action).
    Maneuver,
    /// The end-of-turn extra-turn decision (payload 0 = take, 1 = decline).
    ExtraTurn,
}

impl ChoiceKind {
    pub fn name(&self) -> &'static str {
        match self {
            ChoiceKind::Token => "token",
            ChoiceKind::RaceReveal => "race_reveal",
            ChoiceKind::Place => "place",
            ChoiceKind::Move => "move",
            ChoiceKind::RemoveUnit => "remove_unit",
            ChoiceKind::RemoveFort => "remove_fort",
            ChoiceKind::DiscardGray => "discard_gray",
            ChoiceKind::Recover => "recover",
            ChoiceKind::Maneuver => "maneuver",
            ChoiceKind::ExtraTurn => "extra_turn",
        }
    }
}

/// A pending player choice; the effect queue is paused while it exists. The choice itself
/// is public state (both seats can see that one is pending and of what kind); the option
/// payloads are indices/regions/token ids of revealed information.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct Choice {
    pub kind: ChoiceKind,
    /// `RaceReveal`: how many tokens the chosen race reveals (2 for Grey Havens).
    pub reveal: u8,
    /// `Place`: units to place this step; `Move`/`RemoveUnit`/`Maneuver`: steps left
    /// including this one.
    pub n: u8,
    /// `Place`: one unit at a time, region free each time.
    pub split: bool,
    /// `Place`: possible regions as a bitmask.
    pub mask: u8,
    /// True when a trailing skip option is appended.
    pub optional: bool,
    /// Option payloads; `SKIP` (255) marks the trailing skip option.
    #[serde(with = "serde_big")]
    pub options: [u8; 80],
    pub options_len: u8,
}

/// Why the game ended. `winner` is the seat number, or -1 for the chapter-3 draw.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct Victory {
    pub reason: u8,
    pub winner: i8,
}

/// The Fellowship's ring reached Mount Doom (step 14).
pub const WIN_RING_DESTROYED: u8 = 0;
/// Sauron's ring counter reached 14 (the Nazgul catch the ring-bearer).
pub const WIN_RING_CAUGHT: u8 = 1;
/// Six distinct supported races (Eagles counts).
pub const WIN_SIX_RACES: u8 = 2;
/// Presence in all seven regions (units or fortress).
pub const WIN_SEVEN_REGIONS: u8 = 3;
/// Chapter 3 exhausted: most regions present wins, an exact tie is a shared draw.
pub const WIN_CH3_FALLBACK: u8 = 4;

pub fn reason_str(reason: u8) -> &'static str {
    match reason {
        WIN_RING_DESTROYED => "ring_destroyed",
        WIN_RING_CAUGHT => "ring_caught",
        WIN_SIX_RACES => "six_races",
        WIN_SEVEN_REGIONS => "seven_regions",
        WIN_CH3_FALLBACK => "chapter3_fallback",
        _ => "unknown",
    }
}
