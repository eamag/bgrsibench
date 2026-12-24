<script lang="ts">
  import { ChevronRight } from '@lucide/svelte';
  import { catalog } from './scores.ts';
  import { number } from './data.ts';
  import GameMark from './GameMark.svelte';
  let { cohort }: { cohort?: string } = $props();
</script>

<nav class="directory" aria-label="Game results">
  {#each catalog as game}
    {@const scores = cohort ? game.scoreSets.find((s) => s.cohort === cohort) : game.scoreSets[0]}
    {#if scores || !cohort}
      <a href={'/games/' + game.id}>
        <GameMark id={game.id} />
        <div>
          <b>{game.title}</b>
          <small>
            {#if !scores}
              Awaiting peer evaluation
            {:else if cohort}
              {scores.field.length} setups · {number(scores.matches)} matches
            {:else}
              {game.canonical.field.length} setups
            {/if}
          </small>
        </div>
        <ChevronRight size={16} />
      </a>
    {/if}
  {/each}
</nav>

<style>
  .directory {
    display: grid;
    grid-template-columns: repeat(4, minmax(0, 1fr));
    gap: 10px 12px;
  }
  a {
    display: flex;
    align-items: center;
    gap: 12px;
    border: 1px solid var(--line);
    border-radius: 12px;
    padding: 14px;
    line-height: 1.35;
    transition:
      background 0.15s,
      border-color 0.15s;
  }
  a:hover {
    background: var(--hover);
    border-color: var(--accent-edge);
    color: var(--accent);
  }
  a :global(.lucide-chevron-right) {
    margin-left: auto;
    color: var(--subtle);
  }
  b {
    font-size: 14px;
    letter-spacing: -0.012em;
  }
  small {
    font-size: 12px;
    color: var(--subtle);
    display: block;
    margin-top: 3px;
  }
  @media (max-width: 1160px) {
    .directory {
      grid-template-columns: repeat(3, minmax(0, 1fr));
    }
  }
  @media (max-width: 880px) {
    .directory {
      grid-template-columns: repeat(2, minmax(0, 1fr));
    }
  }
  @media (max-width: 570px) {
    .directory {
      gap: 8px;
    }
    a {
      flex-wrap: wrap;
      align-content: start;
      padding: 12px;
      gap: 8px;
    }
    a div {
      width: 100%;
      order: 3;
    }
    b {
      font-size: 13px;
    }
    small {
      font-size: 11.5px;
    }
  }
</style>
