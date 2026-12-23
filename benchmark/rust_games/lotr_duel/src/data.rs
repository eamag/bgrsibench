//! Static data transcribed from `playtest_data/board.json` and
//! `playtest_data/chapter-cards.json` (see the crate docs). Card ids are compact `u8`
//! in chapter-cards.json order: ch1-01..ch1-23 => 0..=22, ch2-* => 23..=45,
//! ch3-* => 46..=68. Landmark ids 0..=6 follow board.json `landmarks` order.
//! Region ids 0..=6 follow board.json `regions` order; race ids 0..=5 follow
//! board.json `races` order; alliance-token ids are `race*3 + idx`.

use crate::types::*;

/// Number of chapter cards (23 per chapter).
pub const CARD_COUNT: usize = 69;

/// Card id string, e.g. "ch2-07" for id 29.
pub const CARD_IDS: [&str; 69] = [
    "ch1-01", "ch1-02", "ch1-03", "ch1-04", "ch1-05", "ch1-06", "ch1-07", "ch1-08", "ch1-09",
    "ch1-10", "ch1-11", "ch1-12", "ch1-13", "ch1-14", "ch1-15", "ch1-16", "ch1-17", "ch1-18",
    "ch1-19", "ch1-20", "ch1-21", "ch1-22", "ch1-23", "ch2-01", "ch2-02", "ch2-03", "ch2-04",
    "ch2-05", "ch2-06", "ch2-07", "ch2-08", "ch2-09", "ch2-10", "ch2-11", "ch2-12", "ch2-13",
    "ch2-14", "ch2-15", "ch2-16", "ch2-17", "ch2-18", "ch2-19", "ch2-20", "ch2-21", "ch2-22",
    "ch2-23", "ch3-01", "ch3-02", "ch3-03", "ch3-04", "ch3-05", "ch3-06", "ch3-07", "ch3-08",
    "ch3-09", "ch3-10", "ch3-11", "ch3-12", "ch3-13", "ch3-14", "ch3-15", "ch3-16", "ch3-17",
    "ch3-18", "ch3-19", "ch3-20", "ch3-21", "ch3-22", "ch3-23",
];

pub fn card_id_str(id: u8) -> &'static str {
    CARD_IDS[id as usize]
}

/// One chapter card.
pub struct CardDef {
    pub id: u8,
    pub chapter: u8,
    pub color: u8,
    pub coin_cost: u8,
    /// Required skills `[Ruse, Strength, Courage, Knowledge, Leadership]`.
    pub skills: [u8; 5],
    pub chain_grants: Option<u8>,
    /// Owning a played card with `chain_grants == chain_requires` makes the card free.
    pub chain_requires: Option<u8>,
    pub effects: [EffectSpec; 4],
    pub effects_len: u8,
}

// Region bitmask helpers for readable transcription.
const MORDOR: u8 = 0x01;
const ROHAN: u8 = 0x02;
const GONDOR: u8 = 0x04;
const ENEDWAITH: u8 = 0x08;
const RHOVANION: u8 = 0x10;
const ARNOR: u8 = 0x20;
const LINDON: u8 = 0x40;
const ANY_REGION: u8 = 0x7F;

macro_rules! sk {
    ($r:expr, $s:expr, $c:expr, $k:expr, $l:expr) => {
        [$r, $s, $c, $k, $l]
    };
}

macro_rules! effs {
    () => {
        [EffectSpec::None, EffectSpec::None, EffectSpec::None, EffectSpec::None]
    };
    ($a:expr) => {
        [$a, EffectSpec::None, EffectSpec::None, EffectSpec::None]
    };
    ($a:expr, $b:expr) => {
        [$a, $b, EffectSpec::None, EffectSpec::None]
    };
    ($a:expr, $b:expr, $c2:expr) => {
        [$a, $b, $c2, EffectSpec::None]
    };
}

macro_rules! skill_fixed {
    ($r:expr, $s:expr, $c:expr, $k:expr, $l:expr) => {
        EffectSpec::Skill { skills: sk!($r, $s, $c, $k, $l), optional: false }
    };
}

macro_rules! skill_opt {
    ($r:expr, $s:expr, $c:expr, $k:expr, $l:expr) => {
        EffectSpec::Skill { skills: sk!($r, $s, $c, $k, $l), optional: true }
    };
}

macro_rules! place {
    ($n:expr, $mask:expr) => {
        EffectSpec::PlaceUnits { n: $n, split: false, mask: $mask }
    };
}

macro_rules! race_support {
    ($r:expr) => {
        EffectSpec::AddRace($r)
    };
}

macro_rules! ring {
    ($n:expr) => {
        EffectSpec::RingMove($n)
    };
}

macro_rules! coins {
    ($n:expr) => {
        EffectSpec::Coins($n)
    };
}

/// All 69 chapter cards, in id order.
#[rustfmt::skip]
pub const CARDS: [CardDef; 69] = [
    // chapter 1
    CardDef { id: 0, chapter: 1, color: COLOR_GREEN, coin_cost: 0, skills: sk!(0,0,0,1,0), chain_grants: Some(CHAIN_HARP), chain_requires: None,
        effects: effs!(race_support!(RACE_ELVES)), effects_len: 1 },
    CardDef { id: 1, chapter: 1, color: COLOR_GREEN, coin_cost: 0, skills: sk!(0,0,0,0,1), chain_grants: Some(CHAIN_ANVIL), chain_requires: None,
        effects: effs!(race_support!(RACE_DWARVES)), effects_len: 1 },
    CardDef { id: 2, chapter: 1, color: COLOR_GREEN, coin_cost: 0, skills: sk!(0,0,0,0,1), chain_grants: Some(CHAIN_POT), chain_requires: None,
        effects: effs!(race_support!(RACE_HOBBITS)), effects_len: 1 },
    CardDef { id: 3, chapter: 1, color: COLOR_GREEN, coin_cost: 0, skills: sk!(0,0,0,1,0), chain_grants: Some(CHAIN_HORSESHOE), chain_requires: None,
        effects: effs!(race_support!(RACE_HUMANS)), effects_len: 1 },
    CardDef { id: 4, chapter: 1, color: COLOR_BLUE, coin_cost: 0, skills: sk!(0,0,0,0,0), chain_grants: None, chain_requires: None,
        effects: effs!(ring!(1)), effects_len: 1 },
    CardDef { id: 5, chapter: 1, color: COLOR_BLUE, coin_cost: 1, skills: sk!(0,0,0,0,0), chain_grants: Some(CHAIN_FISH), chain_requires: None,
        effects: effs!(ring!(1)), effects_len: 1 },
    CardDef { id: 6, chapter: 1, color: COLOR_BLUE, coin_cost: 0, skills: sk!(0,0,1,0,0), chain_grants: Some(CHAIN_BACKPACK), chain_requires: None,
        effects: effs!(ring!(1)), effects_len: 1 },
    CardDef { id: 7, chapter: 1, color: COLOR_BLUE, coin_cost: 0, skills: sk!(0,1,0,0,0), chain_grants: Some(CHAIN_HORSE), chain_requires: None,
        effects: effs!(ring!(1)), effects_len: 1 },
    CardDef { id: 8, chapter: 1, color: COLOR_YELLOW, coin_cost: 0, skills: sk!(0,0,0,0,0), chain_grants: None, chain_requires: None,
        effects: effs!(coins!(2)), effects_len: 1 },
    CardDef { id: 9, chapter: 1, color: COLOR_YELLOW, coin_cost: 0, skills: sk!(0,0,0,0,0), chain_grants: None, chain_requires: None,
        effects: effs!(coins!(2)), effects_len: 1 },
    CardDef { id: 10, chapter: 1, color: COLOR_YELLOW, coin_cost: 0, skills: sk!(0,0,0,0,0), chain_grants: None, chain_requires: None,
        effects: effs!(coins!(2)), effects_len: 1 },
    CardDef { id: 11, chapter: 1, color: COLOR_YELLOW, coin_cost: 0, skills: sk!(0,0,0,0,0), chain_grants: None, chain_requires: None,
        effects: effs!(coins!(2)), effects_len: 1 },
    CardDef { id: 12, chapter: 1, color: COLOR_GRAY, coin_cost: 0, skills: sk!(0,0,0,0,0), chain_grants: None, chain_requires: None,
        effects: effs!(skill_fixed!(1,0,0,0,0)), effects_len: 1 },
    CardDef { id: 13, chapter: 1, color: COLOR_GRAY, coin_cost: 0, skills: sk!(0,0,0,0,0), chain_grants: None, chain_requires: None,
        effects: effs!(skill_fixed!(1,0,0,0,0)), effects_len: 1 },
    CardDef { id: 14, chapter: 1, color: COLOR_GRAY, coin_cost: 0, skills: sk!(0,0,0,0,0), chain_grants: None, chain_requires: None,
        effects: effs!(skill_fixed!(0,1,0,0,0)), effects_len: 1 },
    CardDef { id: 15, chapter: 1, color: COLOR_GRAY, coin_cost: 0, skills: sk!(0,0,0,0,0), chain_grants: None, chain_requires: None,
        effects: effs!(skill_fixed!(0,1,0,0,0)), effects_len: 1 },
    CardDef { id: 16, chapter: 1, color: COLOR_GRAY, coin_cost: 0, skills: sk!(0,0,0,0,0), chain_grants: None, chain_requires: None,
        effects: effs!(skill_fixed!(0,0,1,0,0)), effects_len: 1 },
    CardDef { id: 17, chapter: 1, color: COLOR_GRAY, coin_cost: 0, skills: sk!(0,0,0,0,0), chain_grants: None, chain_requires: None,
        effects: effs!(skill_fixed!(0,0,1,0,0)), effects_len: 1 },
    CardDef { id: 18, chapter: 1, color: COLOR_GRAY, coin_cost: 0, skills: sk!(0,0,0,0,0), chain_grants: None, chain_requires: None,
        effects: effs!(skill_fixed!(0,0,0,1,0)), effects_len: 1 },
    CardDef { id: 19, chapter: 1, color: COLOR_GRAY, coin_cost: 0, skills: sk!(0,0,0,0,0), chain_grants: None, chain_requires: None,
        effects: effs!(skill_fixed!(0,0,0,0,1)), effects_len: 1 },
    CardDef { id: 20, chapter: 1, color: COLOR_RED, coin_cost: 0, skills: sk!(1,0,0,0,0), chain_grants: Some(CHAIN_ARROW), chain_requires: None,
        effects: effs!(place!(1, GONDOR | ROHAN)), effects_len: 1 },
    CardDef { id: 21, chapter: 1, color: COLOR_RED, coin_cost: 0, skills: sk!(0,0,0,0,0), chain_grants: Some(CHAIN_HELMET), chain_requires: None,
        effects: effs!(place!(1, ENEDWAITH | RHOVANION)), effects_len: 1 },
    CardDef { id: 22, chapter: 1, color: COLOR_RED, coin_cost: 0, skills: sk!(0,0,0,0,0), chain_grants: Some(CHAIN_KNIFE), chain_requires: None,
        effects: effs!(place!(1, LINDON | ARNOR)), effects_len: 1 },
    // chapter 2
    CardDef { id: 23, chapter: 2, color: COLOR_GREEN, coin_cost: 0, skills: sk!(0,0,1,1,1), chain_grants: None, chain_requires: Some(CHAIN_HARP),
        effects: effs!(race_support!(RACE_ELVES)), effects_len: 1 },
    CardDef { id: 24, chapter: 2, color: COLOR_GREEN, coin_cost: 0, skills: sk!(2,0,0,0,1), chain_grants: Some(CHAIN_ACORN), chain_requires: Some(CHAIN_POT),
        effects: effs!(race_support!(RACE_HOBBITS)), effects_len: 1 },
    CardDef { id: 25, chapter: 2, color: COLOR_GREEN, coin_cost: 0, skills: sk!(0,2,0,0,1), chain_grants: None, chain_requires: Some(CHAIN_ANVIL),
        effects: effs!(race_support!(RACE_DWARVES)), effects_len: 1 },
    CardDef { id: 26, chapter: 2, color: COLOR_GREEN, coin_cost: 0, skills: sk!(0,0,2,1,0), chain_grants: Some(CHAIN_SCROLL), chain_requires: Some(CHAIN_HORSESHOE),
        effects: effs!(race_support!(RACE_HUMANS)), effects_len: 1 },
    CardDef { id: 27, chapter: 2, color: COLOR_BLUE, coin_cost: 1, skills: sk!(0,0,0,0,0), chain_grants: None, chain_requires: Some(CHAIN_BACKPACK),
        effects: effs!(ring!(1)), effects_len: 1 },
    CardDef { id: 28, chapter: 2, color: COLOR_BLUE, coin_cost: 0, skills: sk!(0,1,1,0,0), chain_grants: None, chain_requires: Some(CHAIN_HORSE),
        effects: effs!(ring!(1)), effects_len: 1 },
    CardDef { id: 29, chapter: 2, color: COLOR_BLUE, coin_cost: 0, skills: sk!(0,1,2,0,0), chain_grants: Some(CHAIN_FIRE), chain_requires: None,
        effects: effs!(ring!(2)), effects_len: 1 },
    CardDef { id: 30, chapter: 2, color: COLOR_BLUE, coin_cost: 0, skills: sk!(0,2,0,1,0), chain_grants: Some(CHAIN_BEDROLL), chain_requires: None,
        effects: effs!(ring!(2)), effects_len: 1 },
    CardDef { id: 31, chapter: 2, color: COLOR_BLUE, coin_cost: 0, skills: sk!(1,1,0,0,0), chain_grants: None, chain_requires: None,
        effects: effs!(ring!(1)), effects_len: 1 },
    CardDef { id: 32, chapter: 2, color: COLOR_YELLOW, coin_cost: 0, skills: sk!(0,0,0,0,0), chain_grants: Some(CHAIN_TREASURE_CASKET), chain_requires: None,
        effects: effs!(coins!(3)), effects_len: 1 },
    CardDef { id: 33, chapter: 2, color: COLOR_YELLOW, coin_cost: 0, skills: sk!(0,0,0,0,0), chain_grants: None, chain_requires: None,
        effects: effs!(coins!(4)), effects_len: 1 },
    CardDef { id: 34, chapter: 2, color: COLOR_GRAY, coin_cost: 0, skills: sk!(0,0,0,0,0), chain_grants: None, chain_requires: None,
        effects: effs!(skill_fixed!(0,0,0,1,0)), effects_len: 1 },
    CardDef { id: 35, chapter: 2, color: COLOR_GRAY, coin_cost: 0, skills: sk!(0,0,0,0,0), chain_grants: None, chain_requires: None,
        effects: effs!(skill_fixed!(0,0,0,0,1)), effects_len: 1 },
    CardDef { id: 36, chapter: 2, color: COLOR_GRAY, coin_cost: 1, skills: sk!(0,0,0,0,0), chain_grants: None, chain_requires: None,
        effects: effs!(skill_fixed!(0,0,2,0,0)), effects_len: 1 },
    CardDef { id: 37, chapter: 2, color: COLOR_GRAY, coin_cost: 1, skills: sk!(0,0,0,0,0), chain_grants: None, chain_requires: None,
        effects: effs!(skill_fixed!(0,2,0,0,0)), effects_len: 1 },
    CardDef { id: 38, chapter: 2, color: COLOR_GRAY, coin_cost: 1, skills: sk!(0,0,0,0,0), chain_grants: None, chain_requires: None,
        effects: effs!(skill_fixed!(2,0,0,0,0)), effects_len: 1 },
    CardDef { id: 39, chapter: 2, color: COLOR_GRAY, coin_cost: 1, skills: sk!(1,0,0,0,0), chain_grants: None, chain_requires: None,
        effects: effs!(skill_opt!(0,0,0,1,1)), effects_len: 1 },
    CardDef { id: 40, chapter: 2, color: COLOR_GRAY, coin_cost: 1, skills: sk!(0,0,0,1,1), chain_grants: None, chain_requires: None,
        effects: effs!(skill_opt!(1,1,1,0,0)), effects_len: 1 },
    CardDef { id: 41, chapter: 2, color: COLOR_RED, coin_cost: 0, skills: sk!(0,2,1,0,0), chain_grants: Some(CHAIN_ARMOR), chain_requires: Some(CHAIN_HELMET),
        effects: effs!(place!(2, LINDON | ENEDWAITH)), effects_len: 1 },
    CardDef { id: 42, chapter: 2, color: COLOR_RED, coin_cost: 0, skills: sk!(2,0,0,1,0), chain_grants: Some(CHAIN_AXE), chain_requires: Some(CHAIN_KNIFE),
        effects: effs!(place!(2, MORDOR | ROHAN)), effects_len: 1 },
    CardDef { id: 43, chapter: 2, color: COLOR_RED, coin_cost: 0, skills: sk!(3,0,0,0,0), chain_grants: None, chain_requires: Some(CHAIN_ARROW),
        effects: effs!(place!(2, GONDOR | MORDOR)), effects_len: 1 },
    CardDef { id: 44, chapter: 2, color: COLOR_RED, coin_cost: 0, skills: sk!(1,1,1,0,0), chain_grants: None, chain_requires: None,
        effects: effs!(place!(2, LINDON | ROHAN)), effects_len: 1 },
    CardDef { id: 45, chapter: 2, color: COLOR_RED, coin_cost: 0, skills: sk!(0,0,2,0,1), chain_grants: None, chain_requires: None,
        effects: effs!(place!(2, ARNOR | RHOVANION)), effects_len: 1 },
    // chapter 3
    CardDef { id: 46, chapter: 3, color: COLOR_GREEN, coin_cost: 0, skills: sk!(2,0,0,0,2), chain_grants: None, chain_requires: Some(CHAIN_SCROLL),
        effects: effs!(race_support!(RACE_WIZARDS)), effects_len: 1 },
    CardDef { id: 47, chapter: 3, color: COLOR_GREEN, coin_cost: 0, skills: sk!(0,2,0,1,1), chain_grants: None, chain_requires: None,
        effects: effs!(race_support!(RACE_WIZARDS)), effects_len: 1 },
    CardDef { id: 48, chapter: 3, color: COLOR_GREEN, coin_cost: 0, skills: sk!(0,2,0,2,0), chain_grants: None, chain_requires: Some(CHAIN_ACORN),
        effects: effs!(race_support!(RACE_ENTS)), effects_len: 1 },
    CardDef { id: 49, chapter: 3, color: COLOR_GREEN, coin_cost: 0, skills: sk!(0,0,2,1,1), chain_grants: None, chain_requires: None,
        effects: effs!(race_support!(RACE_ENTS)), effects_len: 1 },
    CardDef { id: 50, chapter: 3, color: COLOR_BLUE, coin_cost: 0, skills: sk!(1,3,0,0,0), chain_grants: None, chain_requires: Some(CHAIN_FIRE),
        effects: effs!(ring!(2)), effects_len: 1 },
    CardDef { id: 51, chapter: 3, color: COLOR_BLUE, coin_cost: 0, skills: sk!(2,0,2,0,0), chain_grants: None, chain_requires: Some(CHAIN_FISH),
        effects: effs!(ring!(2)), effects_len: 1 },
    CardDef { id: 52, chapter: 3, color: COLOR_BLUE, coin_cost: 0, skills: sk!(3,0,1,0,0), chain_grants: None, chain_requires: Some(CHAIN_BEDROLL),
        effects: effs!(ring!(2)), effects_len: 1 },
    CardDef { id: 53, chapter: 3, color: COLOR_BLUE, coin_cost: 3, skills: sk!(0,0,0,0,0), chain_grants: None, chain_requires: None,
        effects: effs!(ring!(3)), effects_len: 1 },
    CardDef { id: 54, chapter: 3, color: COLOR_BLUE, coin_cost: 0, skills: sk!(0,2,0,0,1), chain_grants: None, chain_requires: None,
        effects: effs!(ring!(2)), effects_len: 1 },
    CardDef { id: 55, chapter: 3, color: COLOR_YELLOW, coin_cost: 0, skills: sk!(1,0,0,1,1), chain_grants: None, chain_requires: None,
        effects: effs!(coins!(5)), effects_len: 1 },
    CardDef { id: 56, chapter: 3, color: COLOR_YELLOW, coin_cost: 0, skills: sk!(2,0,1,0,0), chain_grants: None, chain_requires: Some(CHAIN_TREASURE_CASKET),
        effects: effs!(coins!(5)), effects_len: 1 },
    CardDef { id: 57, chapter: 3, color: COLOR_RED, coin_cost: 0, skills: sk!(0,2,2,0,0), chain_grants: None, chain_requires: Some(CHAIN_ARMOR),
        effects: effs!(place!(3, ENEDWAITH | ROHAN)), effects_len: 1 },
    CardDef { id: 58, chapter: 3, color: COLOR_RED, coin_cost: 0, skills: sk!(1,1,0,1,2), chain_grants: None, chain_requires: Some(CHAIN_AXE),
        effects: effs!(place!(3, GONDOR | ARNOR)), effects_len: 1 },
    CardDef { id: 59, chapter: 3, color: COLOR_RED, coin_cost: 0, skills: sk!(1,2,2,0,0), chain_grants: None, chain_requires: None,
        effects: effs!(place!(3, RHOVANION | MORDOR)), effects_len: 1 },
    CardDef { id: 60, chapter: 3, color: COLOR_RED, coin_cost: 0, skills: sk!(2,0,1,2,0), chain_grants: None, chain_requires: None,
        effects: effs!(place!(3, LINDON | MORDOR)), effects_len: 1 },
    CardDef { id: 61, chapter: 3, color: COLOR_RED, coin_cost: 0, skills: sk!(3,0,0,0,2), chain_grants: None, chain_requires: None,
        effects: effs!(place!(3, RHOVANION | GONDOR)), effects_len: 1 },
    CardDef { id: 62, chapter: 3, color: COLOR_RED, coin_cost: 0, skills: sk!(2,0,2,0,0), chain_grants: None, chain_requires: None,
        effects: effs!(place!(3, ENEDWAITH | ARNOR)), effects_len: 1 },
    CardDef { id: 63, chapter: 3, color: COLOR_PURPLE, coin_cost: 0, skills: sk!(1,1,1,1,0), chain_grants: None, chain_requires: None,
        effects: effs!(EffectSpec::TakeEnemyCoins(1), EffectSpec::MoveUnits(2)), effects_len: 2 },
    CardDef { id: 64, chapter: 3, color: COLOR_PURPLE, coin_cost: 0, skills: sk!(0,2,0,0,1), chain_grants: None, chain_requires: None,
        effects: effs!(EffectSpec::TakeEnemyUnits(1), EffectSpec::TakeEnemyCoins(1), EffectSpec::MoveUnits(1)), effects_len: 3 },
    CardDef { id: 65, chapter: 3, color: COLOR_PURPLE, coin_cost: 0, skills: sk!(0,0,3,0,1), chain_grants: None, chain_requires: None,
        effects: effs!(EffectSpec::TakeEnemyUnits(1), EffectSpec::TakeEnemyCoins(2)), effects_len: 2 },
    CardDef { id: 66, chapter: 3, color: COLOR_PURPLE, coin_cost: 0, skills: sk!(0,1,1,2,0), chain_grants: None, chain_requires: None,
        effects: effs!(EffectSpec::TakeEnemyUnits(2), EffectSpec::TakeEnemyCoins(1)), effects_len: 2 },
    CardDef { id: 67, chapter: 3, color: COLOR_PURPLE, coin_cost: 0, skills: sk!(0,3,0,1,0), chain_grants: None, chain_requires: None,
        effects: effs!(EffectSpec::TakeEnemyUnits(1), EffectSpec::MoveUnits(2)), effects_len: 2 },
    CardDef { id: 68, chapter: 3, color: COLOR_PURPLE, coin_cost: 0, skills: sk!(0,0,2,1,1), chain_grants: None, chain_requires: None,
        effects: effs!(EffectSpec::MoveUnits(3)), effects_len: 1 },
];

/// Region ids and names, board.json order.
pub const REGION_NAMES: [&str; 7] =
    ["Mordor", "Rohan", "Gondor", "Enedwaith", "Rhovanion", "Arnor", "Lindon"];
/// Fortress names per region ("the fortress printed in this region").
pub const FORTRESS_NAMES: [&str; 7] = [
    "Barad-dur",
    "Helm's Deep",
    "Minas Tirith",
    "Isengard",
    "Erebor",
    "Bree",
    "Grey Havens",
];

/// Adjacency as per-region bitmasks (10 undirected edges: Mordor-Rohan, Mordor-Gondor,
/// Rohan-Gondor, Rohan-Rhovanion, Rohan-Enedwaith, Gondor-Enedwaith,
/// Enedwaith-Arnor, Enedwaith-Rhovanion, Rhovanion-Arnor, Arnor-Lindon).
pub const ADJACENCY: [u8; 7] = [
    ROHAN | GONDOR,                            // Mordor (2)
    MORDOR | GONDOR | ENEDWAITH | RHOVANION,   // Rohan (4)
    MORDOR | ROHAN | ENEDWAITH,                // Gondor (3)
    ROHAN | GONDOR | ARNOR | RHOVANION,        // Enedwaith (4)
    ROHAN | ARNOR | ENEDWAITH,                 // Rhovanion (3)
    LINDON | RHOVANION | ENEDWAITH,            // Arnor (3)
    ARNOR,                                     // Lindon (1)
];

/// One landmark tile. The skill cost never has a coin part; the price adds +1 coin per
/// fortress the taker already owns (unless the Dwarves ignore-surcharge token is held).
pub struct LandmarkDef {
    pub id: u8,
    /// Region whose fortress this tile places.
    pub region: u8,
    pub skills: [u8; 5],
    pub effects: [EffectSpec; 4],
    pub effects_len: u8,
}

/// Landmark ids 0..=6, board.json order; `landmark_name` gives the fortress name.
pub const LANDMARK_NAMES: [&str; 7] = [
    "Barad-dur",
    "Isengard",
    "Erebor",
    "Minas Tirith",
    "Helm's Deep",
    "Grey Havens",
    "Bree",
];

#[rustfmt::skip]
pub const LANDMARKS: [LandmarkDef; 7] = [
    LandmarkDef { id: 0, region: 0, skills: sk!(0,0,3,1,2),       // Barad-dur, Mordor
        effects: effs!(EffectSpec::RecoverPlay), effects_len: 1 },
    LandmarkDef { id: 1, region: 3, skills: sk!(2,0,3,1,0),       // Isengard, Enedwaith
        effects: effs!(EffectSpec::DiscardEnemyGray, ring!(1)), effects_len: 2 },
    LandmarkDef { id: 2, region: 4, skills: sk!(1,2,1,1,1),       // Erebor, Rhovanion
        effects: effs!(EffectSpec::MoveUnits(1), coins!(5)), effects_len: 2 },
    LandmarkDef { id: 3, region: 2, skills: sk!(3,1,0,2,0),       // Minas Tirith, Gondor
        effects: effs!(place!(1, GONDOR), ring!(2)), effects_len: 2 },
    LandmarkDef { id: 4, region: 1, skills: sk!(3,0,0,1,2),       // Helm's Deep, Rohan
        effects: effs!(place!(3, ROHAN)), effects_len: 1 },
    LandmarkDef { id: 5, region: 6, skills: sk!(0,3,0,1,2),       // Grey Havens, Lindon
        effects: effs!(EffectSpec::RevealTokens), effects_len: 1 },
    LandmarkDef { id: 6, region: 5, skills: sk!(0,3,2,0,1),       // Bree, Arnor
        effects: effs!(place!(2, ARNOR), EffectSpec::MoveUnits(2)), effects_len: 2 },
];

pub fn landmark_name(lm: u8) -> &'static str {
    LANDMARK_NAMES[lm as usize]
}

/// How an alliance token behaves.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum TokenKind {
    /// Permanent attribute while owned (`types::ATTR_*`).
    Attribute(u8),
    /// Fires on a `types::TRIG_*` event while owned.
    Event(u8),
    /// Queued once, when the token is taken.
    OneTimeImmediate,
}

pub struct TokenDef {
    /// Token id = `race * 3 + idx`.
    pub id: u8,
    pub kind: TokenKind,
    /// Queued effect (Event triggers and OneTimeImmediate); `None` for attributes and
    /// the Humans' discard-income token (applied inside the discard action).
    pub effect: Option<Effect>,
}

/// The three Ents maneuver sub-actions, in option order 0..2.
pub const MANEUVER_ACTIONS: [Effect; 3] = [
    Effect::TakeEnemyUnits(1),
    Effect::TakeEnemyCoins(1),
    Effect::MoveUnits(1),
];

/// Tokens the Ents maneuver may name (mirrors the reference labels).
pub const MANEUVER_NAMES: [&str; 3] =
    ["remove 1 enemy unit", "enemy loses 1 coin", "move 1 unit"];

/// All 18 alliance tokens, indexed by token id (`race * 3 + idx`), transcribed from
/// board.json `races` (Elves, Humans, Dwarves, Wizards, Hobbits, Ents).
#[rustfmt::skip]
pub const RACE_TOKENS: [TokenDef; 18] = [
    // Elves
    TokenDef { id: 0,  kind: TokenKind::Event(TRIG_CARD_YELLOW), effect: Some(Effect::TakeAnotherTurn) },
    TokenDef { id: 1,  kind: TokenKind::Attribute(ATTR_PLACE_ANYWHERE_RED), effect: None },
    TokenDef { id: 2,  kind: TokenKind::Attribute(ATTR_BENEFIT_ANY_SKILL), effect: None },
    // Humans
    TokenDef { id: 3,  kind: TokenKind::Event(TRIG_CARD_YELLOW), effect: Some(Effect::RingMove(1)) },
    TokenDef { id: 4,  kind: TokenKind::Attribute(ATTR_PLACE_EXTRA_UNIT_RED), effect: None },
    TokenDef { id: 5,  kind: TokenKind::Event(TRIG_CARD_DISCARD), effect: None }, // discard income x2
    // Dwarves
    TokenDef { id: 6,  kind: TokenKind::Attribute(ATTR_IGNORE_LANDMARK_COST), effect: None },
    TokenDef { id: 7,  kind: TokenKind::Event(TRIG_LANDMARK), effect: Some(Effect::TakeAnotherTurn) },
    TokenDef { id: 8,  kind: TokenKind::Event(TRIG_CARD_GREEN), effect: Some(Effect::MoveUnits(2)) },
    // Wizards
    TokenDef { id: 9,  kind: TokenKind::OneTimeImmediate, effect: Some(Effect::RingMove(2)) },
    TokenDef { id: 10, kind: TokenKind::OneTimeImmediate,
        effect: Some(Effect::PlaceUnits { n: 2, split: true, mask: ANY_REGION }) },
    TokenDef { id: 11, kind: TokenKind::OneTimeImmediate, effect: Some(Effect::RecoverPlay) },
    // Hobbits
    TokenDef { id: 12, kind: TokenKind::OneTimeImmediate, effect: Some(Effect::AddRace(RACE_EAGLES)) },
    TokenDef { id: 13, kind: TokenKind::Event(TRIG_CARD_BLUE),
        effect: Some(Effect::PlaceUnits { n: 1, split: false, mask: ANY_REGION }) },
    TokenDef { id: 14, kind: TokenKind::Event(TRIG_CHAINING), effect: Some(Effect::Coins(3)) },
    // Ents
    TokenDef { id: 15, kind: TokenKind::OneTimeImmediate, effect: Some(Effect::TakeAnotherTurn) },
    TokenDef { id: 16, kind: TokenKind::OneTimeImmediate, effect: Some(Effect::RemoveEnemyFortress) },
    TokenDef { id: 17, kind: TokenKind::OneTimeImmediate, effect: Some(Effect::Maneuver { left: 3 }) },
];

/// Token label, e.g. "Elves-2" for token id 2.
pub fn token_str(id: u8) -> String {
    format!("{}-{}", RACE_NAMES[(id / 3) as usize], id % 3)
}

/// Grey Havens: how many tokens of the chosen race are revealed.
pub const REVEAL_COUNT: u8 = 2;

/// One display slot of a chapter layout: dependency slots (covering cards), the printed
/// faceup flag, and the row for rendering.
pub struct LayoutSlot {
    pub depends_on: [u8; 2],
    pub depends_len: u8,
    pub face_up: bool,
    pub row: u8,
}

const fn slot(depends_on: [u8; 2], depends_len: u8, face_up: bool, row: u8) -> LayoutSlot {
    LayoutSlot { depends_on, depends_len, face_up, row }
}

/// Chapter 1: rows 2-3-4-5-6 from the top (top row has the 2 covered-but-faceup cards),
/// faceup alternating by row.
#[rustfmt::skip]
pub const LAYOUT_CH1: [LayoutSlot; 20] = [
    slot([2, 3], 2, true,  1),
    slot([3, 4], 2, true,  1),
    slot([5, 6], 2, false, 2),
    slot([6, 7], 2, false, 2),
    slot([7, 8], 2, false, 2),
    slot([9, 10], 2, true, 3),
    slot([10, 11], 2, true, 3),
    slot([11, 12], 2, true, 3),
    slot([12, 13], 2, true, 3),
    slot([14, 15], 2, false, 4),
    slot([15, 16], 2, false, 4),
    slot([16, 17], 2, false, 4),
    slot([17, 18], 2, false, 4),
    slot([18, 19], 2, false, 4),
    slot([0; 2], 0, true, 5),
    slot([0; 2], 0, true, 5),
    slot([0; 2], 0, true, 5),
    slot([0; 2], 0, true, 5),
    slot([0; 2], 0, true, 5),
    slot([0; 2], 0, true, 5),
];

/// Chapter 2: rows 6-5-4-3-2 from the top.
#[rustfmt::skip]
pub const LAYOUT_CH2: [LayoutSlot; 20] = [
    slot([6, 0], 1, true,  1),
    slot([6, 7], 2, true,  1),
    slot([7, 8], 2, true,  1),
    slot([8, 9], 2, true,  1),
    slot([9, 10], 2, true,  1),
    slot([10, 0], 1, true, 1),
    slot([11, 0], 1, false, 2),
    slot([11, 12], 2, false, 2),
    slot([12, 13], 2, false, 2),
    slot([13, 14], 2, false, 2),
    slot([14, 0], 1, false, 2),
    slot([15, 0], 1, true, 3),
    slot([15, 16], 2, true, 3),
    slot([16, 17], 2, true, 3),
    slot([17, 0], 1, true, 3),
    slot([18, 0], 1, false, 4),
    slot([18, 19], 2, false, 4),
    slot([19, 0], 1, false, 4),
    slot([0; 2], 0, true, 5),
    slot([0; 2], 0, true, 5),
];

/// Chapter 3: the figure eight — rows 2-3-4-2-4-3-2 from the top.
#[rustfmt::skip]
pub const LAYOUT_CH3: [LayoutSlot; 20] = [
    slot([2, 3], 2, true,  1),
    slot([3, 4], 2, true,  1),
    slot([5, 6], 2, false, 2),
    slot([6, 7], 2, false, 2),
    slot([7, 8], 2, false, 2),
    slot([9, 0], 1, true, 3),
    slot([9, 0], 1, true, 3),
    slot([10, 0], 1, true, 3),
    slot([10, 0], 1, true, 3),
    slot([11, 12], 2, false, 4),
    slot([13, 14], 2, false, 4),
    slot([15, 0], 1, true, 5),
    slot([15, 16], 2, true, 5),
    slot([16, 17], 2, true, 5),
    slot([17, 0], 1, true, 5),
    slot([18, 0], 1, false, 6),
    slot([18, 19], 2, false, 6),
    slot([19, 0], 1, false, 6),
    slot([0; 2], 0, true, 7),
    slot([0; 2], 0, true, 7),
];

pub const LAYOUTS: [[LayoutSlot; 20]; 3] = [LAYOUT_CH1, LAYOUT_CH2, LAYOUT_CH3];

/// Ring bonus positions, in track order (each side advances 0..=14).
pub const RING_BONUS_POSITIONS: [u8; 4] = [3, 6, 9, 12];
/// The bonus action granted when a side's counter passes (or lands on) a position.
pub const RING_BONUS_EFFECTS: [Effect; 4] = [
    Effect::Coins(1),
    Effect::PlaceUnits { n: 1, split: false, mask: ANY_REGION },
    Effect::TakeAnotherTurn,
    Effect::RemoveEnemyFortress,
];
