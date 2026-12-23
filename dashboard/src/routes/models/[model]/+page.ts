import { error } from '@sveltejs/kit';
import { combined, setups } from '#lib/scores.ts';
import type { PageLoad, EntryGenerator } from './$types';

export const entries: EntryGenerator = () => {
  const slugs = new Set([
    ...combined.models.map((m) => m.slug),
    ...setups.models.map((m) => m.slug)
  ]);
  return [...slugs].map((model) => ({ model }));
};
export const load: PageLoad = ({ params }) => {
  const model = combined.models.find((m) => m.slug === params.model);
  if (model) return { model, setup: false };
  const setup = setups.models.find((m) => m.slug === params.model);
  if (setup) return { model: setup, setup: true };
  error(404, 'No model or setup has this identifier.');
};
