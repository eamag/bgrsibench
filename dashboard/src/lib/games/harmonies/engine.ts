// Thin typed layer over the Rust/WASM engine. Every rule lives in Rust; this file only decodes.

import { decodeBoardSide, type BoardSide } from './skins/edition.js';
import init, { WasmGame, get_all_cards_json } from './wasm/harmonies_wasm.js';

export type Color = 'Blue' | 'Grey' | 'Brown' | 'Green' | 'Yellow' | 'Red';
export const COLORS: Color[] = ['Blue', 'Grey', 'Brown', 'Green', 'Yellow', 'Red'];
const COLOR_BY_CODE = [null, 'Blue', 'Grey', 'Brown', 'Green', 'Yellow', 'Red'] as const;

export interface PatternHex {
  offset: { q: number; r: number };
  color: Color;
  height: number;
  is_cube_dest: boolean;
}

export interface CardDef {
  id: number;
  name: string;
  cubes: number;
  /** points_track[k - 1] is the card's value once k cubes are on the board. */
  points_track: number[];
  pattern: PatternHex[];
}

export interface Stack {
  /** Token colours from bottom to top. */
  layers: Color[];
  cube: boolean;
}

export interface HandCard {
  cardId: number;
  cubesPlaced: number;
  maxCubes: number;
}

export interface PlayerView {
  stacks: Stack[];
  /** The 4 spots above the personal board. */
  cards: (HandCard | null)[];
  /** Ids of finished cards, set aside next to the board. */
  completed: number[];
  cubesPlaced: number;
  emptySpaces: number;
}

export interface GameView {
  side: BoardSide;
  numPlayers: number;
  currentPlayer: number;
  startingPlayer: number;
  round: number;
  /** The 5 spaces of the central board, 3 tokens each (null once taken). */
  depots: (Color | null)[][];
  /** The 5 face-up animal cards (null until the row is refilled at the end of the turn). */
  market: (number | null)[];
  pouch: number;
  deckLeft: number;
  /** Tokens taken this turn and not yet placed, by slot. */
  pending: (Color | null)[];
  tokensDrafted: boolean;
  cardTaken: boolean;
  endTriggered: boolean;
  gameOver: boolean;
  players: PlayerView[];
}

export interface ScoreBreakdown {
  trees: number;
  mountains: number;
  fields: number;
  buildings: number;
  water: number;
  cards: number;
  total: number;
}

export interface ScoreExplanation {
  totals: ScoreBreakdown;
  trees: { hex: number; points: number }[];
  mountains: { hex: number; points: number }[];
  fields: { hexes: number[]; points: number }[];
  buildings: { hex: number; points: number; colors: number }[];
  river: number[];
  islands: number[][];
}

/** Action ids of the engine's flat action space (see crates/harmonies-engine/src/actions.rs). */
export const Act = {
  draft: (slot: number) => slot,
  place: (slot: number, hex: number) => 5 + slot * 30 + hex,
  card: (slot: number) => 95 + slot,
  cube: (cardSlot: number, hex: number) => 100 + cardSlot * 30 + hex,
  end: 220
} as const;

export type Action =
  | { type: 'draft'; slot: number }
  | { type: 'place'; slot: number; hex: number }
  | { type: 'card'; slot: number }
  | { type: 'cube'; cardSlot: number; hex: number }
  | { type: 'end' };

export function decodeAction(id: number): Action {
  if (id < 5) return { type: 'draft', slot: id };
  if (id < 95)
    return {
      type: 'place',
      slot: Math.floor((id - 5) / 30),
      hex: (id - 5) % 30
    };
  if (id < 100) return { type: 'card', slot: id - 95 };
  if (id < 220)
    return {
      type: 'cube',
      cardSlot: Math.floor((id - 100) / 30),
      hex: (id - 100) % 30
    };
  return { type: 'end' };
}

export function decodeStack(raw: number): Stack {
  const height = raw & 0x03;
  const layers: Color[] = [];
  for (let level = 0; level < height; level++) {
    const color = COLOR_BY_CODE[(raw >> (2 + level * 3)) & 0x07];
    if (color) layers.push(color);
  }
  return { layers, cube: (raw & (1 << 11)) !== 0 };
}

const COLOR_CODE: Record<Color, number> = {
  Blue: 1,
  Grey: 2,
  Brown: 3,
  Green: 4,
  Yellow: 5,
  Red: 6
};

export function encodeStack(layers: Color[], cube = false): number {
  let raw = layers.length;
  layers.forEach((color, level) => (raw |= COLOR_CODE[color] << (2 + level * 3)));
  return cube ? raw | (1 << 11) : raw;
}

export const HEX_COUNT = [23, 25, 25] as const;

/* eslint-disable @typescript-eslint/no-explicit-any */
function decodeState(raw: any): GameView {
  const side = decodeBoardSide(raw.side);
  const hexCount = HEX_COUNT[side];
  const token = (name: string): Color | null => (name === 'None' ? null : (name as Color));
  const players: PlayerView[] = raw.players.slice(0, raw.num_players).map((p: any) => {
    const stacks: Stack[] = p.board.stacks.slice(0, hexCount).map(decodeStack);
    const completed: number[] = [];
    for (let id = 1; id <= 32; id++)
      if (p.completed_cards_mask & (2 ** (id - 1))) completed.push(id);
    return {
      stacks,
      cards: p.cards.map((c: any) =>
        c.card_id === 0xff
          ? null
          : {
              cardId: c.card_id,
              cubesPlaced: c.cubes_placed,
              maxCubes: c.max_cubes
            }
      ),
      completed,
      cubesPlaced: p.total_cubes_placed,
      emptySpaces: stacks.filter((s) => s.layers.length === 0).length
    };
  });
  return {
    side,
    numPlayers: raw.num_players,
    currentPlayer: raw.current_player,
    startingPlayer: raw.starting_player,
    round: raw.round_number,
    depots: raw.central_tokens.map((depot: string[]) => depot.map(token)),
    market: raw.market_cards.map((id: number) => (id === 0xff ? null : id)),
    pouch: raw.pouch_total,
    deckLeft: raw.deck_len - raw.deck_head,
    pending: raw.drafted_tokens.map((name: string, slot: number) =>
      raw.drafted_mask & (1 << slot) ? token(name) : null
    ),
    tokensDrafted: raw.tokens_drafted,
    cardTaken: raw.has_drafted_card_this_turn,
    endTriggered: raw.end_game_triggered,
    gameOver: raw.is_game_over,
    players
  };
}

let wasmReady: Promise<unknown> | null = null;
let cardDefs: CardDef[] | null = null;

export function ensureWasm(): Promise<unknown> {
  wasmReady ??= init();
  return wasmReady;
}

/** All 32 animal cards, indexed by id - 1. Requires `ensureWasm()` to have resolved. */
export function allCards(): CardDef[] {
  cardDefs ??= JSON.parse(get_all_cards_json()) as CardDef[];
  return cardDefs;
}

export function cardById(id: number): CardDef {
  return allCards()[id - 1];
}

export type BotKind = 'random' | 'greedy' | 'mcts' | 'smart';

export class HarmoniesEngine {
  private constructor(private game: WasmGame) {}

  static async create(
    numPlayers = 2,
    side: BoardSide = 0,
    seed = Date.now()
  ): Promise<HarmoniesEngine> {
    await ensureWasm();
    return new HarmoniesEngine(new WasmGame(numPlayers, side, seed));
  }

  view(): GameView {
    return decodeState(JSON.parse(this.game.get_state_json()));
  }

  /** Opaque snapshot for undo. */
  snapshot(): string {
    return this.game.get_state_json();
  }

  restore(snapshot: string): void {
    this.game.load_state_json(snapshot);
  }

  /**
   * Edits the raw engine state in place: used by the tutorial to script what the pouch and
   * the deck "happen" to reveal. Board bitboards are rebuilt by the engine on load.
   */
  patch(edit: (raw: any) => void): void {
    const raw = JSON.parse(this.game.get_state_json());
    edit(raw);
    // JSON cannot carry a full u64; any seed will do for a scripted position.
    raw.rng_state = (raw.rng_state % 2 ** 40) + 1;
    this.game.load_state_json(JSON.stringify(raw));
  }

  legalActions(): number[] {
    return Array.from(this.game.get_legal_actions());
  }

  step(actionId: number): boolean {
    return this.game.step(actionId);
  }

  botStep(bot: BotKind, iterations = 200): number {
    return this.game.bot_step(bot, iterations);
  }

  scores(): ScoreBreakdown[] {
    return JSON.parse(this.game.get_scores_json());
  }

  explain(player: number): ScoreExplanation {
    return JSON.parse(this.game.get_explain_json(player));
  }

  winners(): number[] {
    return Array.from(this.game.get_winners());
  }

  /** Spaces of the habitat that lets `cardId` put a cube on `hex` (empty if none). */
  habitat(player: number, cardId: number, hex: number): number[] {
    return Array.from(this.game.get_habitat(player, cardId, hex));
  }
}
