// @ts-ignore: vitest is not a dependency; `bun test` provides this module.
import { describe, expect, test } from 'vitest';
import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { CHANCE, O, SpielBackgammon, X } from './spielBackgammon';

type Position = { text: string; legal: number[]; names: string[] };
type Game = { actions: number[]; final: string; sha256: string; positions?: Position[] };

// pyspiel games from fixtures/generate.py. BG_FIXTURES points at a bigger local set.
const games: Game[] = JSON.parse(
  readFileSync(
    process.env.BG_FIXTURES ?? new URL('./fixtures/openspiel.json', import.meta.url),
    'utf8'
  )
);

describe('SpielBackgammon', () => {
  test('reproduces pyspiel strings, legal ids and action names at every position', () => {
    const seen = { extraTurn: 0, bar: 0, borneOff: 0, pass: 0 };
    for (const [n, game] of games.entries()) {
      const state = new SpielBackgammon();
      const digest = createHash('sha256');
      for (const [i, action] of game.actions.entries()) {
        const text = state.toString();
        const legal = state.legalActions();
        const names = legal.map((a) => state.actionName(a));
        const expected = game.positions?.[i];
        if (expected) expect({ text, legal, names }).toEqual(expected);
        if (state.player === CHANCE) digest.update(text);
        else {
          digest.update(`${text}${legal.join(',')}\n${names.join(';')}\n`);
          if (state.extraTurn) seen.extraTurn++;
          if (state.bar[X] + state.bar[O] > 0) seen.bar++;
          if (state.off[X] + state.off[O] > 0) seen.borneOff++;
          if (names[0] === 'Pass') seen.pass++;
        }
        state.apply(action);
      }
      expect(state.toString()).toBe(game.final);
      expect(state.isTerminal()).toBe(true);
      expect([n, digest.digest('hex')]).toEqual([n, game.sha256]);
    }
    for (const count of Object.values(seen)) expect(count).toBeGreaterThan(0);
  });
});
