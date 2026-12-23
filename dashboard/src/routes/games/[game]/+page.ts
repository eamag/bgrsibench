import { error } from '@sveltejs/kit';
import { catalog } from '#lib/scores.ts';
import type { PageLoad, EntryGenerator } from './$types';

export const entries: EntryGenerator = () => catalog.map((g) => ({ game: g.id }));
export const load: PageLoad = ({ params }) => {
  const entry = catalog.find((g) => g.id === params.game);
  if (!entry) error(404, 'No peer results have been recorded for this game.');
  return { entry };
};
