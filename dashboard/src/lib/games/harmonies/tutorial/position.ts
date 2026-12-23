// Scripted positions for the guided game. The tutorial decides what the pouch and the deck
// "happen" to reveal by writing straight into the engine state; every move the learner makes
// still goes through the real rules.

import { allCards, encodeStack, type Color, type HarmoniesEngine } from '../engine';

/** A stack by its tokens, bottom to top; `cube` if an animal lives on it. */
export type StackSpec = Color[] | { layers: Color[]; cube: true };

export interface CardSpec {
  name: string;
  /** Cubes already moved to the board. */
  placed?: number;
}

export interface PositionSpec {
  /** The 5 spaces of the central board; an empty list is a space already taken. */
  depots?: Color[][];
  /** Names of the 5 face-up animal cards; null is a gap left by a card taken this turn. */
  market?: (string | null)[];
  /** Full boards (space index -> stack). Omitted boards are left as they are. */
  me?: Record<number, StackSpec>;
  rival?: Record<number, StackSpec>;
  myCards?: CardSpec[];
  rivalCards?: CardSpec[];
  round?: number;
  /** The learner has already taken and placed this turn's tokens. */
  tokensDrafted?: boolean;
  /** The learner has already taken this turn's card. */
  cardTaken?: boolean;
}

export function cardId(name: string): number {
  const card = allCards().find((c) => c.name === name);
  if (!card) throw new Error(`Tutorial: unknown card "${name}"`);
  return card.id;
}

/* eslint-disable @typescript-eslint/no-explicit-any */
function writeBoard(player: any, spec: Record<number, StackSpec>) {
  player.board.stacks = player.board.stacks.map((_: number, hex: number) => {
    const stack = spec[hex];
    if (!stack) return 0;
    return Array.isArray(stack) ? encodeStack(stack) : encodeStack(stack.layers, true);
  });
}

function writeCards(player: any, cards: CardSpec[]) {
  player.cards = [0, 1, 2, 3].map((spot) => {
    const spec = cards[spot];
    if (!spec) return { card_id: 0xff, cubes_placed: 0, max_cubes: 0 };
    const card = allCards()[cardId(spec.name) - 1];
    return {
      card_id: card.id,
      cubes_placed: spec.placed ?? 0,
      max_cubes: card.cubes
    };
  });
  player.total_cubes_placed = cards.reduce((sum, c) => sum + (c.placed ?? 0), 0);
  player.completed_cards_mask = 0;
}

export function applyPosition(engine: HarmoniesEngine, spec: PositionSpec): void {
  engine.patch((raw) => {
    if (spec.depots) {
      raw.central_tokens = spec.depots.map((depot) => [0, 1, 2].map((i) => depot[i] ?? 'None'));
    }
    if (spec.market) raw.market_cards = spec.market.map((name) => (name ? cardId(name) : 0xff));
    if (spec.me) writeBoard(raw.players[0], spec.me);
    if (spec.rival) writeBoard(raw.players[1], spec.rival);
    if (spec.myCards) writeCards(raw.players[0], spec.myCards);
    if (spec.rivalCards) writeCards(raw.players[1], spec.rivalCards);
    if (spec.round) raw.round_number = spec.round;
    // It is always the learner's turn when a position is set up.
    raw.current_player = 0;
    raw.starting_player = 0;
    raw.tokens_drafted = spec.tokensDrafted ?? false;
    raw.has_drafted_card_this_turn = spec.cardTaken ?? false;
    raw.drafted_mask = 0;
    raw.drafted_tokens = ['None', 'None', 'None'];
    raw.end_game_triggered = false;
    raw.is_game_over = false;
    // The deck holds every card that is not already on the table.
    const used = new Set<number>([
      ...(raw.market_cards as number[]),
      ...raw.players.flatMap((p: any) => p.cards.map((c: any) => c.card_id))
    ]);
    const rest = allCards()
      .map((c) => c.id)
      .filter((id) => !used.has(id));
    raw.deck = [...rest, ...Array(32 - rest.length).fill(0)];
    raw.deck_head = 0;
    raw.deck_len = rest.length;
  });
}
