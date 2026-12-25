import games from '#lib/generated/challenge.json';
import { combined, currentGames, setups } from '#lib/scores.ts';
import { SITE } from '#lib/site.ts';

export const prerender = true;

export function GET() {
  const paths = [
    '/',
    '/games',
    '/methodology',
    '/directions',
    '/play',
    '/play/backgammon',
    '/play/harmonies',
    '/play/harmonies/strategy',
    '/play/dune',
    '/play/dune/strategy',
    '/play/poker',
    ...currentGames.map((g) => '/games/' + g.id),
    ...games.map((g) => '/build/' + g.key),
    ...new Set([...combined.models, ...setups.models].map((m) => '/models/' + m.slug))
  ];
  const urls = paths.map((path) => '  <url><loc>' + SITE + path + '</loc></url>').join('\n');
  return new Response(
    '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n' +
      urls +
      '\n</urlset>\n',
    { headers: { 'content-type': 'application/xml' } }
  );
}
