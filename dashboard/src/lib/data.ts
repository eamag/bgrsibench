import archive from './generated/results.json';
import { cohortLabels } from './generated/cohorts.ts';
import type { RecordRow } from '../../scripts/data.ts';

export function number(n: number) {
  return n.toLocaleString('en-US', { maximumFractionDigits: 1 });
}
export const records = archive.rows.map(
  (values) => Object.fromEntries(archive.columns.map((key, i) => [key, values[i]])) as RecordRow
);

export function gameNames(rows: RecordRow[]) {
  return [...new Map(rows.map((r) => [r.game_id, r.game])).entries()].sort((a, b) =>
    a[1].localeCompare(b[1], 'en')
  );
}

export function resultLabel(value: string) {
  return value.replace(/\bleagues?\b/gi, (word) =>
    word[0] === word[0].toUpperCase() ? 'Results' : 'results'
  );
}

export function cohortName(id: string) {
  const label = cohortLabels[id];
  if (label) return resultLabel(label);
  return resultLabel(
    id
      .replace(/\/league$/, '')
      .replace(/^_/, '')
      .replaceAll('_', ' ')
      .replace(/2026(\d\d)(\d\d)/g, '2026-$1-$2')
      .replace('t3 ', 'T3 ')
      .replace('nocap ', 'Uncapped ')
      .replace('gapfill', 'gap fill')
      .replace(/^[a-z]/, (c) => c.toUpperCase())
  );
}

// Practice ports are adaptations. Their identity is independent of the score table.
export const ports = [
  {
    id: 'gemini_helium',
    slug: 'gemini-helium',
    name: 'Gemini Helium',
    style: 'Combines a trained network with a search over future turns.'
  },
  {
    id: 'mistral',
    slug: 'mistral-large-4-vibe',
    name: 'Mistral Large 4',
    style: 'Looks up to 26 actions ahead and values unfinished terrain.'
  },
  {
    id: 'deepseek',
    slug: 'deepseek-v4-1-flash-vibe',
    name: 'DeepSeek V4.1 Flash 1017',
    style: 'Plays out longer sequences, favouring animal cubes and tall stacks.'
  }
];
