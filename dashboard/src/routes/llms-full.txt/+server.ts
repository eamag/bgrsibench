// The leaderboard and every game's standings as plain text, rebuilt with the site.
import { catalog, combined } from '#lib/scores.ts';
import { REPO, SITE, SITE_NAME, SUMMARY } from '#lib/site.ts';

export const prerender = true;

export function GET() {
  const ranked = combined.models.filter((m) => m.place !== null);
  const lines = [
    '# ' + SITE_NAME,
    '',
    '> ' + SUMMARY,
    '',
    'A bot earns one match point for a win, half for a draw and none for a loss. A model’s',
    'combined score averages its share of points across every game where it has results (0–100).',
    'Builds and opponent pools differ between games and dates; see ' + SITE + '/methodology.',
    '',
    '## Model leaderboard',
    '',
    '| Rank | Model | Combined score | Games |',
    '| --- | --- | --- | --- |',
    ...ranked.map((m) => `| ${m.place} | ${m.name} | ${m.score!.toFixed(1)} | ${m.games.length} |`),
    ...catalog
      .filter((g) => g.canonical.field.length)
      .flatMap((g) => [
        '',
        '## ' + g.title,
        '',
        SITE + '/games/' + g.id,
        '',
        '| Rank | Model | Setup | Match points | Builds | Matches |',
        '| --- | --- | --- | --- | --- | --- |',
        ...g.canonical.field.map(
          (r) =>
            `| ${r.place} | ${r.model} | ${r.configuration} | ${r.pct.toFixed(1)}% | ${r.builds} | ${r.games} |`
        )
      ]),
    '',
    '## Source',
    '',
    '- Code: ' + REPO,
    '- Page for each game, with steps to enter a bot: ' + SITE + '/llms.txt',
    '- Results CSV: ' + SITE + '/data/results.csv',
    '- Head-to-head CSV: ' + SITE + '/data/matchups.csv',
    ''
  ];
  return new Response(lines.join('\n'), {
    headers: { 'content-type': 'text/plain; charset=utf-8' }
  });
}
