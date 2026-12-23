<script lang="ts">
  import Seo from '#lib/Seo.svelte';
  import { SITE } from '#lib/site.ts';
  import RunLinks from '#lib/RunLinks.svelte';
  import { ArrowLeft, ArrowRight, ExternalLink } from '@lucide/svelte';
  import type { PageProps } from './$types';
  import { cohortName } from '#lib/data.ts';
  import { bggFor, variantFor } from '#lib/bgg.ts';
  import GameMark from '#lib/GameMark.svelte';
  import ScoreTable from '#lib/ScoreTable.svelte';
  import { viewState } from '#lib/view.svelte.ts';
  import { effort, pending, practiceFor } from '#lib/scores.ts';
  const view = viewState();
  let { data }: PageProps = $props();
  const entry = $derived(data.entry);
  const bgg = $derived(bggFor(entry.id));
  const variant = $derived(variantFor(entry.id));
  const practice = $derived(practiceFor(entry.id));
  const requested = $derived(view.params.get('cohort'));
  const filtered = $derived(
    requested === effort ? (entry.scoreSets.find((s) => s.cohort === effort) ?? null) : null
  );
  const current = $derived(filtered ?? entry.canonical);
  const leader = $derived(entry.canonical.field[0]);
  const description = $derived(
    entry.title +
      ' bots built by AI coding agents, ranked by match points against each other.' +
      (leader ? ' Leader: ' + leader.model + ' with ' + leader.pct.toFixed(1) + '%.' : '')
  );
  const jsonLd = $derived([
    {
      '@type': 'BreadcrumbList',
      itemListElement: [
        ['Leaderboard', SITE + '/'],
        ['Results by game', SITE + '/games'],
        [entry.title, SITE + '/games/' + entry.id]
      ].map(([name, item], i) => ({ '@type': 'ListItem', position: i + 1, name, item }))
    },
    {
      '@type': 'ItemList',
      name: entry.title + ' bot ranking',
      itemListElement: entry.canonical.field.map((r) => ({
        '@type': 'ListItem',
        position: r.place,
        name: r.model + ' (' + r.configuration + '): ' + r.pct.toFixed(1) + '% match points'
      }))
    }
  ]);
</script>

<Seo title={entry.title + ': AI bot leaderboard · BoardGameRSIBench'} {description} {jsonLd} />
<div class="wrap page">
  <div class="between links">
    <a class="crumb" href="/games"><ArrowLeft size={16} />All results</a>
    {#if practice}<a class="crumb" href={practice.href}>
        {practice.label}
        <ArrowRight size={16} />
      </a>{/if}
  </div>
  <div class="page-head">
    <div class="row">
      <GameMark id={entry.id} />
      <h1>{entry.title}</h1>
      {#if bgg}
        <a class="text-link" href={bgg} target="_blank" rel="noreferrer">
          BoardGameGeek<ExternalLink size={14} />
        </a>
      {/if}
    </div>
    {#if variant}
      <p class="hint">
        {variant.note}
        <a class="text-link" href={variant.url} target="_blank" rel="noreferrer">
          Variant of {variant.parent}<ExternalLink size={14} />
        </a>
      </p>
    {/if}
    {#if practice?.note}<p class="hint">{practice.note}</p>{/if}
  </div>
  {#each pending.filter((p) => p.id === entry.id) as p}
    <aside class="panel pending-note">
      <strong>{p.model} · {p.status}</strong>
      <RunLinks model={p.model} id={p.id} cohort={p.cohort} />
      <p>
        {p.builds} archived build{p.builds === 1 ? '' : 's'} excluded from rankings until peer matches
        are complete.
      </p>
    </aside>
  {/each}
  <section id="results">
    <div class="section-title">
      <h2>Results</h2>
      {#if filtered}
        <span class="hint">
          {cohortName(filtered.cohort)} ·
          <a class="text-link" href={'/games/' + entry.id}>All models</a>
        </span>
      {/if}
    </div>
    {#if current.cohort === 'helium_20261221'}
      <p class="note">
        Helium played every other build. Each opponent’s score covers only its matches against
        Helium.
      </p>
    {/if}
    {#if current.field.length}
      <ScoreTable scores={current} />
    {:else}
      <p class="hint">Standings will appear after the first peer comparison.</p>
    {/if}
  </section>
</div>

<style>
  .links,
  .section-title {
    flex-wrap: wrap;
    gap: 12px;
  }
  .page-head .row {
    gap: 12px;
    flex-wrap: wrap;
  }
  .pending-note {
    margin-bottom: 22px;
    padding: 16px;
  }
  .note {
    margin-bottom: 16px;
  }
  @media (max-width: 600px) {
    h1 {
      font-size: 26px;
    }
  }
</style>
