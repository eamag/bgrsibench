<script lang="ts">
  import Seo from '#lib/Seo.svelte';
  import { SITE } from '#lib/site.ts';
  import { viewState } from '#lib/view.svelte.ts';
  import { cohortName } from '#lib/data.ts';
  import { currentGames, latestPeerCohort } from '#lib/scores.ts';
  import GameDirectory from '#lib/GameDirectory.svelte';
  const view = viewState();
  const latest = $derived(view.params.get('latest') === '1' ? latestPeerCohort : null);
</script>

<Seo
  title="Board game AI bots: leaderboards and speedruns by game · BoardGameRSIBench"
  description={`AI bot leaderboards for ${currentGames.length} board games, including poker, backgammon, chess and Harmonies. See the best bot for each, or enter your own.`}
  jsonLd={[
    {
      '@type': 'ItemList',
      name: 'Board game AI bot leaderboards',
      itemListElement: currentGames.map((g, i) => ({
        '@type': 'ListItem',
        position: i + 1,
        name: g.title,
        url: SITE + '/games/' + g.id
      }))
    }
  ]}
/>
<div class="wrap page">
  <div class="page-head">
    <h1>Games</h1>
    {#if latest}
      <p>
        {cohortName(latest.id)} · {latest.date} ·
        <a class="text-link" href="/games">Show all games</a>
      </p>
    {:else}
      <p>
        {currentGames.length} games, each with its leading bot. <b>Speedrun</b> marks the ones open to
        your bot.
      </p>
    {/if}
  </div>
  <GameDirectory cohort={latest?.id} />
</div>
