// Each game page as Markdown, for agents that are given the link.
import { error } from '@sveltejs/kit';
import costs from '#lib/generated/costs.json';
import guides from '#lib/generated/guides.json';
import { costPoints, dollars } from '#lib/cost.ts';
import { catalog, currentGames } from '#lib/scores.ts';
import type { EntryGenerator, RequestHandler } from './$types';

export const prerender = true;
export const entries: EntryGenerator = () => currentGames.map((g) => ({ game: g.id }));

export const GET: RequestHandler = ({ params }) => {
  const entry = catalog.find((g) => g.id === params.game);
  const guide = (guides as Record<string, string>)[params.game];
  if (!entry || !guide) error(404, 'There is no page for this game.');
  const field = entry.canonical.field;
  const best = costPoints(costs, entry.id).filter((p) => p.best);
  const lines = [
    guide,
    '## Standings',
    '',
    ...(field.length
      ? [
          '| Rank | Model | Setup | Match points | Builds | Matches |',
          '| --- | --- | --- | --- | --- | --- |',
          ...field.map(
            (r) =>
              `| ${r.place} | ${r.model} | ${r.configuration} | ${r.pct.toFixed(1)}% | ${r.builds} | ${r.games} |`
          )
        ]
      : ['No bot has been scored on this game yet.']),
    ''
  ];
  if (best.length)
    lines.push(
      '## Price and strength',
      '',
      'Setups that no other setup beats on both API list price per bot and score:',
      '',
      ...best.map(
        (p) =>
          `- ${p.model} (${p.configuration}): ${p.estimated ? 'about ' : ''}${dollars(p.cost)}, ${p.score.toFixed(1)}%`
      ),
      ''
    );
  return new Response(lines.join('\n'), {
    headers: { 'content-type': 'text/markdown; charset=utf-8' }
  });
};
