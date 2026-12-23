//! Observation emission in the pinned engine's JSON schema, so the existing adapter speaks to
//! the native engine unchanged. Field names mirror `bridge.cjs`'s `snapshot()` picking.
//! Hidden information follows the bridge exactly: only the acting seat sees its hand,
//! intrigue cards and Helena reservation; deck identities stay hidden everywhere.

use serde_json::{json, Value};

use crate::state::DuneState;

/// The public observation for `seat` at the current decision.
pub fn observation_json(state: &DuneState, seat: usize) -> String {
    let players: Vec<Value> = state
        .players
        .iter()
        .enumerate()
        .map(|(i, p)| {
            let own = i == seat;
            let mut cards = json!({
                "deckCount": p.deck.len(),
                "handCount": p.hand.len(),
                "intrigueCount": p.intrigue.len(),
                "discardCount": p.discard.len(),
                "discard": &p.discard,
                "played": &p.played,
                "trashed": &p.trash_zone(),
            });
            if own {
                cards["hand"] = json!(&p.hand);
                cards["intrigue"] = json!(&p.intrigue);
                cards["helenaReserved"] = json!(&p.helena_reserved);
            }
            let mut influence = serde_json::Map::new();
            for (f, v) in &p.influence {
                influence.insert(f.clone(), json!(v));
            }
            let mut alliances = serde_json::Map::new();
            for (f, v) in &p.alliances {
                alliances.insert(f.clone(), json!(v));
            }
            let reveal = json!({
                "done": p.reveal.done,
                "persuasion": p.reveal.persuasion,
                "previewPersuasion": if p.reveal.done || i != state.current.unwrap_or(seat) {
                    Value::Null
                } else if own {
                    json!(p.preview_persuasion())
                } else {
                    Value::Null
                },
                "remainingPersuasion": p.reveal.remaining_persuasion,
                "swords": p.reveal.swords,
            });
            json!({
                "id": i,
                "agents": &p.agents,
                "vp": p.vp,
                "vpSources": &p.vp_sources,
                "alliances": alliances,
                "influence": influence,
                "resources": &p.resources,
                "troops": &p.troops,
                "leader": &p.leader,
                "reveal": reveal,
                "cards": cards,
            })
        })
        .collect();

    let mut observation = json!({
        "round": state.round,
        "phase": state.phase,
        "firstPlayer": state.first_player,
        "currentPlayer": state.current,
        "boardSpaces": state.spaces.iter().map(|s| json!({
            "key": s.key,
            "name": s.name,
            "icon": s.icon,
            "faction": s.faction,
            "combat": s.combat,
            "rewards": s.rewards,
            "cost": s.cost,
            "makerBonus": s.maker_bonus,
            "occupiedBy": state.occupied.get(&s.key).cloned().unwrap_or_default(),
        })).collect::<Vec<_>>(),
        "conflict": &state.current_conflict,
        "conflictDeckCount": state.conflicts.len(),
        "imperiumDeckCount": state.imperium_deck.len(),
        "imperiumRow": &state.imperium_row,
        "intrigueDeckCount": state.intrigue_deck.len(),
        "spentIntrigues": &state.spent_intrigues,
        "reserves": state.reserves.iter().map(|r| json!({
            "key": r.card.key,
            "count": r.count,
            "card": r.card,
        })).collect::<Vec<_>>(),
        "players": players,
    });
    if state.poison_snooper == Some(seat) {
        observation["snooperTopCard"] = json!(state.players[seat].deck.last());
    }
    observation.to_string()
}
