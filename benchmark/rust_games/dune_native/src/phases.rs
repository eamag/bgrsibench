//! Phase machinery beyond the agent placement slice: reveal, acquire chains, combat
//! intrigue, conflict resolution and reward choices, cleanup, endgame and terminal scoring.
//! Every rule here is derived from the oracle corpus (`data/oracle_sweep/`) and full-visibility
//! probes (`tools/probe_oracle.cjs`, mask 15); see the report for the evidence per rule.

use crate::rules::{self, LegalActions, REVEAL_ID};
use crate::state::{DuneState, PlayerState};
use crate::types::{CardDef, ConflictRank, Phase};

// ---- Native action-id layout (below the bridge-reserved snooper mark) ----
// Placements use rules::placement_id (at most 2^18). Reveal = 0x7000_0000.
pub const PASS_AGENT_TURN: u32 = 0x7000_0001;
pub const PASS_ACQUIRE: u32 = 0x7000_0002;
pub const PASS_COMBAT_INTRIGUE: u32 = 0x7000_0003;
pub const PASS_COMBAT_WIN_INTRIGUE: u32 = 0x7000_0004;
pub const PASS_ENDGAME_INTRIGUE: u32 = 0x7000_0005;
const SNOOPER_DRAW: u32 = 0x7000_0006;
const SNOOPER_TRASH: u32 = 0x7000_0007;
/// intrigue plays: base + hand_index * 0x1000 + variant (faction/option/trash combo index).
pub const INTRIGUE_BASE: u32 = 0x6800_0000;
/// acquire actions: base + source * 0x10000 + pile_index * 0x100 + variant.
pub const ACQUIRE_BASE: u32 = 0x6000_0000;
/// The same purchases with the card put on top of the deck (Recruitment Mission):
/// top base + source * 0x10000 + index. A range of its own, so bots built before these
/// moves existed never decode one as an ordinary acquire.
const ACQUIRE_TOP_BASE: u32 = 0x7800_0000;
/// conflict_reward combos: base + combo index.
pub const REWARD_BASE: u32 = 0x5000_0000;
/// test_response: base + hand card index (0xFF = lose_troop).
pub const TEST_BASE: u32 = 0x4000_0000;

const PASS_NAMES: &[(u32, &str)] = &[
    (PASS_AGENT_TURN, "pass_agent_turn"),
    (PASS_ACQUIRE, "pass_acquire"),
    (PASS_COMBAT_INTRIGUE, "pass_combat_intrigue"),
    (PASS_COMBAT_WIN_INTRIGUE, "pass_combat_win_intrigue"),
    (PASS_ENDGAME_INTRIGUE, "pass_endgame_intrigue"),
];

pub fn pass_name(id: u32) -> Option<&'static str> {
    PASS_NAMES.iter().find(|(i, _)| *i == id).map(|(_, n)| *n)
}

/// The four faction keys, in the oracle's alphabetical order.
pub const FACTIONS: [&str; 4] = ["bene_gesserit", "emperor", "fremen", "spacing_guild"];

// ---------------------------------------------------------------------------
// Intrigue timing (oracle-verified: card texts in the pack; plays in the corpus)
// ---------------------------------------------------------------------------

pub fn is_plot_timing(card: &CardDef) -> bool {
    matches!(
        card.key.as_str(),
        "bindu_suspension" | "bribery" | "bypass_protocol" | "calculated_hire" | "charisma"
            | "choam_shares" | "councilor_s_dispensation" | "dispatch_an_envoy" | "double_cross"
            | "favored_subject" | "guild_authorization" | "infiltrate" | "know_their_ways"
            | "poison_snooper" | "rapid_mobilization" | "recruitment_mission" | "refocus"
            | "reinforcements" | "secret_of_the_sisterhood"
            | "the_sleeper_must_awaken" | "urgent_mission" | "water_of_life"
            | "water_peddlers_union" | "windfall"
    )
}

/// "Plot or Reveal" cards are additionally playable inside the acquire chain.
pub fn is_plot_or_reveal(card: &CardDef) -> bool {
    matches!(card.key.as_str(), "charisma" | "recruitment_mission")
}

pub fn is_combat_timing(card: &CardDef) -> bool {
    matches!(
        card.key.as_str(),
        "allied_armada" | "ambush" | "master_tactician" | "private_army" | "staged_incident"
            | "tiebreaker"
    )
}

pub fn is_after_win(card: &CardDef) -> bool {
    matches!(card.key.as_str(), "to_the_victor" | "demand_respect")
}

pub fn is_endgame_timing(card: &CardDef) -> bool {
    matches!(
        card.key.as_str(),
        "corner_the_market" | "plans_within_plans" | "tiebreaker"
    ) && card.key != "tiebreaker" // tiebreaker's endgame half is passive; not playable there
}

// ---------------------------------------------------------------------------
// Legality
// ---------------------------------------------------------------------------

/// Legal actions for `seat` in the current phase (native action ids + engine actionStrings).
pub fn phase_actions(state: &DuneState, seat: usize) -> Result<LegalActions, String> {
    state.players.get(seat).ok_or("bad seat")?;
    if let Some(owner) = state.poison_snooper {
        if owner != seat {
            return Err("another seat has committed Poison Snooper".into());
        }
        return Ok(LegalActions {
            ids: vec![SNOOPER_DRAW, SNOOPER_TRASH],
            names: (0..2).map(|option| format!("intrigue(card=poison_snooper, mode=plot, option={option})")).collect(),
        });
    }
    let mut ids = Vec::new();
    let mut names = Vec::new();
    match state.phase {
        Phase::Agent => agent_turn_actions(state, seat, &mut ids, &mut names)?,
        Phase::Acquire => {
            acquire_actions(state, seat, &mut ids, &mut names);
            ids.push(PASS_ACQUIRE);
            names.push("pass_acquire".into());
        }
        Phase::CombatIntrigue => {
            intrigue_actions(state, seat, "combat", INTRIGUE_BASE, &mut ids, &mut names);
            ids.push(PASS_COMBAT_INTRIGUE);
            names.push("pass_combat_intrigue".into());
        }
        Phase::CombatWinIntrigue => {
            intrigue_actions(state, seat, "combat_win", INTRIGUE_BASE, &mut ids, &mut names);
            ids.push(PASS_COMBAT_WIN_INTRIGUE);
            names.push("pass_combat_win_intrigue".into());
        }
        Phase::ConflictReward => {
            conflict_reward_actions(state, seat, &mut ids, &mut names);
        }
        Phase::EndgameIntrigue => {
            intrigue_actions(state, seat, "endgame", INTRIGUE_BASE, &mut ids, &mut names);
            ids.push(PASS_ENDGAME_INTRIGUE);
            names.push("pass_endgame_intrigue".into());
        }
        Phase::LeaderSetup | Phase::Unknown => {
            return Err(format!("no native actions in phase {:?}", state.phase));
        }
    }
    if ids.is_empty() {
        return Err(format!(
            "no legal actions for seat {seat} in phase {:?} (round {})",
            state.phase, state.round
        ));
    }
    Ok(LegalActions { ids, names })
}

/// The acting seat's agent-phase decision set (turn model oracle-verified on fixtures
/// seed_42_step15/16/29/30_after): fresh turn = placements + plots + reveal + pass;
/// after a placement this turn = plots + pass only.
fn agent_turn_actions(
    state: &DuneState,
    seat: usize,
    ids: &mut Vec<u32>,
    names: &mut Vec<String>,
) -> Result<(), String> {
    let p = &state.players[seat];
    if p.revealed_round {
        return Ok(());
    }
    if !state.turn_placed && p.agents.placed < p.agents.max {
        let legal = rules::agent_phase_actions(state, seat)?;
        ids.extend(legal.ids);
        names.extend(legal.names);
    }
    intrigue_actions(state, seat, "plot", INTRIGUE_BASE, ids, names);
    if state.turn_placed {
        ids.push(PASS_AGENT_TURN);
        names.push("pass_agent_turn".into());
    } else if !ids.contains(&REVEAL_ID) {
        ids.push(REVEAL_ID);
        names.push("reveal".into());
    }
    if !p.deck.is_empty() && p.intrigue.iter().any(|card| card.key == "poison_snooper") {
        ids.push(crate::SNOOPER_COMMIT_ID);
        names.push("commit_poison_snooper".into());
    }
    Ok(())
}

/// Enumerate `mode`-timing intrigue plays from the seat's intrigue hand.
fn intrigue_actions(
    state: &DuneState,
    seat: usize,
    mode: &str,
    base: u32,
    ids: &mut Vec<u32>,
    names: &mut Vec<String>,
) {
    let p = &state.players[seat];
    for (idx, card) in p.intrigue.iter().enumerate() {
        let playable = match mode {
            "plot" => is_plot_timing(card),
            "combat" => is_combat_timing(card),
            "combat_win" => is_after_win(card),
            "endgame" => is_endgame_timing(card),
            "acquire" => is_plot_or_reveal(card),
            _ => false,
        };
        if !playable || card.key == "poison_snooper" {
            continue;
        }
        let variants = intrigue_variants(state, seat, card, mode);
        for (v, suffix) in variants {
            ids.push(base + (idx as u32) * 0x1000 + v);
            names.push(format!("intrigue(card={}, mode={}{})", card.key, mode_mode(mode), suffix));
        }
    }
}

fn mode_mode(mode: &str) -> &str {
    match mode {
        "combat_win" => "combat",
        _ => mode,
    }
}

/// Choice-bearing intrigue plays enumerate one action per choice value
/// (oracle actionStrings: `faction=`, `option=`, `troops=`). Cards with costs are only
/// offered when the seat can pay (parity with the engine's own affordability filter).
fn intrigue_variants(
    state: &DuneState,
    seat: usize,
    card: &CardDef,
    mode: &str,
) -> Vec<(u32, String)> {
    let p = &state.players[seat];
    let affordable = match card.key.as_str() {
        "bribery" => p.resources.solari >= 2,
        "choam_shares" => p.resources.solari >= 7,
        "the_sleeper_must_awaken" => p.resources.spice >= 4,
        "water_of_life" => p.resources.water >= 1 && p.resources.spice >= 1,
        "reinforcements" => p.resources.solari >= 3,
        "calculated_hire" => p.resources.spice >= 1,
        "double_cross" => p.resources.solari >= 1,
        "staged_incident" => p.troops.conflict >= 3,
        "private_army" => p.resources.spice >= 2,
        "allied_armada" => {
            p.resources.spice >= 2 && p.alliances.values().any(|b| *b)
        }
        "councilor_s_dispensation" => p.agents.high_council,
        "demand_respect" => true,
        "urgent_mission" => state
            .occupied
            .values()
            .any(|seats| seats.contains(&seat)),
        "master_tactician" => true,
        _ => true,
    };
    if !affordable {
        return Vec::new();
    }
    match card.key.as_str() {
        // Choose a faction to gain influence with.
        "bribery" | "demand_respect" => FACTIONS
            .iter()
            .enumerate()
            .map(|(i, f)| (i as u32, format!(", faction={f}")))
            .collect(),
        // +3 swords is option=0; retreating k troops is option=1, troops=k, one action
        // per k in 1..=min(3, conflict troops) (seed_42_step82_after.json).
        "master_tactician" if mode == "combat" => {
            let mut v = vec![(0u32, ", option=0".to_string())];
            for k in 1..=p.troops.conflict.min(3) {
                v.push((k, format!(", option=1, troops={k}")));
            }
            v
        }
        // Recall one placed agent (space= choice); enumerate free spaces of this seat.
        "urgent_mission" => state
            .occupied
            .iter()
            .filter(|(_, seats)| seats.contains(&seat))
            .enumerate()
            .map(|(i, (k, _))| (i as u32, format!(", space={k}")))
            .collect(),
        // Rapid mobilization moves 0..=garrison troops to the conflict.
        "rapid_mobilization" => (0..=p.troops.garrison)
            .map(|k| (k, if k == 0 { String::new() } else { format!(", troops={k}") }))
            .collect(),
        // Double cross removes up to `k` enemy troops (one per copy); single removal here.
        "double_cross" => vec![(0, String::new())],
        _ => vec![(0, String::new())],
    }
}

/// Acquire-chain actions: row and reserve cards affordable with remaining persuasion,
/// plus "Plot or Reveal" intrigues (oracle: seed_42_step68 area, seed_7 plot-at-acquire).
fn acquire_actions(state: &DuneState, seat: usize, ids: &mut Vec<u32>, names: &mut Vec<String>) {
    let p = &state.players[seat];
    for (i, card) in state.imperium_row.iter().enumerate() {
        if card.acquire_cost <= p.reveal.remaining_persuasion {
            ids.push(ACQUIRE_BASE + i as u32);
            names.push(format!("acquire(source=row, card={}, row={i})", card.key));
        }
    }
    for (i, pile) in state.reserves.iter().enumerate() {
        // Oracle: cost-0 reserve piles are never offered as acquires (corpus: 0 foldspace
        // acquires in 6,029 decisions); the_spice_must_flow appears only when affordable.
        if pile.count > 0
            && pile.card.acquire_cost > 0
            && pile.card.acquire_cost <= p.reveal.remaining_persuasion
        {
            ids.push(ACQUIRE_BASE + 0x1_0000 + i as u32);
            names.push(format!("acquire(source=reserve, card={})", pile.card.key));
        }
    }
    if p.reveal.top_deck {
        // Oracle (seed_10 step 66 on): every purchase has both forms for the rest of the turn.
        for i in 0..ids.len() {
            ids.push(ids[i] - ACQUIRE_BASE + ACQUIRE_TOP_BASE);
            names.push(format!("{}, to_top_deck)", names[i].trim_end_matches(')')));
        }
    }
    intrigue_actions(state, seat, "acquire", INTRIGUE_BASE, ids, names);
}

/// Conflict reward choices for the pending winner (oracle: one decision per winner that
/// enumerates every combination of the reward's faction/option/trash choices).
fn conflict_reward_actions(state: &DuneState, seat: usize, ids: &mut Vec<u32>, names: &mut Vec<String>) {
    let Some(reward) = pending_reward(state, seat) else {
        return;
    };
    let p = &state.players[seat];
    for (index, choice) in conflict_choices(reward, p).into_iter().enumerate() {
        let factions = choice.factions.join(", ");
        let options = choice.options.iter().map(u32::to_string).collect::<Vec<_>>().join(", ");
        let trash = choice.trash.iter().map(|target| target.card(p).key.as_str())
            .collect::<Vec<_>>().join(", ");
        ids.push(REWARD_BASE + index as u32);
        names.push(format!("conflict_reward(factions=[{factions}], options=[{options}], trash=[{trash}])"));
    }
}

fn pending_reward(state: &DuneState, seat: usize) -> Option<&ConflictRank> {
    let (_, rank) = state.reward_queue.iter().find(|(player, _)| *player == seat)?;
    state.current_conflict.as_ref()?.rewards.get(rank - 1)
}

#[derive(Clone, Copy, PartialEq)]
enum ConflictTrash {
    Hand(usize),
    Discard(usize),
}

impl ConflictTrash {
    fn card(self, player: &PlayerState) -> &CardDef {
        match self {
            Self::Hand(index) => &player.hand[index],
            Self::Discard(index) => &player.discard[index],
        }
    }
}

struct ConflictChoice {
    factions: Vec<&'static str>,
    options: Vec<u32>,
    trash: Vec<ConflictTrash>,
}

fn conflict_choices(reward: &ConflictRank, player: &PlayerState) -> Vec<ConflictChoice> {
    let factions = combos(&FACTIONS, reward.faction_choices as usize);
    let options = combos(&(0..reward.choice_option_count).collect::<Vec<_>>(), reward.choice_choose as usize);
    let mut targets = Vec::new();
    if reward.trash_cards > 0 {
        let mut seen = std::collections::BTreeSet::new();
        targets.extend((0..player.hand.len()).map(ConflictTrash::Hand)
            .chain((0..player.discard.len()).map(ConflictTrash::Discard))
            .filter(|target| seen.insert(&target.card(player).key)));
    }
    let trashes = combos(&targets, targets.len().min(reward.trash_cards as usize));
    let mut choices = Vec::new();
    for f in &factions {
        for o in &options {
            for t in &trashes {
                choices.push(ConflictChoice { factions: f.clone(), options: o.clone(), trash: t.clone() });
            }
        }
    }
    choices
}

/// k-combinations with order, as the oracle enumerates them.
fn combos<T: Copy + PartialEq>(items: &[T], k: usize) -> Vec<Vec<T>> {
    if k == 0 {
        return vec![vec![]];
    }
    let mut out = Vec::new();
    for i in 0..items.len() {
        for mut tail in combos(&items[i + 1..], k - 1) {
            let mut head = vec![items[i]];
            head.append(&mut tail);
            out.push(head);
        }
    }
    out
}

// ---------------------------------------------------------------------------
// Influence, VP and alliance thresholds (oracle-verified thresholds: 2 and 4)
// ---------------------------------------------------------------------------

/// Grant `amount` influence with `faction`, applying the threshold VP rules:
/// influence >= 2 grants +1 VP (attributed to `source`), >= 4 an additional alliance VP;
/// dropping below a threshold removes it again (oracle: rand42 step220 / rand99 step210).
pub fn gain_influence(state: &mut DuneState, seat: usize, faction: &str, amount: u32, source: &str) {
    let p = &mut state.players[seat];
    let before = *p.influence.get(faction).unwrap_or(&0);
    let after = before + amount;
    p.influence.insert(faction.to_string(), after);
    if before < 2 && after >= 2 {
        p.vp += 1;
        if let Some(src) = p.vp_source_mut(source) {
            *src += 1;
        }
    }
    if before < 4 && after >= 4 {
        p.alliances.insert(faction.to_string(), true);
        p.vp += 1;
        p.vp_sources.alliance += 1;
    }
}

pub fn lose_influence(state: &mut DuneState, seat: usize, faction: &str, amount: u32, source: &str) {
    let p = &mut state.players[seat];
    let before = *p.influence.get(faction).unwrap_or(&0);
    let after = before.saturating_sub(amount);
    p.influence.insert(faction.to_string(), after);
    if before >= 2 && after < 2 {
        p.vp = p.vp.saturating_sub(1);
        let src = p.vp_source_mut(source).unwrap();
        *src = src.saturating_sub(1);
    }
    if before >= 4 && after < 4 {
        p.alliances.insert(faction.to_string(), false);
        p.vp = p.vp.saturating_sub(1);
        p.vp_sources.alliance = p.vp_sources.alliance.saturating_sub(1);
    }
}

/// Recruit up to `want` troops from supply into the garrison.
pub fn recruit(p: &mut PlayerState, want: u32) -> u32 {
    let gained = want.min(p.troops.supply);
    p.troops.garrison += gained;
    p.troops.supply -= gained;
    gained
}

/// Draw `want` cards (deck reshuffles discard when exhausted; oracle seed_42 cleanup trace).
pub fn draw_cards(state: &mut DuneState, seat: usize, want: u32) -> u32 {
    let mut drawn = 0u32;
    for _ in 0..want {
        let p = &mut state.players[seat];
        if p.deck.is_empty() {
            if p.discard.is_empty() {
                break;
            }
            let mut discard = std::mem::take(&mut p.discard);
            state.rng.shuffle(&mut discard);
            p.deck = discard;
        }
        let p = &mut state.players[seat];
        if let Some(card) = p.deck.pop() {
            p.hand.push(card);
            drawn += 1;
        }
    }
    drawn
}

/// Draw an intrigue card from the shared deck into the seat's intrigue hand.
pub fn draw_intrigue(state: &mut DuneState, seat: usize) -> bool {
    let Some(card) = state.intrigue_deck.pop() else {
        return false;
    };
    state.players[seat].intrigue.push(card);
    state.players[seat].resources.intrigue += 1;
    true
}

/// Acquire a card into the discard pile (row or reserve pile) with its acquire effects.
pub fn acquire_card(state: &mut DuneState, seat: usize, card: CardDef, source: &str) {
    let p = &mut state.players[seat];
    p.discard.push(card.clone());
    p.reveal.remaining_persuasion = p.reveal.remaining_persuasion.saturating_sub(card.acquire_cost);
    // Acquire effects (oracle: the_spice_must_flow +1 VP; liet_kynes +1 emperor;
    // choam_directorship +1 with each faction; lady_jessica +1 chosen faction).
    match card.key.as_str() {
        "the_spice_must_flow" => {
            let p = &mut state.players[seat];
            p.vp += 1;
            p.vp_sources.spice_must_flow += 1;
        }
        "liet_kynes" => gain_influence(state, seat, "emperor", 1, "card_acquisition"),
        "choam_directorship" => {
            for f in FACTIONS {
                gain_influence(state, seat, f, 1, "card_acquisition");
            }
        }
        "lady_jessica" => {
            // chosen faction: native policy picks the first (documented approximation).
            gain_influence(state, seat, FACTIONS[0], 1, "card_acquisition");
        }
        _ => {}
    }
    let _ = source;
}

// ---------------------------------------------------------------------------
// Applying actions
// ---------------------------------------------------------------------------

pub fn apply_phase_action(state: &mut DuneState, seat: usize, action: u32) -> Result<(), String> {
    let legal = phase_actions(state, seat)?;
    if !legal.ids.contains(&action) {
        return Err(format!("illegal action {action} for seat {seat}"));
    }
    if action == crate::SNOOPER_COMMIT_ID {
        state.poison_snooper = Some(seat);
        return Ok(());
    }
    if matches!(action, SNOOPER_DRAW | SNOOPER_TRASH) {
        let p = &mut state.players[seat];
        let index = p.intrigue.iter().position(|card| card.key == "poison_snooper")
            .ok_or("Poison Snooper is missing from the acting seat's hand")?;
        let top = p.deck.pop().ok_or("Poison Snooper requires a top card")?;
        spend_intrigue(p, index);
        if action == SNOOPER_DRAW {
            p.hand.push(top);
        } else {
            p.trashed.push(top);
        }
        state.spent_intrigues.push("poison_snooper".into());
        state.poison_snooper = None;
        return Ok(());
    }
    match state.phase {
        Phase::Agent => apply_agent_phase(state, seat, action),
        Phase::Acquire => apply_acquire(state, seat, action),
        Phase::CombatIntrigue | Phase::CombatWinIntrigue | Phase::EndgameIntrigue => {
            if let Some(name) = pass_name(action) {
                apply_pass(state, seat, name)
            } else {
                apply_intrigue(state, seat, action)
            }
        }
        Phase::ConflictReward => apply_conflict_reward(state, seat, action),
        Phase::LeaderSetup | Phase::Unknown => Err("no applyable action in this phase".into()),
    }
}

fn apply_agent_phase(state: &mut DuneState, seat: usize, action: u32) -> Result<(), String> {
    if action == REVEAL_ID {
        apply_reveal(state, seat)?;
        return Ok(());
    }
    if action == PASS_AGENT_TURN {
        state.turn_placed = false;
        state.turn_seat = next_seat(state, seat);
        return Ok(());
    }
    if (INTRIGUE_BASE..REVEAL_ID).contains(&action) {
        apply_intrigue(state, seat, action)?;
        return Ok(());
    }
    rules::apply_agent_action(state, seat, action)?;
    // A placement ends the turn unless the seat holds plot-timing intrigue
    // (oracle fixtures seed_42_step15/16_after).
    state.turn_placed = true;
    if !state.players[seat].intrigue.iter().any(is_plot_timing) {
        state.turn_placed = false;
        state.turn_seat = next_seat(state, seat);
    }
    Ok(())
}

/// Reveal: the remaining hand scores (persuasion/swords/rewards — oracle seed_42: the
/// played-this-round cards do NOT score), then moves to `played`, and the acquire
/// chain opens with the scored persuasion budget.
pub fn apply_reveal(state: &mut DuneState, seat: usize) -> Result<(), String> {
    let p = &mut state.players[seat];
    if p.revealed_round {
        return Err("seat already revealed this round".into());
    }
    let hand = std::mem::take(&mut p.hand);
    // "Plot or Reveal" intrigues played before the reveal have already added to the pool.
    let persuasion = p.reveal.remaining_persuasion
        + hand.iter().map(|c| c.reveal_persuasion).sum::<u32>();
    let swords: u32 = hand.iter().map(|c| c.reveal_swords).sum();
    let solari: u32 = hand.iter().map(|c| c.reveal_rewards.solari).sum();
    let spice: u32 = hand.iter().map(|c| c.reveal_rewards.spice).sum();
    let water: u32 = hand.iter().map(|c| c.reveal_rewards.water).sum();
    let troops: u32 = hand.iter().map(|c| c.reveal_rewards.troops).sum();
    p.reveal = crate::types::RevealState {
        done: true,
        persuasion,
        preview_persuasion: None,
        remaining_persuasion: persuasion,
        swords,
        top_deck: p.reveal.top_deck,
    };
    p.reveal_cards = hand.clone();
    p.played.extend(hand);
    p.revealed_round = true;
    p.resources.solari += solari;
    p.resources.spice += spice;
    p.resources.water += water;
    if troops > 0 {
        recruit(p, troops);
    }
    state.phase = Phase::Acquire;
    state.current = Some(seat);
    Ok(())
}

fn next_seat(state: &DuneState, seat: usize) -> usize {
    let rotation = state.seat_rotation();
    let pos = rotation.iter().position(|s| *s == seat).unwrap_or(0);
    rotation[(pos + 1) % 4]
}

fn apply_acquire(state: &mut DuneState, seat: usize, action: u32) -> Result<(), String> {
    if action == PASS_ACQUIRE {
        // The seat's played cards fold into the discard (oracle seed_42 steps 6-8).
        let p = &mut state.players[seat];
        let played = std::mem::take(&mut p.played);
        p.discard.extend(played);
        state.phase = Phase::Agent;
        state.turn_seat = next_seat(state, seat);
        state.turn_placed = false;
        return Ok(());
    }
    let to_top = (ACQUIRE_TOP_BASE..ACQUIRE_TOP_BASE + 0x2_0000).contains(&action);
    let action = if to_top { action - ACQUIRE_TOP_BASE + ACQUIRE_BASE } else { action };
    if (ACQUIRE_BASE..0x6800_0000).contains(&action) {
        let source = (action - ACQUIRE_BASE) / 0x1_0000;
        let idx = ((action - ACQUIRE_BASE) % 0x1_0000) as usize;
        if source == 0 {
            if idx >= state.imperium_row.len() {
                return Err("acquire row index out of range".into());
            }
            let card = state.imperium_row.remove(idx);
            // Refill the row from the draw pile (oracle: row stays five cards).
            if let Some(top) = state.imperium_deck.pop() {
                state.imperium_row.push(top);
            } else if !state.imperium_discard.is_empty() {
                let mut pile = std::mem::take(&mut state.imperium_discard);
                state.rng.shuffle(&mut pile);
                if let Some(top) = pile.pop() {
                    state.imperium_row.push(top);
                    state.imperium_discard = pile;
                }
            }
            acquire_card(state, seat, card, "row");
        } else {
            let pile_idx = idx;
            if pile_idx >= state.reserves.len() || state.reserves[pile_idx].count == 0 {
                return Err("acquire reserve pile empty".into());
            }
            state.reserves[pile_idx].count -= 1;
            let card = state.reserves[pile_idx].card.clone();
            acquire_card(state, seat, card, "reserve");
        }
        if to_top {
            let p = &mut state.players[seat];
            if let Some(card) = p.discard.pop() {
                p.deck.push(card);
            }
        }
        return Ok(());
    }
    if (INTRIGUE_BASE..REVEAL_ID).contains(&action) {
        return apply_intrigue(state, seat, action);
    }
    Err(format!("unknown acquire action {action}"))
}

fn apply_pass(state: &mut DuneState, seat: usize, name: &str) -> Result<(), String> {
    match name {
        "pass_combat_intrigue" => {
            if let Some(pos) = state.combat_queue.iter().position(|s| *s == seat) {
                state.combat_queue.remove(pos);
            }
        }
        "pass_combat_win_intrigue" => {
            if let Some(pos) = state.win_queue.iter().position(|s| *s == seat) {
                state.win_queue.remove(pos);
            }
        }
        "pass_endgame_intrigue" => {
            if let Some(pos) = state.endgame_queue.iter().position(|s| *s == seat) {
                state.endgame_queue.remove(pos);
            }
        }
        _ => return Err(format!("unexpected pass {name}")),
    }
    Ok(())
}

fn decode_intrigue(action: u32) -> (usize, u32) {
    let v = action - INTRIGUE_BASE;
    ((v / 0x1000) as usize, v % 0x1000)
}

fn spend_intrigue(player: &mut PlayerState, index: usize) {
    player.intrigue.remove(index);
    player.resources.intrigue = player.resources.intrigue.saturating_sub(1);
}

fn apply_intrigue(state: &mut DuneState, seat: usize, action: u32) -> Result<(), String> {
    let (idx, variant) = decode_intrigue(action);
    let p = &state.players[seat];
    let Some(card) = p.intrigue.get(idx).cloned() else {
        return Err("intrigue index out of range".into());
    };
    let key = card.key.clone();
    spend_intrigue(&mut state.players[seat], idx);
    state.spent_intrigues.push(key.clone());
    let p = &mut state.players[seat];
    let prefix = match state.phase {
        Phase::CombatIntrigue | Phase::CombatWinIntrigue => "combat",
        Phase::EndgameIntrigue => "endgame",
        _ => "plot",
    };
    let _ = prefix;
    match key.as_str() {
        "windfall" => p.resources.solari += 2,
        "water_peddlers_union" => p.resources.water += 1,
        "favored_subject" => gain_influence(state, seat, "emperor", 1, "intrigue"),
        "guild_authorization" => gain_influence(state, seat, "spacing_guild", 1, "intrigue"),
        "know_their_ways" => gain_influence(state, seat, "fremen", 1, "intrigue"),
        "secret_of_the_sisterhood" => gain_influence(state, seat, "bene_gesserit", 1, "intrigue"),
        "bribery" => {
            let affordable = p.resources.solari >= 2;
            if !affordable {
                return Err("bribery requires 2 solari".into());
            }
            p.resources.solari -= 2;
            let _ = p;
            let f = FACTIONS[variant as usize % 4];
            gain_influence(state, seat, f, 1, "intrigue");
        }
        "choam_shares" => {
            if p.resources.solari >= 7 {
                p.resources.solari -= 7;
                p.vp += 1;
                p.vp_sources.intrigue += 1;
            } else {
                return Err("choam_shares requires 7 solari".into());
            }
        }
        "the_sleeper_must_awaken" => {
            if p.resources.spice >= 4 {
                p.resources.spice -= 4;
                p.vp += 1;
                p.vp_sources.intrigue += 1;
            } else {
                return Err("the_sleeper_must_awaken requires 4 spice".into());
            }
        }
        "water_of_life" => {
            if p.resources.water >= 1 && p.resources.spice >= 1 {
                p.resources.water -= 1;
                p.resources.spice -= 1;
                draw_cards(state, seat, 3);
            } else {
                return Err("water_of_life requires 1 water and 1 spice".into());
            }
        }
        "refocus" => {
            let mut discard = std::mem::take(&mut p.discard);
            state.rng.shuffle(&mut discard);
            p.deck.extend(discard);
            let _ = p;
            draw_cards(state, seat, 1);
        }
        "bindu_suspension" => {
            let _ = p;
            draw_cards(state, seat, 1);
            state.turn_placed = false;
            state.turn_seat = next_seat(state, seat);
            return Ok(());
        }
        "charisma" => {
            state.players[seat].reveal.remaining_persuasion += 2;
        }
        "recruitment_mission" => {
            state.players[seat].reveal.remaining_persuasion += 1;
            state.players[seat].reveal.top_deck = true;
        }
        "ambush" => {
            if state.phase == Phase::CombatIntrigue {
                state.players[seat].reveal.swords += 4;
            }
        }
        "tiebreaker" => {
            if state.phase == Phase::CombatIntrigue {
                state.players[seat].reveal.swords += 2;
            }
        }
        "private_army" => {
            if state.phase == Phase::CombatIntrigue && p.resources.spice >= 2 {
                p.resources.spice -= 2;
                state.players[seat].reveal.swords += 5;
            } else if state.phase != Phase::CombatIntrigue {
                return Err("private_army is combat timing".into());
            } else {
                return Err("private_army requires 2 spice".into());
            }
        }
        "allied_armada" => {
            let holds_alliance = p.alliances.values().any(|b| *b);
            let in_combat = state.phase == Phase::CombatIntrigue;
            let has_spice = p.resources.spice >= 2;
            if !in_combat || !holds_alliance {
                return Err("allied_armada requires an alliance in combat".into());
            }
            if !has_spice {
                return Err("allied_armada requires 2 spice".into());
            }
            let _ = p;
            let p = &mut state.players[seat];
            p.resources.spice -= 2;
            p.reveal.swords += 7;
        }
        "master_tactician" => {
            if state.phase == Phase::CombatIntrigue {
                if variant == 0 {
                    state.players[seat].reveal.swords += 3;
                } else {
                    let k = variant.min(state.players[seat].troops.conflict);
                    let p = &mut state.players[seat];
                    p.troops.conflict -= k;
                    p.troops.supply += k;
                }
            }
        }
        "staged_incident" => {
            let p = &mut state.players[seat];
            if p.troops.conflict < 3 {
                return Err("staged_incident requires 3 troops in the conflict".into());
            }
            p.troops.conflict -= 3;
            p.troops.supply += 3;
            p.vp += 1;
            p.vp_sources.intrigue += 1;
        }
        "double_cross" => {
            let affordable = p.resources.solari >= 1;
            if !affordable {
                return Err("double_cross requires 1 solari".into());
            }
            let _ = p;
            let target = (seat + 1) % 4;
            let q = &mut state.players[target];
            q.troops.conflict = q.troops.conflict.saturating_sub(1);
            let p = &mut state.players[seat];
            p.resources.solari -= 1;
            let deploy = recruit(p, 1);
            p.troops.garrison = p.troops.garrison.saturating_sub(deploy);
            p.troops.conflict += deploy;
        }
        "rapid_mobilization" => {
            let k = variant.min(state.players[seat].troops.garrison);
            let p = &mut state.players[seat];
            p.troops.garrison -= k;
            p.troops.conflict += k;
        }
        "reinforcements" => {
            let p = &mut state.players[seat];
            if p.resources.solari < 3 {
                return Err("reinforcements requires 3 solari".into());
            }
            p.resources.solari -= 3;
            recruit(p, 3);
        }
        "to_the_victor" => {
            let p = &mut state.players[seat];
            p.resources.spice += 3;
        }
        "demand_respect" => {
            let f = FACTIONS[variant as usize % 4];
            let has_spice = p.resources.spice >= 2;
            let _ = p;
            if has_spice {
                state.players[seat].resources.spice -= 2;
                gain_influence(state, seat, f, 2, "intrigue");
            } else {
                gain_influence(state, seat, f, 1, "intrigue");
            }
        }
        "corner_the_market" => {
            let p = &mut state.players[seat];
            let gained = p.resources.solari / 10;
            p.vp += gained;
            p.vp_sources.intrigue += gained;
        }
        "plans_within_plans" => {
            let p = &mut state.players[seat];
            let gained = (p.intrigue.len().max(1) / 2) as u32;
            p.vp += gained;
            p.vp_sources.intrigue += gained;
        }
        "calculated_hire" => {
            let p = &mut state.players[seat];
            if p.resources.spice < 1 {
                return Err("calculated_hire requires 1 spice".into());
            }
            p.resources.spice -= 1;
            p.agents.temporary_mentat = true;
            p.agents.max += 1;
        }
        "councilor_s_dispensation" => {
            if state.players[seat].agents.high_council {
                state.players[seat].resources.spice += 2;
            }
        }
        "infiltrate" | "dispatch_an_envoy" => {
            // Next-agent bypass flags; the native agent filter reads these (approximation:
            // the bypass is consumed by the next placement).
            let flag = if key == "infiltrate" { 1 } else { 2 };
            state.players[seat].agents.placed |= 0;
            state.players[seat].reveal.preview_persuasion = None;
            state.pending_bypass = Some((seat, flag));
        }
        "urgent_mission" => {
            // Recall the chosen placed agent (native: last placed space of this seat).
            let own: Vec<String> = state
                .occupied
                .iter()
                .filter(|(_, seats)| seats.contains(&seat))
                .map(|(k, _)| k.clone())
                .collect();
            if let Some(space) = own.get(variant as usize % own.len().max(1)).cloned() {
                if let Some(seats) = state.occupied.get_mut(&space) {
                    seats.retain(|s| *s != seat);
                }
                state.players[seat].agents.placed = state.players[seat].agents.placed.saturating_sub(1);
            }
        }
        "bypass_protocol" => {
            let p = &state.players[seat];
            let budget = if p.resources.spice >= 2 { 5 } else { 3 };
            let affordable: Option<usize> = state
                .imperium_row
                .iter()
                .enumerate()
                .find(|(_, c)| c.acquire_cost <= budget)
                .map(|(i, _)| i);
            if let Some(row_idx) = affordable {
                let card = state.imperium_row.remove(row_idx);
                if let Some(top) = state.imperium_deck.pop() {
                    state.imperium_row.push(top);
                }
                if budget == 5 {
                    state.players[seat].resources.spice -= 2;
                }
                // to the top of the deck
                let p = &mut state.players[seat];
                p.deck.push(card);
            }
        }
        _ => {
            // Unimplemented effects still consume the card (legality parity first).
        }
    }
    // Combat-phase plays may continue until the seat passes; plot plays keep the turn.
    // A combat-phase play leaves the seat in the queue unless it holds no further
    // relevant intrigue; the iterative driver re-prompts otherwise.
    if matches!(state.phase, Phase::CombatIntrigue | Phase::CombatWinIntrigue | Phase::EndgameIntrigue) {
        let holds = {
            let p = &state.players[seat];
            match state.phase {
                Phase::CombatIntrigue => p.intrigue.iter().any(is_combat_timing),
                Phase::CombatWinIntrigue => p.intrigue.iter().any(is_after_win),
                Phase::EndgameIntrigue => p.intrigue.iter().any(is_endgame_timing),
                _ => false,
            }
        };
        if !holds {
            match state.phase {
                Phase::CombatIntrigue => state.combat_queue.retain(|s| *s != seat),
                Phase::CombatWinIntrigue => state.win_queue.retain(|s| *s != seat),
                Phase::EndgameIntrigue => state.endgame_queue.retain(|s| *s != seat),
                _ => {}
            }
        }
    }
    Ok(())
}

// ---------------------------------------------------------------------------
// Conflict resolution, cleanup, endgame (oracle-verified on rand13/42 traces + corpus)
// ---------------------------------------------------------------------------

fn apply_conflict_reward(state: &mut DuneState, seat: usize, action: u32) -> Result<(), String> {
    let mut reward = pending_reward(state, seat).cloned().ok_or("no pending conflict reward for this seat")?;
    let choice = conflict_choices(&reward, &state.players[seat]).into_iter()
        .nth((action - REWARD_BASE) as usize).ok_or("conflict reward combo out of range")?;
    let conflict = state.current_conflict.as_ref().expect("conflict present");
    for option in choice.options {
        match (conflict.key.as_str(), option) {
            ("battle_for_arrakeen" | "cloak_and_dagger", 0) => reward.intrigue += 1,
            ("battle_for_arrakeen", 1) => reward.spice += 2,
            ("battle_for_arrakeen", 2) => reward.solari += 3,
            ("cloak_and_dagger", 1) => reward.spice += 1,
            (key, option) => return Err(format!("unsupported conflict choice {key} option {option}")),
        }
    }
    // Apply the whole reward (choice and non-choice parts together — oracle rand13 step 27:
    // a choice-bearing rank-1 reward lands fully at the choice decision).
    grant_conflict_reward(state, seat, &reward);
    for faction in choice.factions {
        gain_influence(state, seat, faction, reward.faction_influence_amount, "combat_influence");
    }
    let p = &mut state.players[seat];
    // Reverse the selected indices, so removing a card cannot shift the next target in its pile.
    for target in choice.trash.into_iter().rev() {
        let card = match target {
            ConflictTrash::Hand(index) => p.hand.remove(index),
            ConflictTrash::Discard(index) => p.discard.remove(index),
        };
        p.trashed.push(card);
    }
    state.reward_queue.retain(|(s, _)| *s != seat);
    Ok(())
}

fn grant_conflict_reward(state: &mut DuneState, seat: usize, reward: &ConflictRank) {
    let p = &mut state.players[seat];
    p.vp += reward.vp;
    p.vp_sources.combat += reward.vp;
    p.resources.solari += reward.solari;
    p.resources.spice += reward.spice;
    p.resources.water += reward.water;
    if reward.troops > 0 {
        recruit(p, reward.troops);
    }
    for _ in 0..reward.intrigue {
        draw_intrigue(state, seat);
    }
    if reward.mentat_next_round {
        state.players[seat].agents.temporary_mentat = true;
    }
}

fn conflict_ranks(state: &DuneState) -> Vec<(usize, usize)> {
    let mut ranked: Vec<(usize, u32)> = state
        .players
        .iter()
        .enumerate()
        .filter(|(_, p)| p.troops.conflict > 0)
        .map(|(i, p)| (i, p.combat_strength()))
        .collect();
    ranked.sort_by(|a, b| b.1.cmp(&a.1).then(a.0.cmp(&b.0)));
    let mut ranks = Vec::new();
    let mut position = 0;
    for group in ranked.chunk_by(|a, b| a.1 == b.1) {
        // Every tied seat drops one place. Lower groups start after all tied seats.
        let rank = position + if group.len() > 1 { 2 } else { 1 };
        ranks.extend(group.iter().map(|(seat, _)| (*seat, rank)));
        position += group.len();
    }
    ranks
}

/// Resolve the round's conflict and queue choices after granting automatic rewards.
pub fn resolve_conflict(state: &mut DuneState) {
    let conflict = state.current_conflict.clone().expect("conflict present");
    state.reward_queue.clear();
    for (seat, rank) in conflict_ranks(state) {
        let Some(reward) = conflict.rewards.get(rank - 1) else {
            break;
        };
        let needs_choice = reward.faction_choices > 0
            || reward.trash_cards > 0
            || reward.choice_option_count > 0;
        if needs_choice {
            state.reward_queue.push((seat, rank));
            continue;
        }
        grant_conflict_reward(state, seat, reward);
    }
}

/// The winners of the round's conflict (rank-1 seats after resolution).
fn conflict_winners(state: &DuneState) -> Vec<usize> {
    conflict_ranks(state).into_iter().filter_map(|(seat, rank)| (rank == 1).then_some(seat)).collect()
}

/// Keep the current decision and sample the remaining intrigue decisions in rotation order.
pub(crate) fn resample_intrigue_queue(state: &mut DuneState) {
    let Some(acting) = state.current else { return };
    let remaining = state.seat_rotation().into_iter().skip_while(|&seat| seat != acting);
    state.combat_queue = match state.phase {
        Phase::CombatIntrigue => remaining.clone().filter(|&seat| {
            seat == acting || state.players[seat].intrigue.iter().any(is_combat_timing)
        }).collect(),
        _ => Vec::new(),
    };
    state.win_queue = match state.phase {
        Phase::CombatWinIntrigue => {
            let winners = conflict_winners(state);
            remaining.clone().filter(|&seat| {
                seat == acting || (winners.contains(&seat) && state.players[seat].intrigue.iter().any(is_after_win))
            }).collect()
        }
        _ => Vec::new(),
    };
    state.endgame_queue = match state.phase {
        Phase::EndgameIntrigue => remaining.filter(|&seat| {
            seat == acting || state.players[seat].intrigue.iter().any(is_endgame_timing)
        }).collect(),
        _ => Vec::new(),
    };
}

/// Round cleanup (oracle seed_42 steps 13->14 diff): troops return to supply, reveal and
/// agents reset, hands redraw five, first player rotates, the next conflict is revealed.
pub fn cleanup_round(state: &mut DuneState) {
    for seat in 0..4 {
        let p = &mut state.players[seat];
        let returning = p.troops.conflict;
        p.troops.conflict = 0;
        p.troops.strength = 0;
        p.troops.supply += returning;
        p.revealed_round = false;
        p.reveal = crate::types::RevealState::default();
        p.reveal_cards.clear();
        let leftover = std::mem::take(&mut p.hand);
        p.deck.extend(leftover);
        if !p.agents.temporary_mentat {
            p.agents.max = 2 + u32::from(p.agents.swordmaster) + u32::from(p.agents.high_council);
        } else {
            p.agents.max = 2 + u32::from(p.agents.swordmaster) + u32::from(p.agents.high_council) + 1;
        }
        p.agents.placed = 0;
        // Fold any remaining played cards into the discard, then redraw.
        let played = std::mem::take(&mut p.played);
        p.discard.extend(played);
        let mut discard = std::mem::take(&mut p.discard);
        state.rng.shuffle(&mut discard);
        let deck = std::mem::take(&mut p.deck);
        p.deck = discard;
        p.deck.extend(deck);
        let _ = p;
        draw_cards(state, seat, 5);
        let p = &mut state.players[seat];
        p.agents.temporary_mentat = false;
    }
    for (_, seats) in state.occupied.iter_mut() {
        seats.clear();
    }
    state.first_player = (state.first_player + 1) % 4;
    state.round += 1;
    state.turn_seat = state.first_player;
    state.turn_placed = false;
    state.phase = Phase::Agent;
    state.win_processed = false;
    if let Some(conflict) = state.current_conflict.take() {
        state.revealed_conflicts.push(conflict.key);
    }
    state.current_conflict = state.conflicts.pop();
}

/// Advance the game to the next external decision, auto-playing native bot seats (2, 3)
/// with a deterministic middle-action policy, and resolving automatic transitions.
pub fn advance(state: &mut DuneState) {
    run_to_decision(state);
    // `troops.strength` is what players see: keep it equal to what the conflict will rank.
    for p in &mut state.players {
        p.troops.strength = p.combat_strength();
    }
}

fn run_to_decision(state: &mut DuneState) {
    let mut guard = 0u64;
    loop {
        guard += 1;
        if guard > 100_000 {
            panic!(
                "dune_native: advance did not converge (round {}, phase {:?}, turn_seat {}, queues c{:?} r{:?} w{:?} e{:?}, revealed {:?}, agents {:?})",
                state.round,
                state.phase,
                state.turn_seat,
                state.combat_queue,
                state.reward_queue,
                state.win_queue,
                state.endgame_queue,
                state.players.iter().map(|p| p.revealed_round).collect::<Vec<_>>(),
                state.players.iter().map(|p| (p.agents.placed, p.agents.max)).collect::<Vec<_>>()
            );
        }
        if state.terminal {
            state.current = None;
            return;
        }
        if let Some(seat) = state.poison_snooper {
            state.current = Some(seat);
            if seat < 2 {
                return;
            }
            bot_play(state, seat);
            continue;
        }
        match state.phase {
            Phase::Agent => {
                if state.players.iter().all(|p| p.revealed_round) {
                    // Everyone revealed: enter the combat scheme phase.
                    let rotation = state.seat_rotation();
                    state.combat_queue = rotation
                        .into_iter()
                        .filter(|s| state.players[*s].intrigue.iter().any(is_combat_timing))
                        .collect();
                    state.phase = Phase::CombatIntrigue;
                    continue;
                }
                // Find the next seat with an open turn (skip revealed seats).
                let rotation = state.seat_rotation();
                let start = rotation
                    .iter()
                    .position(|s| *s == state.turn_seat)
                    .unwrap_or(0);
                let mut chosen = None;
                for offset in 0..4 {
                    let s = rotation[(start + offset) % 4];
                    if !state.players[s].revealed_round {
                        chosen = Some(s);
                        break;
                    }
                }
                let Some(seat) = chosen else {
                    state.phase = Phase::CombatIntrigue;
                    let rotation = state.seat_rotation();
                    state.combat_queue = rotation
                        .into_iter()
                        .filter(|s| state.players[*s].intrigue.iter().any(is_combat_timing))
                        .collect();
                    continue;
                };
                state.turn_seat = seat;
                if seat >= 2 {
                    // Native bot policy: middle legal action (deterministic).
                    bot_play(state, seat);
                    continue;
                }
                state.current = Some(seat);
                return;
            }
            Phase::Acquire => {
                // The acquire chain belongs to the revealing seat.
                let seat = state.current.expect("acquire seat");
                let p = &state.players[seat];
                let can_acquire = state.imperium_row.iter().any(|c| c.acquire_cost <= p.reveal.remaining_persuasion)
                    || state.reserves.iter().any(|r| r.count > 0 && r.card.acquire_cost <= p.reveal.remaining_persuasion)
                    || p.intrigue.iter().any(is_plot_or_reveal);
                if !can_acquire {
                    // Nothing affordable: auto-pass (oracle auto-advances here too).
                    let p = &mut state.players[seat];
                    let played = std::mem::take(&mut p.played);
                    p.discard.extend(played);
                    state.phase = Phase::Agent;
                    state.turn_seat = next_seat(state, seat);
                    state.turn_placed = false;
                    continue;
                }
                if seat >= 2 {
                    bot_play(state, seat);
                    continue;
                }
                state.current = Some(seat);
                return;
            }
            Phase::CombatIntrigue => {
                if let Some(&seat) = state.combat_queue.first() {
                    state.current = Some(seat);
                    if seat >= 2 {
                        bot_play(state, seat);
                        continue;
                    }
                    return;
                }
                // All combat schemes done: resolve the conflict.
                resolve_conflict(state);
                if state.reward_queue.is_empty() {
                    finish_conflict(state);
                    continue;
                }
                state.phase = Phase::ConflictReward;
                continue;
            }
            Phase::ConflictReward => {
                if let Some(&(seat, _)) = state.reward_queue.first() {
                    state.current = Some(seat);
                    if seat >= 2 {
                        bot_play(state, seat);
                        continue;
                    }
                    return;
                }
                finish_conflict(state);
                continue;
            }
            Phase::CombatWinIntrigue => {
                if let Some(&seat) = state.win_queue.first() {
                    state.current = Some(seat);
                    if seat >= 2 {
                        bot_play(state, seat);
                        continue;
                    }
                    return;
                }
                finish_conflict(state);
                continue;
            }
            Phase::EndgameIntrigue => {
                if let Some(&seat) = state.endgame_queue.first() {
                    state.current = Some(seat);
                    if seat >= 2 {
                        bot_play(state, seat);
                        continue;
                    }
                    return;
                }
                finalize_terminal(state);
                continue;
            }
            Phase::LeaderSetup | Phase::Unknown => {
                state.terminal = true;
                state.current = None;
                return;
            }
        }
    }
}

/// After conflict rewards: combat-win intrigues (built once per round), then endgame or
/// cleanup. A seat that passes its win-intrigue decision must not be re-prompted.
fn finish_conflict(state: &mut DuneState) {
    if !state.win_processed {
        state.win_processed = true;
        let winners = conflict_winners(state);
        let holds_win_card = |s: usize| state.players[s].intrigue.iter().any(is_after_win);
        let win_queue: Vec<usize> = state
            .seat_rotation()
            .into_iter()
            .filter(|s| winners.contains(s) && holds_win_card(*s))
            .collect();
        if !win_queue.is_empty() {
            state.win_queue = win_queue;
            state.phase = Phase::CombatWinIntrigue;
            state.current = None;
            return;
        }
    }
    let max_vp = state.players.iter().map(|p| p.vp).max().unwrap_or(0);
    let game_should_end = max_vp >= 10 || state.round >= 10;
    if game_should_end {
        let rotation = state.seat_rotation();
        state.endgame_queue = rotation
            .into_iter()
            .filter(|s| state.players[*s].intrigue.iter().any(is_endgame_timing))
            .collect();
        state.phase = Phase::EndgameIntrigue;
        state.current = None;
        return;
    }
    cleanup_round(state);
}

/// Terminal scoring: winner by VP, ties broken by spice then solari
/// (oracle corpus seeds 0/19/21; the `tiebreaker` intrigue counts as +10 spice).
pub fn finalize_terminal(state: &mut DuneState) {
    let mut ranking: Vec<(usize, u32, u32, u32)> = state
        .players
        .iter()
        .enumerate()
        .map(|(i, p)| {
            let mut spice = p.resources.spice;
            if p.intrigue.iter().any(|c| c.key == "tiebreaker") {
                spice += 10;
            }
            (i, p.vp, spice, p.resources.solari)
        })
        .collect();
    ranking.sort_by(|a, b| b.1.cmp(&a.1).then(b.2.cmp(&a.2)).then(b.3.cmp(&a.3)).then(a.0.cmp(&b.0)));
    state.winners = vec![ranking[0].0];
    state.terminal = true;
    state.current = None;
    state.phase = Phase::Unknown;
}

/// The native built-in policy for seats 2/3: always take the middle legal action
/// (mirrors the sweep driver; documented as a native choice, not oracle bot behavior).
fn bot_play(state: &mut DuneState, seat: usize) {
    let Ok(legal) = phase_actions(state, seat) else {
        // No actions: force the phase forward to avoid stalling.
        match state.phase {
            Phase::Agent => {
                state.players[seat].revealed_round = true;
            }
            Phase::Acquire => {
                let p = &mut state.players[seat];
                let played = std::mem::take(&mut p.played);
                p.discard.extend(played);
                state.phase = Phase::Agent;
                state.turn_seat = next_seat(state, seat);
            }
            Phase::CombatIntrigue => {
                state.combat_queue.retain(|s| *s != seat);
            }
            Phase::CombatWinIntrigue => {
                state.win_queue.retain(|s| *s != seat);
            }
            Phase::ConflictReward => {
                state.reward_queue.retain(|(s, _)| *s != seat);
            }
            Phase::EndgameIntrigue => {
                state.endgame_queue.retain(|s| *s != seat);
            }
            _ => {}
        }
        return;
    };
    let mid = legal.ids.len() / 2;
    for offset in 0..legal.ids.len() {
        let action = legal.ids[(mid + offset) % legal.ids.len()];
        if apply_phase_action(state, seat, action).is_ok() {
            return;
        }
    }
    // Every offered action failed: force the phase forward so the driver cannot stall.
    match state.phase {
        Phase::Agent => {
            state.players[seat].revealed_round = true;
        }
        Phase::Acquire => {
            let p = &mut state.players[seat];
            let played = std::mem::take(&mut p.played);
            p.discard.extend(played);
            state.phase = Phase::Agent;
            state.turn_seat = next_seat(state, seat);
        }
        Phase::CombatIntrigue => {
            state.combat_queue.retain(|s| *s != seat);
        }
        Phase::CombatWinIntrigue => {
            state.win_queue.retain(|s| *s != seat);
        }
        Phase::ConflictReward => {
            state.reward_queue.retain(|(s, _)| *s != seat);
        }
        Phase::EndgameIntrigue => {
            state.endgame_queue.retain(|s| *s != seat);
        }
        _ => {}
    }
}

#[cfg(test)]
mod conflict_strength_tests {
    use super::*;

    #[test]
    fn swords_add_strength_and_need_a_troop() {
        let data = crate::data::load().expect("data pack");
        let mut state = crate::rules::setup(1, &data).expect("setup");
        state.players[0].troops.conflict = 2;
        state.players[1].troops.conflict = 1;
        state.players[1].reveal.swords = 3;
        state.players[2].reveal.swords = 9;
        assert_eq!(state.players[0].combat_strength(), 4);
        assert_eq!(state.players[1].combat_strength(), 5);
        assert_eq!(state.players[2].combat_strength(), 0);
        assert_eq!(conflict_ranks(&state), vec![(1, 1), (0, 2)]);
    }

    #[test]
    fn persuasion_played_before_the_reveal_is_kept() {
        let data = crate::data::load().expect("data pack");
        let mut state = crate::rules::setup(1, &data).expect("setup");
        let printed: u32 = state.players[0].hand.iter().map(|c| c.reveal_persuasion).sum();
        state.players[0].reveal.remaining_persuasion = 2;
        apply_reveal(&mut state, 0).expect("reveal");
        assert_eq!(state.players[0].reveal.remaining_persuasion, printed + 2);
        assert_eq!(state.players[0].reveal.persuasion, printed + 2);
    }

    #[test]
    fn recruitment_mission_offers_the_deck_top_for_every_purchase_this_round() {
        let data = crate::data::load().expect("data pack");
        let mut state = crate::rules::setup(1, &data).expect("setup");
        let card = state.intrigue_deck.iter().find(|c| c.key == "recruitment_mission").expect("card").clone();
        state.players[0].intrigue.push(card);
        state.players[0].reveal.remaining_persuasion = 9;
        apply_reveal(&mut state, 0).expect("reveal");
        state.phase = Phase::Acquire;
        state.current = Some(0);
        let find = |state: &DuneState, pick: &dyn Fn(&str) -> bool| {
            let legal = phase_actions(state, 0).expect("legal");
            legal.names.iter().position(|n| pick(n)).map(|i| (legal.ids[i], legal.names[i].clone()))
        };
        assert!(find(&state, &|n| n.ends_with(", to_top_deck)")).is_none());
        let (play, _) = find(&state, &|n| n.starts_with("intrigue(card=recruitment_mission")).expect("play");
        apply_phase_action(&mut state, 0, play).expect("play");
        let (buy, name) = find(&state, &|n| n.starts_with("acquire(source=reserve") && n.ends_with(", to_top_deck)"))
            .expect("top-deck form");
        apply_phase_action(&mut state, 0, buy).expect("acquire");
        let top = state.players[0].deck.last().expect("deck").key.clone();
        assert!(name.contains(&format!("card={top}")), "{name} vs {top}");
        assert!(state.players[0].discard.is_empty());
        assert!(find(&state, &|n| n.ends_with(", to_top_deck)")).is_some(), "stays for later purchases");
        cleanup_round(&mut state);
        assert!(!state.players[0].reveal.top_deck);
        assert!(state.players[0].hand.iter().any(|c| c.key == top), "drawn next round");
    }

    #[test]
    fn manufactured_crisis_is_a_combat_card_that_needs_three_troops() {
        let data = crate::data::load().expect("data pack");
        let mut state = crate::rules::setup(1, &data).expect("setup");
        let card = state.intrigue_deck.iter().find(|c| c.key == "staged_incident").expect("card").clone();
        assert!(is_combat_timing(&card) && !is_plot_timing(&card));
        state.players[0].troops.conflict = 2;
        assert!(intrigue_variants(&state, 0, &card, "combat").is_empty());
        state.players[0].troops.conflict = 3;
        assert_eq!(intrigue_variants(&state, 0, &card, "combat").len(), 1);
    }
}
