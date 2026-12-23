import { error } from '@sveltejs/kit';
import games from '#lib/generated/challenge.json';
import type { EntryGenerator, PageLoad } from './$types';

export const entries: EntryGenerator = () => games.map(({ key }) => ({ game: key }));

export const load: PageLoad = ({ params }) => {
  const game = games.find((g) => g.key === params.game);
  if (!game) error(404, 'No starter is available for this game.');
  return { game };
};
