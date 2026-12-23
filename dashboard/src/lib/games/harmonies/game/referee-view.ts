// What the benchmark referee would send a submitted bot in a position of this page's engine. The work is
// done by the referee's own Rust code (dashboard/wasm/harmonies-referee).

import type { ArenaObservation } from '../../../arena/arenaBot.js';

export interface RefereeModule {
  memory: WebAssembly.Memory;
  input(len: number): number;
  observe(seed: bigint): bigint;
}

export async function instantiateReferee(bytes: BufferSource): Promise<RefereeModule> {
  const instance = await WebAssembly.instantiate(await WebAssembly.compile(bytes), {});
  return instance.exports as unknown as RefereeModule;
}

/** `snapshot` is the engine state JSON; `seed` resamples everything the seat to move cannot see. */
export function refereeObservation(
  referee: RefereeModule,
  snapshot: string,
  seed: bigint
): ArenaObservation {
  const bytes = new TextEncoder().encode(snapshot);
  const at = referee.input(bytes.length) >>> 0;
  new Uint8Array(referee.memory.buffer, at, bytes.length).set(bytes);
  const out = BigInt.asUintN(64, referee.observe(seed));
  if (!out) throw new Error('The referee could not read this position');
  const view = new Uint8Array(referee.memory.buffer, Number(out >> 32n), Number(out & 0xffffffffn));
  return { game: 'harmonies', ...JSON.parse(new TextDecoder().decode(view)) };
}
