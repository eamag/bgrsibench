<script lang="ts">
  import RunLinks from '#lib/RunLinks.svelte';
  import {
    ArrowDown,
    ArrowUp,
    ArrowUpDown,
    ArrowRight,
    ArrowUpRight,
    ChevronRight,
    CircleHelp
  } from '@lucide/svelte';
  import { combined, effortLink, hasEffort, soleOpponent } from './scores.ts';
  import type { CombinedModel } from './combined.ts';
  import { models as directed, type DirectedModel } from './directions.ts';
  import { viewState } from './view.svelte.ts';
  import CostChart from './CostChart.svelte';
  import ModelMark from './ModelMark.svelte';
  import ScoreRange from './ScoreRange.svelte';

  const columns = ['name', 'score', 'games'] as const;
  type Key = (typeof columns)[number];
  const view = viewState();
  const by = $derived(columns.find((key) => key === view.params.get('sort')) ?? 'score');
  const ascending = $derived(view.params.get('order') === 'asc');
  const entries = combined.models;
  const pareto = $derived(view.params.get('view') === 'pareto');
  const title = 'Model leaderboard';

  function sortValue(m: CombinedModel) {
    if (by === 'name') return m.name + ' ' + m.configuration;
    if (by === 'games') return m.games.length;
    return m.score ?? -1;
  }
  const rows = $derived(
    [...entries].sort((a, b) => {
      if (by === 'score') {
        const group =
          Number(!a.place) - Number(!b.place) ||
          Number(a.score === null) - Number(b.score === null);
        if (group) return group;
      }
      const x = sortValue(a),
        y = sortValue(b);
      const diff = typeof x === 'string' ? x.localeCompare(String(y), 'en') : x - Number(y);
      return ascending ? diff : -diff;
    })
  );

  // Rows with directions have no rank, but they follow the current sort order.
  type Line = { model: CombinedModel } | { directed: DirectedModel };
  function comesBefore(d: DirectedModel, m: CombinedModel) {
    if (by === 'score' && !m.place) return true;
    const diff =
      by === 'name'
        ? d.name.localeCompare(String(sortValue(m)), 'en')
        : (by === 'games' ? d.results.length : d.score) - Number(sortValue(m));
    return ascending ? diff < 0 : diff > 0;
  }
  const lines = $derived.by(() => {
    const all: Line[] = rows.map((model) => ({ model }));
    for (const d of directed) {
      const at = all.findIndex((line) => 'model' in line && comesBefore(d, line.model));
      all.splice(at < 0 ? all.length : at, 0, { directed: d });
    }
    return all;
  });

  function sort(key: Key) {
    const asc = by === key ? !ascending : key === 'name';
    view.update({ sort: key === 'score' ? null : key, order: asc ? 'asc' : null }, 'leaderboard');
  }
  function direction(key: Key) {
    return by === key ? (ascending ? 'ascending' : 'descending') : undefined;
  }
</script>

{#snippet column(key: Key, label: string)}
  <button class:active={key === by} onclick={() => sort(key)}>
    {label}
    {#if key === by}
      {#if ascending}<ArrowUp size={15} />{:else}<ArrowDown size={15} />{/if}
    {:else}<span class="sort"><ArrowUpDown size={13} /></span>{/if}
  </button>
{/snippet}
{#snippet companion(d: DirectedModel)}
  <tr class="unranked companion">
    <td class="rank" aria-label="Not ranked, built with extra help">—</td>
    <td class="name">
      <div class="identity">
        <ModelMark name={d.model} size={24} />
        <div>
          <a class="model" href={d.href}>{d.name}</a>
          <small class="hint">What are directions?</small>
        </div>
      </div>
    </td>
    <td class="rating">
      <ScoreRange score={d.score} interval={null} fallback="One build per game" />
    </td>
    <td class="games">{d.results.length}</td>
    <td class="go"><ChevronRight size={17} /></td>
  </tr>
{/snippet}
<section aria-labelledby="ranking-title" id="leaderboard">
  <div class="section-title">
    <h2 id="ranking-title">{title}</h2>
    <div class="segmented" role="group" aria-label="View">
      <button
        aria-pressed={!pareto}
        onclick={() => view.update({ view: null, cost: null }, 'leaderboard')}
      >
        Table
      </button>
      <button
        aria-pressed={pareto}
        onclick={() => view.update({ view: 'pareto', sort: null, order: null }, 'leaderboard')}
      >
        Pareto
      </button>
    </div>
  </div>
  {#if pareto}<CostChart />{:else}
    <div class="panel overview">
      <table aria-label={title}>
        <thead>
          <tr>
            <th class="rank" scope="col">
              <span aria-hidden="true">#</span><span class="screen-reader">Rank</span>
            </th>
            <th class="name" aria-sort={direction('name')} scope="col">
              {@render column('name', 'Model')}
            </th>
            <th class="rating" aria-sort={direction('score')} scope="col">
              <div class="rating-title">
                <div class="row">
                  {@render column('score', 'Combined score')}
                  <a
                    href="/methodology#rating"
                    class="help"
                    aria-label="How the combined score is calculated"
                  >
                    <CircleHelp size={15} />
                  </a>
                </div>
                <a href="/methodology#uncertainty" title="95% confidence interval across games">
                  95% CI
                </a>
              </div>
            </th>
            <th class="games" aria-sort={direction('games')} scope="col">
              {@render column('games', 'Number of games')}
            </th>

            <th scope="col" class="go"><span class="screen-reader">Model details</span></th>
          </tr>
        </thead>
        <tbody>
          {#each lines as line ('model' in line ? line.model.slug : line.directed.id)}
            {#if 'directed' in line}{@render companion(line.directed)}{:else}
              {@const m = line.model}
              <tr class:unranked={m.place === null}>
                <td
                  class="rank"
                  aria-label={m.place
                    ? (m.tied ? 'Tied for ' : '') + 'Rank ' + m.place
                    : m.games.length
                      ? 'Unranked, one game'
                      : 'Unranked, no peer games'}
                >
                  {m.place ? (m.tied ? '=' : '') + m.place : '—'}
                </td>
                <td class="name">
                  <div class="identity">
                    <ModelMark name={m.name} size={24} />
                    <div>
                      <a class="model" href={'/models/' + m.slug}>
                        {m.name}
                      </a>
                      <RunLinks model={m.name} />
                      {#if soleOpponent(m)}<small class="hint">
                          vs {soleOpponent(m)} only
                        </small>{/if}
                      {#if hasEffort && m.name === 'Claude Sonnet 5.5'}
                        <a class="effort" href={effortLink}>
                          5 thinking levels <ArrowUpRight size={13} />
                        </a>
                      {/if}
                    </div>
                  </div>
                </td>
                <td class="rating">
                  {#if m.score !== null}
                    <ScoreRange score={m.score} interval={m.interval} />
                  {:else}
                    <span class="unscored">No peer games</span>
                  {/if}
                </td>
                <td class="games">
                  {#if m.games.length}
                    <a
                      href={'/models/' + m.slug + '#games'}
                      aria-label={m.games.length +
                        (m.games.length === 1 ? ' game' : ' games') +
                        ' for ' +
                        m.name +
                        (m.configuration ? ' ' + m.configuration : '')}
                    >
                      {m.games.length}
                    </a>
                  {:else}—{/if}
                </td>
                <td class="go"><ChevronRight size={17} /></td>
              </tr>
            {/if}
          {/each}
        </tbody>
      </table>
      <div class="explain between">
        <p>
          Each game counts equally. The 95% confidence interval reflects variation across games.
          Rankings require at least two games. Opponents and budgets vary. Historical variants stay
          labeled by cohort; open a model for its exact comparisons.
        </p>
        <a href="/methodology#uncertainty" class="text-link">
          How to read the intervals <ArrowRight size={14} />
        </a>
      </div>
    </div>
  {/if}
</section>

<style>
  .section-title {
    margin-bottom: 16px;
  }
  th,
  td {
    padding: 8px 15px;
  }
  th {
    height: 46px;
    white-space: nowrap;
  }
  td {
    height: 58px;
  }
  .name {
    width: 33%;
  }
  .rank {
    width: 6%;
    color: var(--subtle);
    text-align: center;
    font-weight: 550;
  }
  .rating {
    width: 42%;
  }
  .rating-title {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 6px;
  }
  .rating-title .row {
    gap: 5px;
  }
  .rating-title a:hover {
    color: var(--accent);
    text-decoration: underline;
    text-underline-offset: 3px;
  }
  .games {
    width: 15%;
    text-align: center;
  }
  .games button {
    white-space: normal;
    line-height: 1.2;
    text-align: center;
  }
  .games a,
  .effort {
    position: relative;
    z-index: 1;
    color: var(--accent);
    font-weight: 560;
  }
  .effort {
    display: flex;
    align-items: center;
    font-size: 12px;
    gap: 3px;
    width: fit-content;
    margin-top: 1px;
  }
  .games a:hover,
  .effort:hover {
    text-decoration: underline;
    text-underline-offset: 3px;
  }
  .unscored {
    color: var(--subtle);
    font-size: 13px;
  }
  .unranked td {
    background: light-dark(#fcfcfe, #1d1d28);
  }
  .unranked:hover td {
    background: light-dark(#f9f8ff, #252336);
  }
  .go {
    width: 4%;
    padding-right: 20px;
    color: light-dark(#9091a5, #7d8095);
  }
  th button {
    display: inline-flex;
    align-items: center;
    gap: 5px;
    min-height: 26px;
  }
  th button:hover,
  .active {
    color: var(--accent);
  }
  .sort {
    opacity: 0.7;
  }
  tbody tr {
    position: relative;
  }
  .identity {
    display: flex;
    align-items: center;
    gap: 12px;
  }
  .model {
    font-size: 15px;
    line-height: 1.35;
    font-weight: 600;
    letter-spacing: -0.017em;
    display: block;
  }
  .model::after {
    content: '';
    position: absolute;
    inset: 0;
  }
  tbody tr:has(.model:hover) .model,
  tbody tr:has(.model:hover) .go {
    color: var(--accent);
  }
  .explain {
    border-top: 1px solid var(--line);
    padding: 14px 20px;
    font-size: 13px;
  }
  .explain a {
    font-size: 13px;
  }
  @media (max-width: 1050px) {
    th,
    td {
      padding-inline: 10px;
    }
    .model {
      font-size: 14px;
    }
    .games {
      padding-left: 2%;
    }
  }
  @media (max-width: 940px) {
    .rating {
      width: 40%;
    }
    .explain {
      flex-wrap: wrap;
      gap: 8px;
    }
  }
  @media (max-width: 760px) {
    .go,
    .help,
    .games .sort {
      display: none;
    }
    .section-title h2 {
      font-size: 21px;
    }
    .rating {
      width: 29%;
    }
    .rating-title {
      display: block;
      font-size: 12px;
      line-height: 1.3;
    }
    .rating-title a {
      font-size: 11px;
    }
    .rating-title button {
      min-height: 0;
    }
    .games {
      width: 19%;
      text-align: center;
    }
    .name {
      width: 43%;
    }
    .rank {
      width: 8%;
    }
    th,
    td {
      padding: 9px 7px;
      font-size: 13px;
    }
    th {
      font-size: 12px;
    }
    th button {
      gap: 2px;
    }
    .identity {
      gap: 7px;
    }
    .model {
      font-size: 13px;
    }
    .identity :global(img) {
      width: 21px;
      height: 21px;
    }
    .effort {
      font-size: 11.5px;
    }
    .unscored {
      font-size: 12px;
    }
    .explain {
      padding: 12px 14px;
      font-size: 12px;
    }
  }
  @media (max-width: 520px) {
    .section-title h2 {
      font-size: 20px;
    }
    .rating-title button {
      white-space: normal;
      text-align: left;
      max-width: 7em;
    }
    .sort {
      display: none;
    }
    .identity {
      gap: 6px;
    }
    .rank {
      padding-inline: 4px;
    }
    .games {
      padding-inline: 4px 7px;
    }
    .name,
    .rating {
      padding-inline: 4px;
    }
    .name {
      white-space: normal;
    }
  }
  @media (max-width: 370px) {
    .identity :global(img),
    .identity > :global(span) {
      display: none;
    }
    .section-title h2 {
      font-size: 18px;
    }
    .games button {
      font-size: 11px;
    }
    .rating {
      width: 31%;
    }
  }
</style>
