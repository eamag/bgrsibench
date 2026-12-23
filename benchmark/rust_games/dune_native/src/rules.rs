//! Rules transitions. Each function lands with dual-implementation tests (oracle + native);
//! see `tests/`. Setup and the agent phase live here; reveal/acquire/combat/conflict/
//! cleanup/endgame transitions are in `phases.rs`.

use benchgame::SplitMix64;

use crate::data::StaticData;
use crate::state::{DuneState, PlayerState};
use crate::types::{AgentsState, CardDef, ConflictDef, Phase, ReservePile, SpaceDef, VpSources};

/// Build the starting position for `seed`.
///
/// Shuffle-independent facts this establishes (all asserted by tests against oracle fixtures):
/// the 10-card starter composition; 22 board spaces; and 67 Imperium cards split
/// into a 62-card draw pile and a five-card row; three reserve piles (6/8/10 cards);
/// four distinct leaders; VP 1 from `starting` for every seat.
/// Order within any shuffled zone is *native* (deterministic from the seed, not engine-matched),
/// and the native leader draw and first player differ from the engine's hidden PRNG schedule
/// (documented divergences; shuffle order was never cloned by design).
pub fn setup(seed: u64, data: &StaticData) -> Result<DuneState, String> {
    let mut rng = SplitMix64(seed ^ 0xD48E_D9C0_E55B_0F7D);

    let spaces: Vec<SpaceDef> = data.space_defs();
    if spaces.len() != 22 {
        return Err(format!("expected 22 board spaces, got {}", spaces.len()));
    }
    let conflict_tiers = data.conflicts_by_tier()?;

    // Deck construction: starter decks and the shared piles, then shuffles.
    let (starter, mut imperium_deck) = data.starting_card_decks()?;
    let mut players = [
        PlayerState::default(),
        PlayerState::default(),
        PlayerState::default(),
        PlayerState::default(),
    ];
    // Four distinct leaders, shuffled from the pack's eight (composition oracle-verified:
    // every corpus game deals four distinct leaders).
    let mut leaders: Vec<String> = data.leaders.keys().cloned().collect();
    leaders.sort_unstable();
    rng.shuffle(&mut leaders);
    leaders.truncate(4);
    for (i, p) in players.iter_mut().enumerate() {
        let mut deck = starter.clone();
        rng.shuffle(&mut deck);
        let hand = deck.split_off(5);
        p.deck = deck;
        p.hand = hand;
        p.agents = AgentsState { high_council: false, max: 2, placed: 0, swordmaster: false, temporary_mentat: false };
        p.troops = crate::types::Troops { conflict: 0, garrison: 3, strength: 0, supply: 9 };
        p.vp = 1;
        p.vp_sources = VpSources { starting: 1, ..Default::default() };
        p.leader = Some(leaders[i].clone());
        for f in crate::phases::FACTIONS {
            p.influence.insert(f.to_string(), 0);
            p.alliances.insert(f.to_string(), false);
        }
        if p.leader.as_deref() == Some("glossu_the_beast_rabban") {
            p.resources.spice += 1;
            p.resources.solari += 1;
        }
    }
    let first_player = rng.below(4) as usize;

    let mut intrigue_deck = observed_intrigue_cards(&data.intrigue_deck)
        .ok_or_else(|| "intrigue deck composition missing from data pack".to_string())?;
    rng.shuffle(&mut imperium_deck);
    rng.shuffle(&mut intrigue_deck);
    let mut conflict_deck = sample_conflict_deck(conflict_tiers, 0, &[], None, &mut rng);
    let current_conflict = conflict_deck.pop();

    let mut imperium_row = Vec::new();
    row_fill(&mut imperium_row, &mut imperium_deck, 5);

    let mut occupied = std::collections::BTreeMap::new();
    for s in &spaces {
        occupied.insert(s.key.clone(), Vec::new());
    }

    let reserves: Vec<ReservePile> = data
        .reserve_piles()
        .ok_or_else(|| "reserve piles missing from data pack".to_string())?;

    Ok(DuneState {
        rng,
        round: 1,
        phase: Phase::Agent,
        first_player,
        current: None,
        terminal: false,
        winners: Vec::new(),
        players,
        spaces,
        occupied,
        imperium_deck,
        imperium_row,
        imperium_discard: Vec::new(),
        spent_intrigues: Vec::new(),
        intrigue_deck,
        conflicts: conflict_deck,
        current_conflict,
        revealed_conflicts: Vec::new(),
        reserves,
        poison_snooper: None,
        combat_queue: Vec::new(),
        reward_queue: Vec::new(),
        win_queue: Vec::new(),
        endgame_queue: Vec::new(),
        turn_seat: first_player,
        turn_placed: false,
        baron_factions: None,
        baron_triggered: false,
        pending_bypass: None,
        win_processed: false,
    })
}

pub(crate) fn sample_conflict_deck(
    mut tiers: [Vec<ConflictDef>; 3],
    round: u32,
    revealed: &[String],
    current: Option<&ConflictDef>,
    rng: &mut SplitMix64,
) -> Vec<ConflictDef> {
    // The oracle reveals tier I in round 1, tier II in rounds 2–6, and
    // tier III in rounds 7–10. Put the next card at the end of the stack.
    for (pool, (start, end)) in tiers.iter_mut().zip([(0, 1u32), (1, 6), (6, 10)]) {
        pool.retain(|card| !revealed.contains(&card.key) && !current.is_some_and(|c| c.key == card.key));
        rng.shuffle(pool);
        pool.truncate(end.saturating_sub(round.max(start)) as usize);
    }
    tiers.into_iter().rev().flatten().collect()
}

// The sweep only observed a lower bound for the intrigue composition.
fn observed_intrigue_cards(counts: &[crate::data::RawCount]) -> Option<Vec<CardDef>> {
    if counts.is_empty() {
        return None;
    }
    let mut cards = Vec::new();
    for c in counts {
        for _ in 0..c.count {
            cards.push(CardDef {
                key: c.key.clone(),
                ..Default::default()
            });
        }
    }
    Some(cards)
}

fn row_fill(row: &mut Vec<CardDef>, deck: &mut Vec<CardDef>, want: usize) {
    while row.len() < want {
        match deck.pop() {
            Some(card) => row.push(card),
            None => break,
        }
    }
}

// ---------------------------------------------------------------------------
// Agent phase. Corpus-derived constants: capacities and troop-commit ranges come from
// the sweep's raw-state offers (seeds 7/42, 774 decisions).
// ---------------------------------------------------------------------------

/// The always-legal reveal action ("Reveal hand"): ends the seat's placements for the round.
pub const REVEAL_ID: u32 = 0x7000_0000;

/// Corpus-derived troop-commit caps (max offered, contiguous from 0):
/// `space_base + card_modifier` — e.g. signet_ring at arrakeen offers 0..=4 while
/// reconnaissance offers 0..=3 (fixture seeds 7/42; the modifier rule is a red probe target).
pub fn troop_cap(space_key: &str, card_key: &str, leader: Option<&str>) -> u32 {
    let base = match space_key {
        "arrakeen" | "carthag" => 3,
        "hardy_warriors" => 4,
        "sietch_tabr" => 3,
        "heighliner" => 5,
        "hagga_basin" | "imperial_basin" | "research_station" | "the_great_flat" => 2,
        "stillsuits" => 2,
        _ => 0,
    };
    let modifier = if base > 0 {
        match card_key {
            "signet_ring" if leader == Some("glossu_the_beast_rabban") => 1,
            _ => 0,
        }
    } else {
        0
    };
    base + modifier
}

/// Occupied-occupant capacity per space (carthag held 2 across 23 corpus observations).
/// Helena ignores enemy agents at City and Landsraad spaces (leader passive, oracle log).
pub fn space_capacity(space: &SpaceDef, _seat: usize, leader: Option<&str>) -> usize {
    match space.key.as_str() {
        "carthag" => 2,
        _ => {
            if leader == Some("helena_richese")
                && matches!(space.icon.as_str(), "cities" | "landsraad")
            {
                4
            } else {
                1
            }
        }
    }
}

const PLACEMENT_OPTIONS: u32 = 32;
const PAY_CARD_COST: u32 = PLACEMENT_OPTIONS - 1;

/// An action id encodes (hand card index, space index, troop choice, placement option).
/// Option 0 means no trash, options 1 through 30 index distinct trash targets, and
/// PAY_CARD_COST reserves an option for the flagged Fremen Camp placement.
pub fn placement_id(card_idx: usize, space_idx: usize, choice: u32, trash_slot: u32) -> Option<u32> {
    if card_idx >= 32 || space_idx >= 32 || choice >= 8 || trash_slot >= PLACEMENT_OPTIONS {
        return None;
    }
    Some(1 + (((card_idx as u32 * 32 + space_idx as u32) * PLACEMENT_OPTIONS + trash_slot) * 8 + choice))
}

pub fn decode_placement(id: u32) -> Option<(usize, usize, u32)> {
    decode_placement_full(id).map(|(c, s, ch, _)| (c, s, ch))
}

pub fn decode_placement_full(id: u32) -> Option<(usize, usize, u32, u32)> {
    if id == 0 || id >= REVEAL_ID {
        return None;
    }
    let v = id - 1;
    let troops = v % 8;
    let rest = v / 8;
    let trash = rest % PLACEMENT_OPTIONS;
    let rest = rest / PLACEMENT_OPTIONS;
    let space_idx = (rest % 32) as usize;
    let card_idx = (rest / 32) as usize;
    if card_idx >= 32 {
        return None;
    }
    Some((card_idx, space_idx, troops, trash))
}

/// The cost a seat pays at a space: base cost with leader discounts
/// (duke_leto: -1 Solari at Landsraad spaces; oracle board cost variants).
pub fn seat_cost(space: &SpaceDef, leader: Option<&str>) -> crate::types::Cost {
    let mut cost = space.cost;
    if leader == Some("duke_leto_atreides") && space.icon == "landsraad" && cost.solari > 0 {
        cost.solari -= 1;
    }
    cost
}

/// Decode the context-dependent option once for both the move description and settlement.
fn payment_and_troops(space: &SpaceDef, choice: u32) -> (crate::types::Cost, u32) {
    let mut cost = space.cost;
    if space.key == "sell_melange" {
        cost.spice = choice;
        (cost, 0)
    } else {
        (cost, choice)
    }
}

/// Unique trash targets for trash-optional placements: hand cards first, then cards
/// only present in the discard pile (oracle seed_42_step28_after.json enumerates 9
/// targets for a 5-card hand and a 7-card discard).
fn trash_targets(p: &PlayerState) -> Vec<CardDef> {
    let mut out: Vec<CardDef> = Vec::new();
    for t in p.hand.iter().chain(p.discard.iter()) {
        if !out.iter().any(|c| c.key == t.key) {
            out.push(t.clone());
        }
    }
    out
}

pub fn placement_name(card: &CardDef, space: &SpaceDef, choice: u32, trash: Option<&CardDef>) -> String {
    placement_name_flagged(card, space, choice, trash, false)
}

/// `flag` marks the engine's effect_pay_cost variant (fremen_camp placements exist both
/// with and without the flag; oracle seeds 31/33/71/73).
pub fn placement_name_flagged(
    card: &CardDef,
    space: &SpaceDef,
    choice: u32,
    trash: Option<&CardDef>,
    flag: bool,
) -> String {
    let (cost, troops) = payment_and_troops(space, choice);
    let suffix = if flag { ", effect_pay_cost" } else { "" };
    match trash {
        Some(t) => format!(
            "agent(card={}, space={}, cost=({},{},{}), troops={}, trash={}){suffix}",
            card.key, space.key, cost.water, cost.spice, cost.solari, troops, t.key
        ),
        None => format!(
            "agent(card={}, space={}, cost=({},{},{}), troops={}){suffix}",
            card.key, space.key, cost.water, cost.spice, cost.solari, troops
        ),
    }
}

/// The acting seat's legal agent-phase actions (placement card slots are *distinct hand cards*).
pub struct LegalActions {
    pub ids: Vec<u32>,
    /// actionString per id, in the engine's format.
    pub names: Vec<String>,
}

pub fn agent_phase_actions(state: &DuneState, seat: usize) -> Result<LegalActions, String> {
    let p = state.players.get(seat).ok_or("bad seat")?;
    let mut ids = Vec::new();
    let mut names = Vec::new();
    if !p.revealed_round && p.agents.placed < p.agents.max {
        let mut seen_cards: Vec<&str> = Vec::new();
        for (card_idx, card) in p.hand.iter().enumerate() {
            if seen_cards.contains(&card.key.as_str()) {
                continue;
            }
            seen_cards.push(&card.key);
            for (space_idx, space) in state.spaces.iter().enumerate() {
                if space.key == "sietch_tabr" && p.influence.get("fremen").copied().unwrap_or(0) < 2 {
                    continue;
                }
                if space.icon.is_empty() || !card.agent_icons.iter().any(|i| i == &space.icon) {
                    continue;
                }
                let own_here = state
                    .occupied
                    .get(&space.key)
                    .map(|v| v.contains(&seat))
                    .unwrap_or(false);
                if own_here {
                    continue;
                }
                let occupied = state.occupied.get(&space.key).map(|v| v.len()).unwrap_or(0);
                if occupied >= space_capacity(space, seat, p.leader.as_deref()) {
                    // A pending dispatch_an_envoy bypass lets the next agent enter a
                    // blocked faction space; infiltrate covers city/landsraad spaces.
                    let bypass = state.pending_bypass == Some((seat, 2))
                        && space.faction.is_some();
                    let bypass_city = state.pending_bypass == Some((seat, 1))
                        && matches!(space.icon.as_str(), "cities" | "landsraad");
                    if !(bypass || bypass_city) {
                        continue;
                    }
                }
                let cost = seat_cost(space, p.leader.as_deref());
                if p.resources.solari < cost.solari
                    || p.resources.spice < cost.spice
                    || p.resources.water < cost.water
                {
                    continue;
                }
                let recruits = space.rewards.troops + card.agent_rewards.troops
                    + signet_troops(card, p);
                let cap = troop_cap(&space.key, &card.key, p.leader.as_deref())
                    .min(p.troops.garrison + recruits.min(p.troops.supply));
                // Trash-optional placements (oracle): the selective_breeding space and the
                // gene_manipulation card offer a no-trash variant plus one trash variant
                // per unique card in hand UNION discard (seed_42_step28_after.json).
                if space.key == "selective_breeding" || card.key == "gene_manipulation" {
                    for choice in 0..=cap {
                        if let Some(id) = placement_id(card_idx, space_idx, choice, 0) {
                            ids.push(id);
                            names.push(placement_name(card, space, choice, None));
                        }
                    }
                    let targets = trash_targets(p);
                    for (t_idx, t) in targets.iter().take((PAY_CARD_COST - 1) as usize).enumerate() {
                        for choice in 0..=cap {
                            if let Some(id) = placement_id(card_idx, space_idx, choice, 1 + t_idx as u32) {
                                ids.push(id);
                                names.push(placement_name(card, space, choice, Some(t)));
                            }
                        }
                    }
                    continue;
                }
                let choices = if space.key == "sell_melange" {
                    2..=p.resources.spice.min(5)
                } else {
                    0..=cap
                };
                for choice in choices {
                    // fremen_camp placements carry the engine's effect_pay_cost flag only
                    // at hagga_basin and sell_melange (oracle seeds 31/33/71/73); the
                    // flagged effect itself is not observable and applies as a plain
                    // placement.
                    if card.key == "fremen_camp"
                        && matches!(space.key.as_str(), "hagga_basin" | "sell_melange")
                    {
                        if let Some(id) = placement_id(card_idx, space_idx, choice, PAY_CARD_COST) {
                            ids.push(id);
                            names.push(placement_name_flagged(card, space, choice, None, true));
                        }
                    }
                    if let Some(id) = placement_id(card_idx, space_idx, choice, 0) {
                        ids.push(id);
                        names.push(placement_name(card, space, choice, None));
                    }
                }
            }
        }
    }
    if !p.revealed_round {
        ids.push(REVEAL_ID);
        names.push("reveal".to_string());
    }
    Ok(LegalActions { ids, names })
}

fn signet_troops(card: &CardDef, p: &PlayerState) -> u32 {
    let holds_alliance = p.alliances.values().any(|b| *b);
    if card.key == "signet_ring" && p.leader.as_deref() == Some("glossu_the_beast_rabban") {
        u32::from(holds_alliance) + 1
    } else {
        0
    }
}

/// Apply a legal agent-phase placement for the external `seat`. Phase advancement is the
/// caller's job (`phases::apply_agent_phase`).
pub fn apply_agent_action(state: &mut DuneState, seat: usize, action: u32) -> Result<(), String> {
    if state.terminal || state.phase != Phase::Agent {
        return Err("no agent-phase decision".into());
    }
    let legal = agent_phase_actions(state, seat)?;
    if !legal.ids.contains(&action) {
        return Err(format!("illegal agent action {action}"));
    }
    let (card_idx, space_idx, choice, trash_slot) =
        decode_placement_full(action).ok_or_else(|| format!("unknown agent action id {action}"))?;
    let space = &state.spaces[space_idx];
    let space_key = space.key.clone();
    let (cost, troops) = payment_and_troops(&state.spaces[space_idx], choice);
    let leader = state.players[seat].leader.clone();
    let cost = {
        let mut c = cost;
        if leader.as_deref() == Some("duke_leto_atreides")
            && state.spaces[space_idx].icon == "landsraad"
            && c.solari > 0
        {
            c.solari -= 1;
        }
        c
    };
    let p = &mut state.players[seat];
    if p.revealed_round || p.agents.placed >= p.agents.max {
        return Err("no agents left this round".into());
    }
    if p.hand.len() <= card_idx {
        return Err("card index out of range".into());
    }
    let card = p.hand[card_idx].clone();
    let trash_card = if (1..PAY_CARD_COST).contains(&trash_slot) {
        trash_targets(p).get(trash_slot as usize - 1).cloned()
    } else {
        None
    };
    if p.resources.solari < cost.solari
        || p.resources.spice < cost.spice
        || p.resources.water < cost.water
    {
        return Err("unaffordable placement".into());
    }
    let occupied = state.occupied.get(&space_key).map(|v| v.len()).unwrap_or(0);
    let cap = space_capacity(&state.spaces[space_idx], seat, p.leader.as_deref());
    if occupied >= cap && state.pending_bypass.map(|(s, _)| s) != Some(seat) {
        return Err("space full".into());
    }
    if space_key == "sietch_tabr" && p.influence.get("fremen").copied().unwrap_or(0) < 2 {
        return Err("sietch tabr requires 2 fremen influence".into());
    }
    let signet = signet_troops(&card, p);
    let incoming = (state.spaces[space_idx].rewards.troops
        + card.agent_rewards.troops
        + signet)
        .min(p.troops.supply);
    if p.troops.garrison + incoming < troops {
        return Err("not enough garrison troops".into());
    }
    let commits = troops;

    // Settlement.
    p.resources.solari -= cost.solari;
    p.resources.spice -= cost.spice;
    p.resources.water -= cost.water;
    if space_key == "sell_melange" {
        p.resources.solari += 2 + 2 * cost.spice;
    }
    let space_rewards = state.spaces[space_idx].rewards;
    // Countess passive: harvest spaces yield one less spice and draw a card.
    let harvest = space_rewards.spice > 0 && space_key != "sell_melange";
    let mut gained_spice = space_rewards.spice;
    if harvest && p.leader.as_deref() == Some("countess_ariana_thorvald") && gained_spice > 0 {
        gained_spice -= 1;
    }
    p.resources.solari += space_rewards.solari;
    p.resources.spice += gained_spice;
    p.resources.water += space_rewards.water;
    let signet_troop = signet;
    let gained = (space_rewards.troops + card.agent_rewards.troops + signet_troop).min(p.troops.supply);
    p.troops.garrison += gained;
    p.troops.supply -= gained;
    p.troops.garrison -= commits;
    p.troops.conflict += commits;
    p.troops.strength += 2 * commits;
    let wants_intrigue = space_key == "carthag";
    let faction_gain = state.spaces[space_idx].faction.clone();
    if wants_intrigue {
        crate::phases::draw_intrigue(state, seat);
    }
    // Faction spaces grant one influence with their faction (oracle: wealth/foldspace/
    // secrets/stillsuits/hardy_warriors/selective_breeding/heighliner placements).
    if let Some(faction) = faction_gain {
        crate::phases::gain_influence(state, seat, &faction, 1, "faction_space");
    }
    let p = &mut state.players[seat];
    // Space specials.
    match space_key.as_str() {
        "mentat" => {
            // The Analyst: draw 1 card (rewards.cards) and cost 2 solari; also grants
            // the temporary mentat next round in the real game — corpus shows card draws.
        }
        "high_council" => {
            p.agents.high_council = true;
            p.agents.max += 1;
        }
        "swordmaster" => {
            p.agents.swordmaster = true;
            p.agents.max += 1;
        }
        "foldspace" | "secrets" => {}
        _ => {}
    }
    // Leader passives.
    let draw_for_cost = p.leader.as_deref() == Some("count_ilban_richese") && cost.solari > 0;
    let draw_for_harvest =
        harvest && p.leader.as_deref() == Some("countess_ariana_thorvald");
    let signet_draw = card.key == "signet_ring";
    let card_draws = space_rewards.cards + card.agent_rewards.cards;
    p.agents.placed += 1;
    let removed = p.hand.remove(card_idx);
    p.played.push(removed);
    if let Some(t) = trash_card {
        // Trash-optional placements remove one copy of the chosen card, preferring the
        // hand and falling back to the discard pile (oracle union offer, step 28).
        if let Some(pos) = p.hand.iter().position(|c| c.key == t.key) {
            let trashed = p.hand.remove(pos);
            p.trashed.push(trashed);
        } else if let Some(pos) = p.discard.iter().position(|c| c.key == t.key) {
            let trashed = p.discard.remove(pos);
            p.trashed.push(trashed);
        }
    }
    if card.key == "seek_allies" {
        // "A Common Cause" trashes itself on agent play (oracle: 96/96 corpus plays).
        if let Some(pos) = p.played.iter().rposition(|c| c.key == "seek_allies") {
            let trashed = p.played.remove(pos);
            p.trashed.push(trashed);
        }
    }
    let mut draws = card_draws;
    if draw_for_cost || draw_for_harvest {
        draws += 1;
    }
    if signet_draw && p.leader.as_deref() == Some("paul_atreides") {
        draws += 1;
    }
    let mut baron_signet_draw = false;
    if signet_draw {
        match p.leader.as_deref() {
            Some("count_ilban_richese") => p.resources.solari += 1,
            Some("countess_ariana_thorvald") => p.resources.water += 1,
            Some("earl_memnon_thorvald") => p.resources.spice += 1,
            Some("baron_vladimir_harkonnen") => {
                if p.resources.solari >= 1 {
                    p.resources.solari -= 1;
                    baron_signet_draw = true;
                }
            }
            _ => {}
        }
    }
    // Baron passive: first 4+ troop deployment in one turn grants chosen-faction influence
    // (native approximation: first two factions in rotation; documented divergence).
    let baron_due = p.leader.as_deref() == Some("baron_vladimir_harkonnen")
        && !state.baron_triggered
        && commits + gained >= 4;
    if baron_signet_draw {
        crate::phases::draw_intrigue(state, seat);
    }
    if baron_due {
        state.baron_triggered = true;
        for f in ["emperor", "fremen"] {
            crate::phases::gain_influence(state, seat, f, 1, "leader");
        }
    }
    for _ in 0..draws {
        crate::phases::draw_cards(state, seat, 1);
    }
    // Consume a pending bypass after it enabled this placement.
    if state.pending_bypass == Some((seat, 1)) || state.pending_bypass == Some((seat, 2)) {
        state.pending_bypass = None;
    }
    state
        .occupied
        .entry(space_key.clone())
        .or_default()
        .push(seat);
    Ok(())
}
