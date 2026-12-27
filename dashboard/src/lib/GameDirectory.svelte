<script lang="ts">
  import { ChevronRight } from '@lucide/svelte';
  import { catalog, currentGames, practiceFor } from './scores.ts';
  import { number } from './data.ts';
  import GameMark from './GameMark.svelte';
  let { cohort }: { cohort?: string } = $props();
  // Display order. Unlisted games follow alphabetically, games without results come last.
  const order = [
    'chess',
    'poker',
    'backgammon',
    'rs_dune_native',
    'rs_harmonies',
    'rs_lotr_duel',
    'tag_monopolydeal',
    'os_cantstop',
    'tag_cantstop',
    'amazons8',
    'havannah6',
    'clobber88',
    'ewn',
    'gin_rummy',
    'tag_dominion',
    'tag_sushigo',
    'tag_seasaltpaper',
    'tag_loveletter',
    'tag_coltexpress',
    'tag_pentegrammai',
    'tag_virus',
    'tag_diamant',
    'breakthrough',
    'pentago',
    'oware',
    'explodingkittens',
    'pig'
  ];
  const place = (id: string) => (order.includes(id) ? order.indexOf(id) : order.length);
  const info = new Map(currentGames.map((g) => [g.id, g]));
  const rows = $derived(
    [...catalog]
      .sort(
        (a, b) =>
          Number(!a.canonical.field.length) - Number(!b.canonical.field.length) ||
          place(a.id) - place(b.id)
      )
      .flatMap((game) => {
        const scores = cohort ? game.scoreSets.find((s) => s.cohort === cohort) : game.canonical;
        return scores ? [{ ...game, scores, leader: scores.field[0] }] : [];
      })
  );
  // Rulesets that are no longer played stay reachable, folded away below the list.
  const current = $derived(rows.filter((g) => info.has(g.id)));
  const retired = $derived(rows.filter((g) => !info.has(g.id)));
</script>

{#snippet list(games: typeof rows, label: string)}
  <ol class="panel" aria-label={label}>
    {#each games as game (game.id)}
      <li>
        <a href={'/games/' + game.id}>
          <GameMark id={game.id} />
          <div class="name">
            <b>{info.get(game.id)?.title ?? game.title}</b>
          </div>
          <div class="best">
            {#if game.leader}
              <span><strong>{game.leader.pct.toFixed(1)}%</strong> {game.leader.model}</span>
              <small>
                {game.scores.field.length} setups{cohort
                  ? ' · ' + number(game.scores.matches) + ' matches'
                  : ''}
              </small>
            {:else}
              <small>No results yet</small>
            {/if}
          </div>
          <div class="tags">
            {#if practiceFor(game.id)}<span class="badge">Play</span>{/if}
            {#if info.get(game.id)?.open}<span class="badge">Speedrun</span>{/if}
          </div>
          <ChevronRight size={16} />
        </a>
      </li>
    {/each}
  </ol>
{/snippet}

<div class="directory">
  {@render list(current, 'Games')}
  {#if retired.length}
    <details>
      <summary>Retired and experimental rulesets ({retired.length})</summary>
      {@render list(retired, 'Retired rulesets')}
    </details>
  {/if}
</div>

<style>
  ol {
    list-style: none;
    margin: 0;
    padding: 0;
    overflow: hidden;
  }
  li + li {
    border-top: 1px solid var(--row);
  }
  a {
    display: grid;
    grid-template-columns: auto minmax(0, 1fr) 260px 150px auto;
    align-items: center;
    gap: 18px;
    padding: 16px 20px;
    line-height: 1.4;
  }
  a:hover {
    background: var(--hover);
  }
  a:hover b {
    color: var(--accent);
  }
  a :global(.lucide-chevron-right) {
    color: var(--subtle);
  }
  b {
    font-size: 16px;
    letter-spacing: -0.015em;
  }
  small {
    display: block;
    margin-top: 2px;
    font-size: 13px;
    color: var(--subtle);
  }
  .best {
    font-size: 14px;
  }
  .best strong {
    display: inline-block;
    min-width: 52px;
  }
  .tags {
    display: flex;
    justify-content: flex-end;
    gap: 6px;
  }
  details {
    margin-top: 22px;
  }
  summary {
    cursor: pointer;
    font-size: 14px;
    color: var(--subtle);
    margin-bottom: 12px;
  }
  @media (max-width: 880px) {
    a {
      grid-template-columns: auto minmax(0, 1fr) auto;
      gap: 4px 14px;
      padding: 14px;
    }
    a > :global(:first-child) {
      grid-row: span 3;
      align-self: start;
    }
    .name,
    .best,
    .tags {
      grid-column: 2;
    }
    .tags {
      justify-content: flex-start;
    }
    a :global(.lucide-chevron-right) {
      grid-column: 3;
      grid-row: 1;
    }
  }
</style>
