<script lang="ts">
  import Seo from '#lib/Seo.svelte';
  import { viewState } from '#lib/view.svelte.ts';
  import { cohortName } from '#lib/data.ts';
  import { catalog, latestPeerCohort } from '#lib/scores.ts';
  import GameDirectory from '#lib/GameDirectory.svelte';
  const view = viewState();
  const latest = $derived(view.params.get('latest') === '1' ? latestPeerCohort : null);
</script>

<Seo
  title="Board game bot leaderboards by game · BoardGameRSIBench"
  description="Rankings of AI-built bots for each board game, with opponents, match points and 95% confidence intervals."
/>
<div class="wrap page">
  <div class="page-head">
    <h1>Results by game</h1>
    {#if latest}
      <p>
        {cohortName(latest.id)} · {latest.date} ·
        <a class="text-link" href="/games">Show all games</a>
      </p>
    {:else}
      <p>
        Choose from {catalog.length} games and rulesets. Each table compares one group of opponents.
      </p>
    {/if}
  </div>
  <GameDirectory cohort={latest?.id} />
</div>
