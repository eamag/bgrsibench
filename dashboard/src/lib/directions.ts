// Muse Ember 1.1 built one bot per game after reading a description of a
// strong bot. These bots stay outside the ranking because they got extra help.
// Points are against the other models' bots only, so both columns meet the
// same opponents. Source: the 25 December 2026 replay.
type Points = readonly [points: number, matches: number];
type Entry = {
  id: string;
  name: string;
  source: string;
  opponents: number;
  with: Points;
  without: readonly Points[];
};

export const base = 'Muse Ember 1.1';
export const name = base + ' (with directions)';
export const href = '/directions';

const entries: readonly Entry[] = [
  {
    id: 'rs_lotr_duel',
    name: 'Duel for Middle-earth',
    source: 'DeepSeek V4.1 Flash',
    opponents: 5,
    with: [147, 200],
    without: [
      [79.5, 200],
      [77, 200],
      [74.5, 200]
    ]
  },
  {
    id: 'tag_monopolydeal',
    name: 'Monopoly Deal',
    source: 'GPT-6.1 Terra',
    opponents: 9,
    with: [274, 360],
    without: [
      [278, 360],
      [167, 360],
      [263, 360]
    ]
  },
  {
    id: 'amazons8',
    name: 'Amazons',
    source: 'Gemini Helium',
    opponents: 40,
    with: [359, 480],
    without: [
      [226, 480],
      [381, 480],
      [344, 480]
    ]
  },
  {
    id: 'rs_dune_native',
    name: 'Dune: Imperium',
    source: 'Gemini Helium',
    opponents: 4,
    with: [87.5, 160],
    without: [[78, 160]]
  },
  {
    id: 'tag_cantstop',
    name: 'Can’t Stop',
    source: 'Gemini Helium',
    opponents: 7,
    with: [152, 280],
    without: []
  },
  {
    id: 'havannah6',
    name: 'Havannah',
    source: 'Gemini Helium',
    opponents: 12,
    with: [241, 480],
    without: [
      [183, 480],
      [223, 480],
      [117, 480]
    ]
  },
  {
    id: 'backgammon',
    name: 'Backgammon',
    source: 'Gemini Helium',
    opponents: 17,
    with: [341, 680],
    without: [
      [77, 680],
      [492, 680],
      [392, 680]
    ]
  }
];

const share = ([points, matches]: Points) => (100 * points) / matches;
export const mean = (values: readonly number[]) =>
  values.reduce((sum, value) => sum + value, 0) / values.length;

export const results = entries
  .map((e) => ({
    ...e,
    score: share(e.with),
    // Null where no build without directions runs on the current engine.
    baseline: e.without.length ? mean(e.without.map(share)) : null
  }))
  .sort((a, b) => b.score - a.score);

export const score = mean(results.map((r) => r.score));
const compared = results.filter((r) => r.baseline !== null);
export const comparedGames = compared.length;
export const gain = mean(compared.map((r) => r.score - r.baseline!));
