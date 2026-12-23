/* tslint:disable */
/* eslint-disable */
export const memory: WebAssembly.Memory;
export const __wbg_wasmgame_free: (a: number, b: number) => void;
export const get_all_cards_json: () => [number, number, number, number];
export const wasmgame_bot_step: (
  a: number,
  b: number,
  c: number,
  d: number
) => [number, number, number];
export const wasmgame_current_player: (a: number) => number;
export const wasmgame_get_explain_json: (a: number, b: number) => [number, number, number, number];
export const wasmgame_get_habitat: (a: number, b: number, c: number, d: number) => [number, number];
export const wasmgame_get_legal_actions: (a: number) => [number, number];
export const wasmgame_get_scores_json: (a: number) => [number, number, number, number];
export const wasmgame_get_state_json: (a: number) => [number, number, number, number];
export const wasmgame_get_winners: (a: number) => [number, number];
export const wasmgame_is_game_over: (a: number) => number;
export const wasmgame_load_state_json: (a: number, b: number, c: number) => [number, number];
export const wasmgame_new: (a: number, b: number, c: number) => number;
export const wasmgame_step: (a: number, b: number) => [number, number, number];
export const __wbindgen_externrefs: WebAssembly.Table;
export const __externref_table_dealloc: (a: number) => void;
export const __wbindgen_free: (a: number, b: number, c: number) => void;
export const __wbindgen_malloc: (a: number, b: number) => number;
export const __wbindgen_realloc: (a: number, b: number, c: number, d: number) => number;
export const __wbindgen_start: () => void;
