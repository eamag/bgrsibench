<script lang="ts">
  import RunLinks from '#lib/RunLinks.svelte';
  import { ArrowLeft, ArrowRight, ArrowUpRight } from '@lucide/svelte';
  import type { CombinedModel } from './combined.ts';
  import { hasHarmoniesPort } from './localPractice.ts';
  import { number, ports } from './data.ts';
  import { combined, currentGames, pending, soleOpponent } from './scores.ts';
  import GameMark from './GameMark.svelte';
  import ModelMark from './ModelMark.svelte';
  import ScoreRange from './ScoreRange.svelte';
  import Seo from './Seo.svelte';

  let { entry, setup = false }: { entry: CombinedModel; setup?: boolean } = $props();
  const m = $derived(entry);
  // A local port can exist even for a build without a published game score.
  let port = $state('');
  $effect(() => {
    const candidate = ports.find((p) => p.name === m.name);
    port = '';
    if (!candidate) return;
    let active = true;
    hasHarmoniesPort(candidate.id).then((found) => {
      if (active && found) port = candidate.slug;
    });
    return () => {
      active = false;
    };
  });
  // Same names as the games page. Retired rulesets keep their own.
  const titles = new Map(currentGames.map((g) => [g.id, g.title]));
  const pendingGames = $derived(pending.filter((p) => p.model === m.name));
</script>

<Seo
  title={m.name + (m.configuration ? ' · ' + m.configuration : '') + ' · BoardGameRSIBench'}
  description={(setup ? m.name + ' (' + m.configuration + ')' : m.name) +
    ' board game bot results' +
    (m.score === null
      ? ''
      : ': combined score ' + m.score.toFixed(1) + ' of 100 over ' + m.games.length + ' games') +
    ', with opponents and 95% confidence intervals.'}
/>

<div class="wrap page">
  <div class="between">
    <a class="crumb" href="/#leaderboard"><ArrowLeft size={16} />Model leaderboard</a>
    {#if port}
      <a class="text-link" href={'/play?model=' + port}>Harmonies practice port</a>
    {/if}
  </div>
  <div class="page-head">
    <div class="row">
      <ModelMark name={m.name} size={42} />
      <h1>{m.name}</h1>
      {#if m.configuration}<span class="badge">{m.configuration}</span>{/if}
    </div>
    <p>
      {#if m.score !== null}
        {#if m.place}
          {m.tied ? 'Tied for place' : 'Ranked'}
          {m.place}{setup ? '.' : ` of ${combined.models.filter((x) => x.place).length} models.`}
        {:else}
          Unranked: one peer game{setup ? '' : ' for this setup'}.
        {/if}
        The combined score averages peer points across {m.games.length}
        game{m.games.length === 1 ? '' : 's'} with equal weight.
        {#if soleOpponent(m)}Every match was against {soleOpponent(m)}.{/if}
      {:else}
        No peer games yet. This {setup ? 'setup' : 'model'} appears in the archive through reference tests,
        build attempts or other records.
      {/if}
    </p>
  </div>
  <dl class="stats panel">
    <div>
      <dt>{setup ? 'Setup' : 'Model'} score</dt>
      <dd>
        {#if m.score !== null}
          {m.score.toFixed(1)}<span>&nbsp;/ 100</span>
        {:else}
          —
        {/if}
      </dd>
      {#if m.score !== null}
        <dd class="bounds">
          {#if m.interval}95% interval {m.interval[0].toFixed(1)}–{m.interval[1].toFixed(
              1
            )}{:else}Single game{/if}
        </dd>
      {/if}
    </div>
    <div>
      <dt>Rank</dt>
      <dd>{m.place ? (m.tied ? '=' : '') + m.place : '—'}</dd>
    </div>
    <div>
      <dt>Peer games</dt>
      <dd>{m.games.length}</dd>
    </div>
  </dl>
  {#if !setup && pendingGames.length}
    <section class="section" aria-labelledby="pending-title">
      <div class="section-title">
        <div>
          <h2 id="pending-title">Archived, awaiting evaluation</h2>
          <p>
            These builds are not included in the combined score or rank. Practice games do not
            change that.
          </p>
        </div>
      </div>
      <div class="panel pending-list">
        {#each pendingGames as p}
          <div class="pending-row">
            <div>
              <a href={'/games/' + p.id}>{p.game}</a>
              <RunLinks model={m.name} id={p.id} cohort={p.cohort} />
              <small>{p.cohort} · {p.builds} archived build{p.builds === 1 ? '' : 's'}</small>
            </div>
            <span class="badge pending">{p.status}</span>
          </div>
        {/each}
      </div>
    </section>
  {/if}
  {#if m.games.length}
    <section class="section" id="games">
      <div class="section-title">
        <div>
          <h2>Games behind this score</h2>
          <p>One result per game. Open a game to see every opponent and the 95% intervals.</p>
        </div>
      </div>
      <div class="panel">
        <table aria-label={m.name + ' results by game'}>
          <thead>
            <tr>
              <th scope="col">Game</th>
              <th scope="col">Built with</th>
              <th scope="col">Peer points</th>
              <th scope="col" class="right">Matches</th>
              <th scope="col" class="right">Points</th>
            </tr>
          </thead>
          <tbody>
            {#each m.games as game (game.game)}
              {@const link = '/games/' + game.game}
              <tr>
                <td>
                  <a class="game-link row" href={link}>
                    <GameMark id={game.game} />
                    <b>{titles.get(game.game) ?? game.name}</b>
                    <ArrowUpRight size={15} />
                  </a>
                </td>
                <td>
                  {#if game.setups.length}
                    <small>{game.setups.join(', ')}</small>
                  {/if}
                  <RunLinks
                    model={m.name}
                    id={game.game}
                    cohort={game.cohort}
                    setup={m.configuration}
                  />
                </td>
                <td class="score">
                  <ScoreRange score={game.pct} interval={null} fallback="" percent />
                </td>
                <td class="right">{number(game.matches)}</td>
                <td class="right">{number(game.points)}</td>
              </tr>
            {/each}
          </tbody>
        </table>
      </div>
    </section>
  {/if}
  <div class="bottom between">
    <a href="/games" class="text-link">Browse all game results<ArrowRight size={16} /></a>
  </div>
</div>

<style>
  .page > .between:first-child {
    margin-bottom: 27px;
  }
  .crumb {
    margin: 0;
  }
  .page-head .row {
    gap: 14px;
    flex-wrap: wrap;
  }
  .page-head .badge {
    font-size: 14px;
  }
  .between {
    flex-wrap: wrap;
    row-gap: 6px;
  }
  .panel {
    overflow-x: auto;
  }
  .stats {
    display: grid;
    grid-template-columns: repeat(3, 1fr);
    padding-block: 20px;
  }
  .stats div {
    padding-inline: 24px;
  }
  .stats div + div {
    border-left: 1px solid var(--line);
  }
  dt,
  small {
    font-size: 13px;
    font-weight: 470;
    color: var(--subtle);
  }
  dd {
    font-size: 26px;
    letter-spacing: -0.036em;
    font-weight: 650;
    margin-top: 3px;
  }
  .stats div:first-child dd {
    color: var(--accent);
  }
  .stats .bounds {
    color: var(--subtle);
    font-size: 12px;
    letter-spacing: 0;
    font-weight: 480;
  }
  dd span {
    font-size: 14px;
    color: var(--subtle);
    letter-spacing: normal;
    font-weight: 470;
  }
  th,
  td {
    text-align: left;
    padding: 12px 18px;
  }
  th {
    font-size: 12px;
    color: var(--subtle);
    font-weight: 560;
  }
  .right {
    text-align: right;
  }
  tbody tr + tr {
    border-top: 1px solid var(--row);
  }
  .game-link {
    gap: 9px;
    width: fit-content;
  }
  .game-link:hover,
  .text-link:hover {
    color: var(--accent);
  }
  .game-link :global(img) {
    width: 22px;
    height: 22px;
  }
  small {
    display: block;
    margin-top: 2px;
  }
  .score {
    width: 34%;
  }
  .bottom {
    flex-wrap: wrap;
    margin-top: 26px;
  }
  .pending-list {
    padding: 8px 18px;
  }
  .pending-row {
    display: flex;
    align-items: center;
    justify-content: space-between;
    flex-wrap: wrap;
    gap: 12px;
    padding-block: 12px;
  }
  .pending-row + .pending-row {
    border-top: 1px solid var(--row);
  }
  .pending-row a {
    color: var(--accent);
    font-weight: 600;
  }
  @media (max-width: 900px) {
    .stats div {
      padding-inline: 14px;
    }
    dd {
      font-size: 22px;
    }
    th,
    td {
      padding: 10px 11px;
    }
    .score {
      width: auto;
    }
  }
  @media (max-width: 700px) {
    .stats {
      grid-template-columns: repeat(2, 1fr);
      padding: 16px;
      gap: 12px;
    }
    .stats div {
      padding: 0;
    }
    .stats div + div {
      border: 0;
    }
    h1 {
      font-size: clamp(22px, 5.4vw, 29px);
    }
    table {
      min-width: 580px;
    }
  }
</style>
