/* tslint:disable */
/* eslint-disable */

export class WasmGame {
  free(): void;
  [Symbol.dispose](): void;
  /**
   * Lets a bot choose and play one action for the current player. Returns the action id.
   */
  bot_step(bot_type: string, mcts_iterations: number): number;
  current_player(): number;
  /**
   * Which spaces score what for one player: drives the scoring overlays.
   */
  get_explain_json(player_idx: number): string;
  /**
   * The spaces forming `card_id`'s habitat with its cube on `hex`, or empty if there is none.
   */
  get_habitat(player_idx: number, card_id: number, hex: number): Uint8Array;
  get_legal_actions(): Uint32Array;
  get_scores_json(): string;
  get_state_json(): string;
  /**
   * Winning player indices (more than one on a shared victory).
   */
  get_winners(): Uint8Array;
  is_game_over(): boolean;
  /**
   * Replaces the whole game state. Board bitboards are rebuilt from the stacks, so a state
   * whose stacks were edited by hand (tutorial positions, undo snapshots) loads correctly.
   */
  load_state_json(json: string): void;
  constructor(num_players: number, side: number, seed: number);
  step(action_id: number): boolean;
}

export function get_all_cards_json(): string;

export type InitInput = RequestInfo | URL | Response | BufferSource | WebAssembly.Module;

export interface InitOutput {
  readonly memory: WebAssembly.Memory;
  readonly __wbg_wasmgame_free: (a: number, b: number) => void;
  readonly get_all_cards_json: () => [number, number, number, number];
  readonly wasmgame_bot_step: (
    a: number,
    b: number,
    c: number,
    d: number
  ) => [number, number, number];
  readonly wasmgame_current_player: (a: number) => number;
  readonly wasmgame_get_explain_json: (a: number, b: number) => [number, number, number, number];
  readonly wasmgame_get_habitat: (a: number, b: number, c: number, d: number) => [number, number];
  readonly wasmgame_get_legal_actions: (a: number) => [number, number];
  readonly wasmgame_get_scores_json: (a: number) => [number, number, number, number];
  readonly wasmgame_get_state_json: (a: number) => [number, number, number, number];
  readonly wasmgame_get_winners: (a: number) => [number, number];
  readonly wasmgame_is_game_over: (a: number) => number;
  readonly wasmgame_load_state_json: (a: number, b: number, c: number) => [number, number];
  readonly wasmgame_new: (a: number, b: number, c: number) => number;
  readonly wasmgame_step: (a: number, b: number) => [number, number, number];
  readonly __wbindgen_externrefs: WebAssembly.Table;
  readonly __externref_table_dealloc: (a: number) => void;
  readonly __wbindgen_free: (a: number, b: number, c: number) => void;
  readonly __wbindgen_malloc: (a: number, b: number) => number;
  readonly __wbindgen_realloc: (a: number, b: number, c: number, d: number) => number;
  readonly __wbindgen_start: () => void;
}

export type SyncInitInput = BufferSource | WebAssembly.Module;

/**
 * Instantiates the given `module`, which can either be bytes or
 * a precompiled `WebAssembly.Module`.
 *
 * @param {{ module: SyncInitInput }} module - Passing `SyncInitInput` directly is deprecated.
 *
 * @returns {InitOutput}
 */
export function initSync(module: { module: SyncInitInput } | SyncInitInput): InitOutput;

/**
 * If `module_or_path` is {RequestInfo} or {URL}, makes a request and
 * for everything else, calls `WebAssembly.instantiate` directly.
 *
 * @param {{ module_or_path: InitInput | Promise<InitInput> }} module_or_path - Passing `InitInput` directly is deprecated.
 *
 * @returns {Promise<InitOutput>}
 */
export default function __wbg_init(
  module_or_path?:
    { module_or_path: InitInput | Promise<InitInput> } | InitInput | Promise<InitInput>
): Promise<InitOutput>;
