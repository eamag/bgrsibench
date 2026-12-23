/**
 * Runs a zero-import wasm32 Harmonies bot inside a dedicated Web Worker so
 * heavy neural search never blocks the UI thread.
 *
 * Expected Wasm exports (same ABI as dashboard/arena/wasm/src/bot.rs):
 *   memory, input() -> ptr, capacity() -> usize, decide(len, seed) -> u32, optional reset()
 */

const WORKER_SOURCE = `
let exports = null;
const encoder = new TextEncoder();

self.onmessage = async ({ data }) => {
  const { id, type } = data;
  try {
    if (type === "init") {
      const res = await fetch(data.url, { cache: "no-store" });
      if (!res.ok) throw new Error("Failed to fetch Wasm bot: HTTP " + res.status);
      const bytes = await res.arrayBuffer();
      const mod = await WebAssembly.compile(bytes);
      if (WebAssembly.Module.imports(mod).length > 0) {
        throw new Error("Unexpected Wasm imports in bot module");
      }
      const inst = await WebAssembly.instantiate(mod, {});
      exports = inst.exports;
      self.postMessage({ id, ok: true });
      return;
    }
    if (!exports) throw new Error("Wasm bot not initialized");
    if (type === "reset") {
      if (typeof exports.reset === "function") exports.reset();
      self.postMessage({ id, ok: true });
      return;
    }
    if (type === "decide") {
      const encoded = encoder.encode(data.snapshot);
      const cap = exports.capacity();
      if (encoded.length === 0 || encoded.length > cap) {
        throw new Error("State JSON exceeds Wasm input buffer (" + encoded.length + " > " + cap + ")");
      }
      const ptr = exports.input();
      new Uint8Array(exports.memory.buffer, ptr, encoded.length).set(encoded);
      const action = exports.decide(encoded.length, data.seed >>> 0) >>> 0;
      if (action === 0xffffffff) throw new Error("Wasm bot returned invalid action");
      self.postMessage({ id, ok: true, action });
      return;
    }
    throw new Error("Unknown worker message: " + type);
  } catch (err) {
    self.postMessage({ id, ok: false, error: err && err.message ? err.message : String(err) });
  }
};
`;

export class WasmBotClient {
  private worker: Worker;
  private blobUrl: string;
  private nextId = 1;
  private pending = new Map<
    number,
    { resolve: (value: unknown) => void; reject: (err: Error) => void }
  >();
  private seed = (Date.now() ^ 0x9e3779b9) >>> 0;
  private ready: Promise<void>;

  constructor(wasmUrl: string) {
    const absUrl = new URL(wasmUrl, window.location.href).href;
    const blob = new Blob([WORKER_SOURCE], { type: 'text/javascript' });
    this.blobUrl = URL.createObjectURL(blob);
    this.worker = new Worker(this.blobUrl);
    this.worker.onmessage = ({ data }) => {
      const entry = this.pending.get(data.id);
      if (!entry) return;
      this.pending.delete(data.id);
      if (data.ok) entry.resolve(data.action);
      else entry.reject(new Error(data.error || 'Wasm bot error'));
    };
    this.worker.onerror = (ev) => {
      const err = new Error(ev.message || 'Wasm bot worker failed');
      for (const entry of this.pending.values()) entry.reject(err);
      this.pending.clear();
    };
    this.ready = this.call('init', { url: absUrl }).then(() => undefined);
  }

  private call(type: string, payload: Record<string, unknown> = {}): Promise<unknown> {
    return new Promise((resolve, reject) => {
      const id = this.nextId++;
      this.pending.set(id, { resolve, reject });
      this.worker.postMessage({ id, type, ...payload });
    });
  }

  async reset(): Promise<void> {
    await this.ready;
    await this.call('reset');
  }

  async decide(snapshot: string): Promise<number> {
    await this.ready;
    this.seed = (Math.imul(this.seed, 1664525) + 1013904223) >>> 0;
    const action = await this.call('decide', { snapshot, seed: this.seed });
    return Number(action);
  }

  dispose(): void {
    for (const entry of this.pending.values()) {
      entry.reject(new Error('Wasm bot disposed'));
    }
    this.pending.clear();
    this.worker.terminate();
    URL.revokeObjectURL(this.blobUrl);
  }
}
