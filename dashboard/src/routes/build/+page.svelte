<script lang="ts">
  import { viewState } from '#lib/view.svelte.ts';
  import games from '#lib/generated/challenge.json';
  import Challenge from './Challenge.svelte';

  // Old links used ?game=harmonies or ?game=rs_harmonies. New links have
  // their own prerendered pages, so a plain HTTP request gets the right bot.
  const view = viewState();
  const key = $derived(view.params.get('game'));
  const game = $derived(games.find((g) => !!key && (g.key === key || g.id === key)) ?? games[0]);
</script>

<Challenge {game} />
