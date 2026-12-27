import { expect, test } from 'bun:test';
import { cardFace, clinchedBy, describe, FOLD, PokerEngine } from './engine';

const load = async () =>
  PokerEngine.load(await Bun.file(new URL('./poker_engine.wasm', import.meta.url)).arrayBuffer());

test('the committed engine plays whole matches and every action has a label', async () => {
  const engine = await load();
  for (let seed = 0; seed < 20; seed++) {
    await engine.newMatch(BigInt(seed));
    let steps = 0;
    while (!engine.view(0).terminal) {
      const { legal, names, player } = engine.botObservation(BigInt(steps));
      expect(engine.view(0).current_player).toBe(player);
      for (const name of names) expect(describe(name)).not.toMatch(/_|undefined/);
      engine.apply(legal[(seed * 31 + steps * 17) % Math.min(legal.length, 5)]);
      expect(++steps).toBeLessThan(5000);
    }
    const { cum_chips, hand_number } = engine.view(0);
    expect(hand_number).toBe(50);
    expect(cum_chips[0] + cum_chips[1]).toBe(0);
  }
});

test('a bot is sent its own cards and a redrawn guess at the others', async () => {
  const engine = await load();
  await engine.newMatch(7n);
  const states = Array.from({ length: 8 }, (_, i) =>
    JSON.parse(engine.botObservation(BigInt(i)).state)
  );
  expect(new Set(states.map((s) => String(s.hole[0]))).size).toBe(1);
  expect(new Set(states.map((s) => String(s.hole[1]))).size).toBeGreaterThan(1);
  expect(engine.view(0).hole_cards).not.toEqual(engine.view(1).hole_cards);
  expect(engine.view(0)).not.toHaveProperty('deck');
});

test('both hands can be read once a hand is over, also after a fold', async () => {
  const engine = await load();
  await engine.newMatch(3n);
  const cards = [engine.view(0).hole_cards, engine.view(1).hole_cards];
  expect(engine.lastCards()).toBeNull();
  engine.apply(FOLD);
  expect(engine.view(0).last_hand?.shown_hands).toBeNull();
  expect(engine.lastCards()).toEqual(cards);
  expect(engine.view(0).hole_cards).not.toEqual(cards[0]);
});

test('a match is clinched once the lead covers the blinds still to post', async () => {
  const engine = await load();
  await engine.newMatch(1n);
  const view = engine.view(0);
  expect(clinchedBy(view)).toBeNull();
  // Seat 0 has posted 1 in hand 1 and owes 2 in 25 hands and 1 in 24.
  expect(clinchedBy({ ...view, cum_chips: [75, -75] })).toBeNull();
  expect(clinchedBy({ ...view, cum_chips: [76, -76] })).toBe(0);
  expect(clinchedBy({ ...view, cum_chips: [-90, 90] })).toBe(1);
});

test('cards read as rank and suit', () => {
  expect(cardFace('Td')).toMatchObject({ rank: '10', red: true, label: '10 of diamonds' });
  expect(cardFace('As')).toMatchObject({ rank: 'A', red: false, label: 'Ace of spades' });
});
