// Each model built one bot per game after reading a description of a strong
// bot. These bots stay outside the ranking because they got extra help.
// Points are against the other models' bots only, so both columns meet the
// same opponents. Hy4.1's field also leaves out Muse Ember's bots.
// Sources: leagues of 25 to 29 December 2026.
type Points = readonly [points: number, matches: number];
type Entry = {
  id: string;
  name: string;
  source: string;
  opponents: number;
  with: Points;
  without: readonly Points[];
};

const muse: readonly Entry[] = [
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

const hy4: readonly Entry[] = [
  {
    id: 'rs_dune_native',
    name: 'Dune: Imperium',
    source: 'Gemini Helium',
    opponents: 4,
    with: [110.5, 160],
    without: []
  },
  {
    id: 'rs_lotr_duel',
    name: 'Duel for Middle-earth',
    source: 'DeepSeek V4.1 Flash',
    opponents: 4,
    with: [84.5, 160],
    without: [
      [12.5, 160],
      [13, 160]
    ]
  },
  {
    id: 'havannah6',
    name: 'Havannah',
    source: 'Gemini Helium',
    opponents: 11,
    with: [154, 440],
    without: [[86, 440]]
  },
  {
    id: 'backgammon',
    name: 'Backgammon',
    source: 'Gemini Helium',
    opponents: 16,
    with: [162, 640],
    without: [[369, 640]]
  },
  {
    id: 'amazons8',
    name: 'Amazons',
    source: 'Gemini Helium',
    opponents: 38,
    with: [78, 456],
    without: [[287, 456]]
  },
  {
    id: 'tag_cantstop',
    name: 'Can’t Stop',
    source: 'Gemini Helium',
    opponents: 6,
    with: [0, 240],
    without: [[123, 240]]
  }
];

const share = ([points, matches]: Points) => (100 * points) / matches;
const mean = (values: readonly number[]) =>
  values.reduce((sum, value) => sum + value, 0) / values.length;

function summary(id: string, model: string, baseline: string, entries: readonly Entry[]) {
  const results = entries
    .map((e) => ({
      ...e,
      score: share(e.with),
      // Null where no build without directions runs on the current engine.
      before: e.without.length ? mean(e.without.map(share)) : null
    }))
    .sort((a, b) => b.score - a.score);
  const compared = results.filter((r) => r.before !== null);
  return {
    id,
    model,
    baseline,
    name: model + ' (with directions)',
    href: '/directions#' + id,
    results,
    score: mean(results.map((r) => r.score)),
    comparedGames: compared.length,
    gain: mean(compared.map((r) => r.score - r.before!))
  };
}

export const muse11 = summary('muse', 'Muse Ember 1.1', 'Muse Ember 1.1', muse);
export const hy41 = summary('hy4', 'Hy4.1 Flash', 'Hy4 Flash', hy4);
export const models = [muse11, hy41];
export type DirectedModel = (typeof models)[number];
