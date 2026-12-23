// @ts-ignore: vitest is not a dependency; `bun test` provides this module.
import { beforeAll, describe, expect, test } from 'vitest';
import { readFileSync } from 'node:fs';
import { ArenaGame, webBoard } from './arenaOpponent';
import { applyBotStep, START_BOARD, switchSides } from './boardUtils';
import { SpielBackgammon } from './spielBackgammon';

type Candidate = { position: number[] };

const nard = new URL('../../../../../static/nard/wasm/', import.meta.url);
// The page's own move generator, so the two rule sets are compared as the player meets them.
let wildbg: any;

beforeAll(async () => {
  const module = await import(/* @vite-ignore */ new URL('wildbg_engine.js', nard).href);
  await module.default({
    module_or_path: readFileSync(new URL('wildbg_engine_bg.wasm', nard))
  });
  wildbg = new module.Wildbg();
});

function random(seed: number) {
  return (n: number) => {
    seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0;
    return Math.floor((seed / 2 ** 32) * n);
  };
}

/** Every board OpenSpiel can reach this turn. */
function reachable(state: SpielBackgammon, seat = state.player, out = new Set<string>()) {
  for (const action of state.legalActions()) {
    const after = state.clone();
    after.apply(action);
    if (after.player === seat && !after.isTerminal()) reachable(after, seat, out);
    else out.add(webBoard(after).join());
  }
  return out;
}

const key = (board: number[]) => board.map((v) => v + 0).join();

describe('arena opponent', () => {
  test('starts from the same board', () => {
    expect(webBoard(new SpielBackgammon())).toEqual([...START_BOARD]);
  });

  test('rerolls only an opening double', () => {
    const rolls: [number, number][] = [
      [3, 3],
      [5, 2]
    ];
    expect(new ArenaGame().rollDice(() => rolls.shift()!)).toEqual([5, 2]);
  });

  test('follows whole web games on both sides', async () => {
    const seen = { double: 0, hit: 0, bar: 0, borneOff: 0 };
    for (let seed = 1; seed <= Number(process.env.BG_GAMES ?? 3); seed++) {
      const pick = random(seed);
      const roll = (): [number, number] => [pick(6) + 1, pick(6) + 1];
      const game = new ArenaGame();
      let board = [...START_BOARD];

      for (let turn = 0; wildbg.result(Int8Array.from(board)) === 'ongoing'; turn++) {
        const human = turn % 2 === 0;
        const dice = game.rollDice(roll);
        const view = human ? board : switchSides(board);
        const moves: Candidate[] = wildbg.analyze(
          Int8Array.from(view),
          dice[0],
          dice[1],
          true
        ).moves;
        const webLegal = moves.map((m) => key(human ? m.position : switchSides(m.position)));
        if (dice[0] === dice[1]) seen.double++;

        if (human) {
          // Every play the page allows must have an OpenSpiel translation.
          const after = game.state.clone();
          after.apply(chanceId(after, 0, dice));
          const spiel = reachable(after);
          for (const board of webLegal) expect(spiel.has(board)).toBe(true);
          const chosen = moves[pick(4) ? 0 : pick(moves.length)];
          game.recordTurn(dice, chosen.position);
          board = chosen.position.map((v) => v + 0);
        } else {
          const bar = board[25];
          const choice = await game.playBot(dice, async (obs) => obs.legal[pick(obs.legal.length)]);
          // The page animates the bot's steps one by one; they must end where OpenSpiel is.
          const animated = choice.play.reduce(applyBotStep, board);
          board = switchSides(choice.position).map((v) => v + 0);
          expect(key(animated)).toBe(key(board));
          // OpenSpiel is laxer than the page only about splitting a double.
          if (dice[0] !== dice[1]) expect(webLegal).toContain(key(board));
          if (board[25] > bar) seen.hit++;
        }
        expect(key(webBoard(game.state))).toBe(key(board));
        if (board[25] || board[0]) seen.bar++;
        if (board.reduce((n, v) => n + Math.abs(v), 0) < 30) seen.borneOff++;
      }
      expect(game.state.isTerminal()).toBe(true);
    }
    for (const count of Object.values(seen)) expect(count).toBeGreaterThan(0);
  }, 300_000);
});

/** The id the game itself would record for this roll. */
function chanceId(state: SpielBackgammon, seat: number, [a, b]: [number, number]) {
  const probe = new ArenaGame();
  probe.state = state.clone();
  return probe.chanceAction(seat, [a, b]);
}
