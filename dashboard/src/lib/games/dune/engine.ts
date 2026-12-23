/**
 * The benchmark's own Dune engine (benchmark/rust_games/dune_native) compiled to WebAssembly.
 * Source of the module: dashboard/wasm/dune.
 */
import type { ArenaObservation } from '../../arena/arenaBot';

export interface Reward {
  solari: number;
  spice: number;
  water: number;
  cards: number;
  troops: number;
}

export interface Card {
  key: string;
  name: string;
  acquireCost: number;
  agentIcons: string[];
  agentRewards: Reward;
  revealRewards: Reward;
  revealPersuasion: number;
  revealSwords: number;
}

export interface Space {
  key: string;
  name: string;
  icon: string;
  faction: string | null;
  combat: boolean;
  rewards: Reward;
  cost: { solari: number; spice: number; water: number };
  occupiedBy: number[];
}

export interface Player {
  leader: string | null;
  vp: number;
  resources: { solari: number; spice: number; water: number; intrigue: number };
  troops: { conflict: number; garrison: number; strength: number; supply: number };
  influence: Record<string, number>;
  alliances: Record<string, boolean>;
  agents: { max: number; placed: number };
  reveal: { done: boolean; swords: number; remainingPersuasion: number };
  cards: {
    handCount: number;
    deckCount: number;
    discardCount: number;
    intrigueCount: number;
    played: Card[];
    discard: Card[];
    /** Own seat only. */
    hand?: Card[];
    intrigue?: Card[];
  };
}

export interface Observation {
  round: number;
  phase: string;
  firstPlayer: number;
  boardSpaces: Space[];
  conflict: { key: string; name: string; rewards: { rank: number; text: string }[] } | null;
  imperiumRow: Card[];
  reserves: { key: string; count: number; card: Card }[];
  players: Player[];
  snooperTopCard?: Card;
}

export interface View {
  current: number | null;
  terminal: boolean;
  winners: number[];
  /** Filled only when the viewing seat is to move. */
  legal: number[];
  names: string[];
  observation: Observation;
}

export interface Catalog {
  cards: Record<string, Card>;
  spaces: Space[];
  leaders: Record<string, { name: string; passive: { text: string }; signet: { text: string } }>;
  conflicts: Record<string, string>;
  /** Keys of the Scheme cards in the deck. */
  schemes: string[];
}

type Exports = {
  memory: WebAssembly.Memory;
  dune_out_ptr(): number;
  dune_out_len(): number;
  dune_new(seed: number): number;
  dune_view(seat: number): number;
  dune_legal(): number;
  dune_seat_state(viewSeed: bigint): number;
  dune_apply(action: number): number;
  dune_catalog(): number;
};

export class DuneEngine {
  private constructor(
    private module: WebAssembly.Module,
    private x: Exports
  ) {}

  static async load(bytes: BufferSource): Promise<DuneEngine> {
    const module = await WebAssembly.compile(bytes);
    return new DuneEngine(module, await DuneEngine.instantiate(module));
  }

  private static async instantiate(module: WebAssembly.Module): Promise<Exports> {
    return (await WebAssembly.instantiate(module, {})).exports as unknown as Exports;
  }

  private call(run: (x: Exports) => number): string {
    const read = () => {
      const ptr = this.x.dune_out_ptr() >>> 0;
      const length = this.x.dune_out_len() >>> 0;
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
  async newGame(seed: number): Promise<void> {
    this.x = await DuneEngine.instantiate(this.module);
    this.call((x) => x.dune_new(seed));
  }

  view(seat: number): View {
    return JSON.parse(this.call((x) => x.dune_view(seat)));
  }

  legal(): { player: number; legal: number[]; names: string[] } {
    return JSON.parse(this.call((x) => x.dune_legal()));
  }

  /** The seat to move's view of the state, resampled from `viewSeed`, as the referee serialises it. */
  seatState(viewSeed: bigint): string {
    return this.call((x) => x.dune_seat_state(viewSeed));
  }

  apply(action: number): void {
    this.call((x) => x.dune_apply(action));
  }

  catalog(): Catalog {
    return JSON.parse(this.call((x) => x.dune_catalog()));
  }
}

/** Exactly what the referee sends a bot for this decision (benchmark/arena/play.py `observation`). */
export function botObservation(engine: DuneEngine, viewSeed: bigint): ArenaObservation {
  const { player, legal, names } = engine.legal();
  return { player, game: 'dune', state: engine.seatState(viewSeed), legal, names };
}
