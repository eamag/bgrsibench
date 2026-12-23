/**
 * Runs an arena WASM bot (the leaderboard submission ABI, see submissions/wasm_sdk/src/lib.rs) in a Web Worker.
 * One instance lives for one game: call newGame() before each game.
 */

export interface ArenaObservation {
  /** Seat to move, 0 or 1. */
  player: number;
  /** Game id from submissions/games.toml. */
  game: string;
  /** OpenSpiel games: the observation string. Rust games: the referee's seat view as JSON. */
  state: string;
  info?: string;
  /** OpenSpiel perfect-information games: every action id so far, chance included. */
  history?: number[];
  /** Legal action ids, in the engine's order. */
  legal: number[];
  /** Action names, same order as `legal`. */
  names: string[];
}

/** AOB1: u32 player, str game, str state, str info, u32 n + history, u32 n + (u32 id, str name). */
export function encodeObservation(obs: ArenaObservation): Uint8Array {
  const encoder = new TextEncoder();
  const parts: Uint8Array[] = [encoder.encode('AOB1')];
  const u32 = (value: number) => {
    const bytes = new Uint8Array(4);
    new DataView(bytes.buffer).setUint32(0, value, true);
    parts.push(bytes);
  };
  const str = (text: string) => {
    const bytes = encoder.encode(text);
    u32(bytes.length);
    parts.push(bytes);
  };
  u32(obs.player);
  str(obs.game);
  str(obs.state);
  str(obs.info ?? '');
  const history = obs.history ?? [];
  u32(history.length);
  history.forEach(u32);
  u32(obs.legal.length);
  obs.legal.forEach((action, i) => {
    u32(action);
    str(obs.names[i] ?? '');
  });
  const out = new Uint8Array(parts.reduce((n, p) => n + p.length, 0));
  let at = 0;
  for (const part of parts) {
    out.set(part, at);
    at += part.length;
  }
  return out;
}

// The referee gives about 1e9 fuel units per second of move time. A browser cannot count instructions, so
// fuel_left() here is the remaining wall-clock budget at that rate.
const WORKER_SOURCE = `
let module = null;
let instance = null;
let deadline = 0;

async function instantiate() {
  const imports = { arena: { fuel_left: () => BigInt(Math.max(0, Math.round((deadline - performance.now()) * 1e6))) } };
  instance = await WebAssembly.instantiate(module, imports);
  if (instance.exports.arena_abi_version() !== 1) throw new Error("Unsupported bot ABI version");
}

self.onmessage = async ({ data }) => {
  const { id, type } = data;
  try {
    if (type === "load") {
      const res = await fetch(data.url);
      if (!res.ok) throw new Error("Failed to fetch bot: HTTP " + res.status);
      module = await WebAssembly.compile(await res.arrayBuffer());
      await instantiate();
    } else if (type === "new") {
      await instantiate();
    } else if (type === "decide") {
      const x = instance.exports;
      const ptr = x.arena_input(data.bytes.length) >>> 0;
      if (!ptr) throw new Error("Observation too large for the bot");
      new Uint8Array(x.memory.buffer, ptr, data.bytes.length).set(data.bytes);
      deadline = performance.now() + data.budgetMs;
      const index = x.arena_decide(data.bytes.length, BigInt(data.seed)) >>> 0;
      self.postMessage({ id, ok: true, index });
      return;
    }
    self.postMessage({ id, ok: true });
  } catch (err) {
    self.postMessage({ id, ok: false, error: String((err && err.message) || err) });
  }
};
`;

export class ArenaBot {
  private worker: Worker;
  private nextId = 1;
  private seed = (Date.now() ^ 0x9e3779b9) >>> 0;
  private pending = new Map<number, { resolve: (v: number) => void; reject: (e: Error) => void }>();
  private ready: Promise<number>;

  constructor(
    wasmUrl: string,
    private moveTimeMs: number
  ) {
    const blobUrl = URL.createObjectURL(new Blob([WORKER_SOURCE], { type: 'text/javascript' }));
    this.worker = new Worker(blobUrl);
    URL.revokeObjectURL(blobUrl);
    this.worker.onmessage = ({ data }) => {
      const entry = this.pending.get(data.id);
      if (!entry) return;
      this.pending.delete(data.id);
      if (data.ok) entry.resolve(data.index ?? 0);
      else entry.reject(new Error(data.error));
    };
    this.worker.onerror = (event) => this.fail(new Error(event.message || 'Bot worker failed'));
    this.ready = this.send({ type: 'load', url: new URL(wasmUrl, window.location.href).href });
  }

  private send(message: Record<string, unknown>): Promise<number> {
    const id = this.nextId++;
    return new Promise((resolve, reject) => {
      this.pending.set(id, { resolve, reject });
      this.worker.postMessage({ ...message, id });
    });
  }

  private fail(error: Error) {
    for (const entry of this.pending.values()) entry.reject(error);
    this.pending.clear();
  }

  /** Resolves once the bot is compiled. */
  async load(): Promise<void> {
    await this.ready;
  }

  async newGame(): Promise<void> {
    await this.ready;
    await this.send({ type: 'new' });
  }

  /** The chosen action id (one of obs.legal). */
  async decide(obs: ArenaObservation): Promise<number> {
    await this.ready;
    this.seed = (Math.imul(this.seed, 1664525) + 1013904223) >>> 0;
    const index = await this.send({
      type: 'decide',
      bytes: encodeObservation(obs),
      seed: this.seed,
      budgetMs: this.moveTimeMs
    });
    if (index >= obs.legal.length) throw new Error('Bot chose an illegal action');
    return obs.legal[index];
  }

  dispose(): void {
    this.fail(new Error('Bot disposed'));
    this.worker.terminate();
  }
}
