import { error, redirect } from '@sveltejs/kit';
import guides from '#lib/generated/guides.json';
import { catalog, currentGames } from '#lib/scores.ts';
import type { EntryGenerator, PageServerLoad } from './$types';

// Short names such as /games/harmonies lead to the page of that game.
const aliases = new Map(currentGames.filter((g) => g.key !== g.id).map((g) => [g.key, g.id]));

export const entries: EntryGenerator = () =>
  [...catalog.map((g) => g.id), ...aliases.keys()].map((game) => ({ game }));

export const load: PageServerLoad = ({ params }) => {
  const id = aliases.get(params.game);
  if (id) redirect(308, '/games/' + id);
  const entry = catalog.find((g) => g.id === params.game);
  if (!entry) error(404, 'There is no page for this game.');
  // Loaded on the server so that each page ships only its own instructions.
  return { entry, guide: (guides as Record<string, string>)[entry.id] ?? null };
};
