/**
 * The benchmark's own poker engine (benchmark/rust_games/poker) compiled to WebAssembly.
 * Source of the module: dashboard/wasm/poker.
 */
import type { ArenaObservation } from '../../arena/arenaBot';

export interface HandResult {
  hand_number: number;
  button: number;
  pot: number;
  delta: [number, number];
  showdown: boolean;
  board: string[];
  /** By seat, at a showdown only. A folded hand is never shown. */
  shown_hands: [string[], string[]] | null;
  hand_categories: [string, string] | null;
}

/** What one seat may see (benchmark/rust_games/poker/RULES.md). Cards are rank and suit, such as "Td". */
export interface View {
  seat: number;
  current_player: number;
  terminal: boolean;
  hand_number: number;
  max_hands: number;
  button: number;
  sb: number;
  bb: number;
  initial_stack: number;
  street_index: number;
  hole_cards: string[];
  board: string[];
  stacks: [number, number];
  street_bets: [number, number];
  total_commits: [number, number];
  pot: number;
  current_bet: number;
  to_call: number;
  /** Both 0 when the player to move cannot bet or raise. */
  min_raise_to: number;
  max_bet: number;
  cum_chips: [number, number];
  last_hand: HandResult | null;
}

export const FOLD = 0;
export const CHECK_OR_CALL = 1;
export const betTo = (chips: number) => chips + 1;

type Exports = {
  memory: WebAssembly.Memory;
  poker_out_ptr(): number;
  poker_out_len(): number;
  poker_new(seed: bigint): number;
  poker_view(seat: number): number;
  poker_turn(viewSeed: bigint): number;
  poker_apply(action: number): number;
  poker_last_cards(): number;
};

export class PokerEngine {
  private constructor(
    private module: WebAssembly.Module,
    private x: Exports
  ) {}

  static async load(bytes: BufferSource): Promise<PokerEngine> {
    const module = await WebAssembly.compile(bytes);
    return new PokerEngine(module, await PokerEngine.instantiate(module));
  }

  private static async instantiate(module: WebAssembly.Module): Promise<Exports> {
    return (await WebAssembly.instantiate(module, {})).exports as unknown as Exports;
  }

  private call(run: (x: Exports) => number): string {
    const read = () => {
      const ptr = this.x.poker_out_ptr() >>> 0;
      const length = this.x.poker_out_len() >>> 0;
      return new TextDecoder().decode(new Uint8Array(this.x.memory.buffer, ptr, length));
    };
    let ok: number;
    try {
      ok = run(this.x);
    } catch (err) {
      // A trap: the panic hook has left its message in the buffer.
      throw new Error(`Game engine crashed: ${read() || (err as Error).message}`);
    }
    if (!ok) throw new Error(`Game engine: ${read()}`);
    return read();
  }

  /** Starts over in a fresh module instance. */
  async newMatch(seed: bigint): Promise<void> {
    this.x = await PokerEngine.instantiate(this.module);
    this.call((x) => x.poker_new(seed));
  }

  view(seat: number): View {
    return JSON.parse(this.call((x) => x.poker_view(seat)));
  }

  /** Exactly what the referee sends a bot for this decision, hidden cards redrawn from `viewSeed`. */
  botObservation(viewSeed: bigint): ArenaObservation {
    return { game: 'poker', ...JSON.parse(this.call((x) => x.poker_turn(viewSeed))) };
  }

  /** Both seats' cards in the last finished hand, also when it ended in a fold. A bot never gets these. */
  lastCards(): string[][] | null {
    const ids: number[][] | null = JSON.parse(this.call((x) => x.poker_last_cards()));
    return ids && ids.map((hand) => hand.map((id) => '23456789TJQKA'[id >> 2] + 'cdhs'[id & 3]));
  }

  apply(action: number): void {
    this.call((x) => x.poker_apply(action));
  }
}

/** The seat that wins the match even by folding every hand from here, or null. */
export function clinchedBy(view: View): number | null {
  if (view.terminal) return null;
  for (const seat of [0, 1]) {
    let left = view.cum_chips[seat] - view.total_commits[seat];
    // The button, which posts the small blind, is seat 0 in even hands.
    for (let hand = view.hand_number + 1; hand < view.max_hands; hand++)
      left -= hand % 2 === seat ? view.sb : view.bb;
    if (left > 0) return seat;
  }
  return null;
}

/** An engine action name ("raise_to 6") as text. */
export function describe(name: string): string {
  const [verb, chips] = name.split(' ');
  switch (verb) {
    case 'fold':
      return 'Fold';
    case 'check':
      return 'Check';
    case 'call':
      return `Call ${chips}`;
    case 'bet':
      return `Bet ${chips}`;
    case 'raise_to':
      return `Raise to ${chips}`;
    case 'all_in':
      return `All-in, ${chips}`;
    default:
      throw new Error(`Unknown poker action: ${name}`);
  }
}

const RANKS: Record<string, string> = { T: '10', J: 'Jack', Q: 'Queen', K: 'King', A: 'Ace' };
const SUITS: Record<string, [name: string, symbol: string]> = {
  c: ['clubs', '♣'],
  d: ['diamonds', '♦'],
  h: ['hearts', '♥'],
  s: ['spades', '♠']
};

export function cardFace(card: string) {
  const [rank, suit] = card;
  const [name, symbol] = SUITS[suit];
  return {
    rank: rank === 'T' ? '10' : rank,
    // The variation selector keeps the suit from being drawn as an emoji.
    symbol: symbol + '\uFE0E',
    red: suit === 'd' || suit === 'h',
    label: `${RANKS[rank] ?? rank} of ${name}`
  };
}

export const cardText = (card: string) => cardFace(card).rank + cardFace(card).symbol;
