import { expect, test } from 'bun:test';
import { describeAction, parseAction, SCHEMES, spaceText } from './describe';
import { botObservation, DuneEngine } from './engine';

// Engine keys (snake_case) or an unparsed action mean the page would show internal text.
const unreadable = /_|\(|=|unknown|undefined/;

test('the committed engine plays whole games and every action has a readable label', async () => {
  const wasm = await Bun.file(new URL('./dune_engine.wasm', import.meta.url)).arrayBuffer();
  const engine = await DuneEngine.load(wasm);
  await engine.newGame(0);
  const catalog = engine.catalog();
  expect(catalog.schemes.filter((key) => !SCHEMES[key])).toEqual([]);
  for (const space of catalog.spaces) expect(spaceText(space)).not.toContain('_');

  for (let seed = 0; seed < 20; seed++) {
    await engine.newGame(seed);
    let steps = 0;
    while (!engine.view(0).terminal) {
      const conflict = engine.view(0).observation.conflict?.key;
      const observation = botObservation(engine, BigInt(steps));
      for (const name of observation.names) {
        const label = describeAction(name, catalog, conflict);
        // Takes the name of the action along, so a failure says which one.
        expect([name, unreadable.test(label.replace(/\(.*\)$/, ''))]).toEqual([name, false]);
      }
      engine.apply(observation.legal[(seed * 31 + steps * 17) % observation.legal.length]);
      expect(++steps).toBeLessThan(2000);
    }
  }
});

test('the page view hides other seats and bot state is deterministic in the view seed', async () => {
  const wasm = await Bun.file(new URL('./dune_engine.wasm', import.meta.url)).arrayBuffer();
  const engine = await DuneEngine.load(wasm);
  await engine.newGame(7);
  const { players } = engine.view(1).observation;
  expect(players[1].cards.hand).toHaveLength(5);
  for (const seat of [0, 2, 3]) expect(players[seat].cards.hand).toBeUndefined();
  expect(engine.seatState(5n)).toBe(engine.seatState(5n));
  expect(engine.seatState(5n)).not.toBe(engine.seatState(6n));
});

test('a purchase onto the top of the deck is read as one', () => {
  expect(parseAction('acquire(source=row, card=scout, row=0, to_top_deck)')).toMatchObject({
    kind: 'acquire',
    card: 'scout',
    top: true
  });
  expect(parseAction('acquire(source=reserve, card=arrakis_liaison)')).toMatchObject({
    top: false
  });
});
