/**
 * Readable, themed ("Ashen Concord") text for the engine's action strings and card data.
 * Engine keys are internal identifiers and are never shown.
 */
import type { Card, Catalog, Reward, Space } from './engine';

export const FACTIONS: Record<string, string> = {
  emperor: 'Bronze Regency',
  spacing_guild: 'Passage League',
  bene_gesserit: 'Veiled Archive',
  fremen: 'Salt Road Clans'
};

export const ACCESS: Record<string, string> = {
  ...FACTIONS,
  cities: 'City',
  landsraad: 'Assembly',
  spice_trade: 'Emberstone trade'
};

/** Scheme cards: the engine only knows their keys. Texts say what this engine does with them. */
export const SCHEMES: Record<string, { name: string; text: string }> = {
  allied_armada: {
    name: 'Coalition Fleet',
    text: 'Combat, needs an alliance: pay 2 Emberstone for +7 Force.'
  },
  ambush: { name: 'Crossfire at Dusk', text: 'Combat: +4 Force.' },
  bindu_suspension: { name: 'Measured Pause', text: 'Draw 1 card and end this turn.' },
  bribery: { name: 'An Unmarked Purse', text: 'Pay 2 Crowns: +1 influence with a faction.' },
  bypass_protocol: {
    name: 'Override Writ',
    text: 'Put the first Concord Row card costing up to 3 on your deck. With 2 Emberstone you pay them and the limit is 5.'
  },
  calculated_hire: { name: 'Specialist Retainer', text: 'Pay 1 Emberstone: one extra agent.' },
  charisma: {
    name: 'Compelling Presence',
    text: '+2 Authority. Only counts if played while buying, after Reveal.'
  },
  choam_shares: { name: 'Exchange Holdings', text: 'Pay 7 Crowns: +1 Renown.' },
  corner_the_market: { name: 'Supply Monopoly', text: 'Endgame: +1 Renown per 10 Crowns.' },
  councilor_s_dispensation: {
    name: 'Assembly Exemption',
    text: 'With a High Assembly seat: +2 Emberstone.'
  },
  demand_respect: {
    name: 'Recognition Due',
    text: 'After winning a conflict: +1 influence, or +2 if you pay 2 Emberstone (automatic).'
  },
  dispatch_an_envoy: {
    name: 'Diplomatic Passage',
    text: 'Your next agent may enter an occupied faction space.'
  },
  double_cross: {
    name: 'Broken Compact',
    text: 'Pay 1 Crown: remove 1 Cohort of the next seat from the conflict and deploy 1 new Cohort.'
  },
  favored_subject: { name: "Regent's Guest", text: '+1 influence with the Bronze Regency.' },
  guild_authorization: { name: 'Transit Clearance', text: '+1 influence with the Passage League.' },
  infiltrate: {
    name: 'Through the Service Gate',
    text: 'Your next agent may enter an occupied City or Assembly space.'
  },
  know_their_ways: {
    name: 'Customs of the Roads',
    text: '+1 influence with the Salt Road Clans.'
  },
  master_tactician: {
    name: 'Battlefield Calculation',
    text: 'Combat: +3 Force, or pull back up to 3 Cohorts.'
  },
  plans_within_plans: {
    name: 'Patient Conspiracy',
    text: 'Endgame: +1 Renown per 2 other Schemes you hold.'
  },
  poison_snooper: { name: 'Chemical Assay', text: 'Look at your top card, then draw or trash it.' },
  private_army: { name: 'Retained Cohort', text: 'Combat: pay 2 Emberstone for +5 Force.' },
  rapid_mobilization: {
    name: 'Emergency Muster',
    text: 'Move garrison Cohorts into the conflict.'
  },
  recruitment_mission: {
    name: 'Muster Commission',
    text: '+1 Authority. Only counts if played while buying, after Reveal.'
  },
  refocus: { name: 'Reordered Priorities', text: 'Shuffle your discard into your deck, draw 1.' },
  reinforcements: { name: 'Reserve Column', text: 'Pay 3 Crowns: recruit 3 Cohorts.' },
  secret_of_the_sisterhood: {
    name: 'Archive Confidence',
    text: '+1 influence with the Veiled Archive.'
  },
  staged_incident: {
    name: 'Manufactured Crisis',
    text: 'Pull back up to 3 Cohorts from the conflict: +1 Renown.'
  },
  the_sleeper_must_awaken: {
    name: 'The Reserve Unsealed',
    text: 'Pay 4 Emberstone: +1 Renown.'
  },
  tiebreaker: {
    name: 'Decisive Advantage',
    text: 'Combat: +2 Force. Held at the end: counts as 10 Emberstone in ties.'
  },
  to_the_victor: { name: 'Spoils of Victory', text: 'After winning a conflict: +3 Emberstone.' },
  urgent_mission: { name: 'Immediate Recall', text: 'Recall one of your agents from the board.' },
  water_of_life: {
    name: 'Restorative Draught',
    text: 'Pay 1 Condensate and 1 Emberstone: draw 3 cards.'
  },
  water_peddlers_union: { name: 'Cistern Cooperative', text: '+1 Condensate.' },
  windfall: { name: 'Unexpected Dividend', text: '+2 Crowns.' }
};

// The data pack's leader texts use rulebook words; show the themed ones.
const TERMS: [RegExp, string][] = [
  [/High Council/g, 'High Assembly'],
  [/Imperium Row/g, 'Concord Row'],
  [/Landsraad/g, 'Assembly'],
  [/Solari/g, 'Crowns'],
  [/[Ss]pice/g, 'Emberstone'],
  [/Water/g, 'Condensate'],
  [/Intrigue card/g, 'Scheme'],
  [/\btroops\b/g, 'Cohorts'],
  [/\btroop\b/g, 'Cohort']
];

export function themed(text: string): string {
  return TERMS.reduce((out, [from, to]) => out.replace(from, to), text);
}

export type Action =
  | {
      kind: 'agent';
      card: string;
      space: string;
      water: number;
      spice: number;
      solari: number;
      troops: number;
      trash?: string;
      variant: boolean;
    }
  | { kind: 'acquire'; source: 'row' | 'reserve'; card: string; top: boolean }
  | { kind: 'scheme'; card: string; args: Record<string, string> }
  | { kind: 'reward'; factions: string[]; options: number[]; trash: string[] }
  | { kind: 'simple'; name: string };

export function parseAction(name: string): Action {
  let m = name.match(
    /^agent\(card=(\w+), space=(\w+), cost=\((\d+),(\d+),(\d+)\), troops=(\d+)(?:, trash=(\w+))?\)(, effect_pay_cost)?$/
  );
  if (m) {
    return {
      kind: 'agent',
      card: m[1],
      space: m[2],
      water: Number(m[3]),
      spice: Number(m[4]),
      solari: Number(m[5]),
      troops: Number(m[6]),
      trash: m[7],
      variant: Boolean(m[8])
    };
  }
  m = name.match(/^acquire\(source=(row|reserve), card=(\w+)(?:, row=\d+)?(, to_top_deck)?\)$/);
  if (m) {
    const source = m[1] as 'row' | 'reserve';
    return { kind: 'acquire', source, card: m[2], top: Boolean(m[3]) };
  }
  m = name.match(/^intrigue\(card=(\w+), mode=\w+((?:, \w+=\w+)*)\)$/);
  if (m) {
    const args = [...m[2].matchAll(/, (\w+)=(\w+)/g)].map(([, k, v]) => [k, v]);
    return { kind: 'scheme', card: m[1], args: Object.fromEntries(args) };
  }
  m = name.match(/^conflict_reward\(factions=\[(.*)\], options=\[(.*)\], trash=\[(.*)\]\)$/);
  if (m) {
    const list = (text: string) => (text ? text.split(', ') : []);
    return {
      kind: 'reward',
      factions: list(m[1]),
      options: list(m[2]).map(Number),
      trash: list(m[3])
    };
  }
  return { kind: 'simple', name };
}

const SIMPLE: Record<string, string> = {
  reveal: 'Reveal hand (no more agents this round)',
  pass_agent_turn: 'End turn',
  pass_acquire: 'Done buying',
  pass_combat_intrigue: 'Play no combat Scheme',
  pass_combat_win_intrigue: 'Play no victory Scheme',
  pass_endgame_intrigue: 'Play no endgame Scheme',
  commit_poison_snooper: 'Chemical Assay: look at the top card'
};

// Mirrors the option indices in dune_native's `apply_conflict_reward`.
const REWARD_OPTIONS: Record<string, string[]> = {
  battle_for_arrakeen: ['draw 1 Scheme', 'gain 2 Emberstone', 'gain 3 Crowns'],
  cloak_and_dagger: ['draw 1 Scheme', 'gain 1 Emberstone']
};

const cohorts = (n: number) => `${n} Cohort${n === 1 ? '' : 's'}`;
const cardName = (catalog: Catalog, key: string) => catalog.cards[key]?.name ?? 'unknown card';
export const spaceName = (catalog: Catalog, key: string) =>
  catalog.spaces.find((s) => s.key === key)?.name ?? 'unknown space';

/** What distinguishes placements of one card on one space. */
export function placementChoice(
  action: Extract<Action, { kind: 'agent' }>,
  catalog: Catalog
): string {
  let text: string;
  if (action.space === 'sell_melange') {
    text = `Sell ${action.spice} Emberstone for ${2 + 2 * action.spice} Crowns`;
  } else if (action.troops) {
    text = `Send, ${action.troops} to conflict`;
  } else {
    text = 'Send agent';
  }
  if (action.trash) text += `, trash ${cardName(catalog, action.trash)}`;
  if (action.variant) text += ' (card cost variant)';
  return text;
}

export function describeAction(name: string, catalog: Catalog, conflict?: string): string {
  const action = parseAction(name);
  switch (action.kind) {
    case 'agent':
      return `${cardName(catalog, action.card)} → ${spaceName(catalog, action.space)}: ${placementChoice(action, catalog).toLowerCase()}`;
    case 'acquire':
      return `Buy ${cardName(catalog, action.card)}${action.top ? ', on top of your deck' : ''} (${catalog.cards[action.card]?.acquireCost ?? '?'} Authority)`;
    case 'scheme': {
      const scheme = SCHEMES[action.card]?.name ?? 'Scheme';
      const { faction, option, troops, space } = action.args;
      let detail = '';
      if (faction) detail = FACTIONS[faction] ?? '';
      else if (space) detail = `recall from ${spaceName(catalog, space)}`;
      else if (action.card === 'poison_snooper') detail = option === '0' ? 'draw it' : 'trash it';
      else if (action.card === 'master_tactician')
        detail = option === '0' ? '+3 Force' : `pull back ${cohorts(Number(troops))}`;
      else if (action.card === 'rapid_mobilization')
        detail = `move ${cohorts(Number(troops ?? 0))}`;
      return `Scheme: ${scheme}${detail ? `, ${detail}` : ''}`;
    }
    case 'reward': {
      const parts = [
        ...action.factions.map((f) => `+influence with ${FACTIONS[f] ?? 'a faction'}`),
        ...action.options.map((o) => REWARD_OPTIONS[conflict ?? '']?.[o] ?? `option ${o + 1}`),
        ...action.trash.map((key) => `trash ${cardName(catalog, key)}`)
      ];
      return `Take reward${parts.length ? `: ${parts.join(', ')}` : ''}`;
    }
    case 'simple':
      return SIMPLE[action.name] ?? action.name;
  }
}

export function rewardText(reward: Partial<Reward>): string {
  const parts: string[] = [];
  if (reward.solari) parts.push(`${reward.solari} Crowns`);
  if (reward.spice) parts.push(`${reward.spice} Emberstone`);
  if (reward.water) parts.push(`${reward.water} Condensate`);
  if (reward.troops) parts.push(cohorts(reward.troops));
  if (reward.cards) parts.push(`draw ${reward.cards}`);
  return parts.join(', ');
}

export function cardText(card: Card): { access: string; agent: string; reveal: string } {
  const reveal = [
    card.revealPersuasion ? `${card.revealPersuasion} Authority` : '',
    card.revealSwords ? `${card.revealSwords} Force` : '',
    rewardText(card.revealRewards)
  ];
  return {
    access: card.agentIcons.map((i) => ACCESS[i] ?? i).join(', ') || 'none',
    agent: rewardText(card.agentRewards),
    reveal: reveal.filter(Boolean).join(', ')
  };
}

export function spaceText(space: Space): string {
  const cost = rewardText(space.cost);
  const gets = [rewardText(space.rewards)];
  if (space.faction) gets.push(`+1 ${FACTIONS[space.faction] ?? 'faction'}`);
  if (space.key === 'carthag') gets.push('1 Scheme');
  if (space.key === 'high_council' || space.key === 'swordmaster') gets.push('+1 agent');
  if (space.key === 'sell_melange') gets.push('sell Emberstone for Crowns');
  const list = gets.filter(Boolean).join(', ') || 'no reward';
  const text = list[0].toUpperCase() + list.slice(1);
  const needs = space.key === 'sietch_tabr' ? `Needs 2 ${FACTIONS.fremen}. ` : '';
  return `${needs}${cost ? `Pay ${cost}. ` : ''}${text}`;
}
