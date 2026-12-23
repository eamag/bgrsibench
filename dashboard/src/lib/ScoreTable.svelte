<script lang="ts">
  import RunLinks from '#lib/RunLinks.svelte';
  import { number } from './data.ts';
  import type { ScoreSet } from './scores.ts';
  import ModelMark from './ModelMark.svelte';
  import ScoreRange from './ScoreRange.svelte';
  let { scores }: { scores: ScoreSet } = $props();
</script>

<div class="panel">
  <table aria-label={scores.field[0].game + ' results'}>
    <thead>
      <tr>
        <th scope="col" class="rank">
          <span class="screen-reader">Rank</span><span aria-hidden="true">#</span>
        </th>
        <th scope="col">Model and setup</th>
        <th scope="col" class="metric">
          <div>{scores.metric} <a href="/methodology#uncertainty">95% CI</a></div>
        </th>
        <th class="builds" scope="col">Builds</th>
        <th class="matches" scope="col">Matches</th>
        <th class="forfeits" scope="col">Forfeits</th>
      </tr>
    </thead>
    <tbody>
      {#each scores.field as r (r.slug)}
        <tr class="datum">
          <td class="rank">{r.tied ? '=' : ''}{r.place}</td>
          <td>
            <a class="row setup" href={'/models/' + r.slug}>
              <ModelMark name={r.model} size={22} />
              <div>
                <b>{r.model}</b>
                <small>{r.configuration}</small>
                <small class="mobile">
                  {r.builds} build{r.builds === '1' ? '' : 's'} · {number(+r.games)} matches
                </small>
                <small class="mobile forfeited">
                  Forfeits {r.forfeits === '' ? 'unrecorded' : number(+r.forfeits)}
                </small>
              </div>
            </a>
            <RunLinks model={r.model} id={r.game_id} setup={r.configuration} cohort={r.cohort} />
          </td>
          <td class="metric">
            <ScoreRange score={r.pct} interval={r.interval} percent />
            {#if r.interval_method === 'Wilson'}<small class="method">Wilson interval</small>{/if}
          </td>
          <td class="builds">{r.builds}</td>
          <td class="matches">{number(+r.games)}</td>
          <td class="forfeits">{r.forfeits === '' ? '—' : number(+r.forfeits)}</td>
        </tr>
      {/each}
    </tbody>
  </table>
  <div class="foot between">
    <p class="hint">
      {#if scores.combined}
        Opponents and budgets vary across runs.
      {:else}
        {number(scores.matches)} peer matches.
      {/if}
      {#if scores.metric === 'Submitted-seat VP points'}
        The two submitted players compare victory points. A built-in player can still win the table.
      {:else}
        Wins earn one point and draws earn half. Matches within a setup are excluded.
      {/if}
      {#if scores.field.some((r) => r.builds === '1')}With one build, its own build variation is
        unknown.{/if}
      {#if scores.field.some((r) => r.forfeits === '')}A dash means forfeits were unrecorded.{/if}
    </p>
  </div>
</div>

<style>
  .rank {
    width: 6%;
    text-align: center;
    color: var(--subtle);
  }
  .metric {
    width: 37%;
  }
  .metric div {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 5px;
  }
  .metric a {
    white-space: nowrap;
  }
  .metric a:hover,
  .setup:hover {
    color: var(--accent);
  }
  .builds,
  .matches,
  .forfeits {
    width: 9%;
    text-align: right;
  }
  .forfeits {
    padding-right: 22px;
  }
  .setup {
    width: fit-content;
    line-height: 1.4;
  }
  small {
    display: block;
    font-size: 12px;
    color: var(--subtle);
    margin-top: 2px;
  }
  .method {
    text-align: right;
    font-size: 11px;
  }
  .mobile {
    display: none;
  }
  .foot {
    padding: 14px 20px;
    border-top: 1px solid var(--line);
  }
  @media (max-width: 1020px) {
    th,
    td {
      padding-inline: 9px;
    }
    .metric {
      width: 39%;
    }
  }
  @media (max-width: 900px) {
    .builds,
    .matches,
    .forfeits {
      display: none;
    }
    .mobile {
      display: block;
    }

    .metric {
      width: 50%;
    }
  }
  @media (max-width: 760px) {
    .foot {
      padding: 12px 15px;
      flex-direction: column;
      align-items: flex-start;
      gap: 10px;
    }
    .rank {
      padding-inline: 6px;
    }
    .metric {
      width: 32%;
    }
    .metric div {
      display: block;
    }
    .metric a {
      display: block;
      margin-top: 2px;
    }
    th {
      font-size: 12px;
    }
    td {
      font-size: 13px;
    }
    .setup {
      gap: 7px;
    }
    small {
      font-size: 11.5px;
    }
    .method {
      text-align: left;
      font-size: 10.5px;
    }
    .forfeited {
      display: block;
    }
  }
  @media (max-width: 430px) {
    .setup :global(img) {
      display: none;
    }
    td,
    th {
      padding-inline: 5px;
    }
    .metric {
      width: 35%;
    }
  }
</style>
