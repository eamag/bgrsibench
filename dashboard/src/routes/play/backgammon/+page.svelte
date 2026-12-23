<script lang="ts">
  import Seo from '#lib/Seo.svelte';
  import { onMount } from 'svelte';
  import { viewState } from '#lib/view.svelte.ts';
  const view = viewState();
  import Nard from '#lib/games/backgammon/components/Nard.svelte';
  import { builtins, localOpponents, type Opponent } from '#lib/games/backgammon/lib/opponents.ts';

  let opponents = $state<Opponent[]>();
  const requested = $derived(view.params.get('bot') || 'wildbg');
  const opponent = $derived(opponents?.find((o) => o.id === requested));

  onMount(async () => {
    opponents = [...builtins, ...(await localOpponents())];
  });

  function selectBot(id: string) {
    void view.update({ bot: id });
  }
</script>

<Seo
  title="Play Backgammon · Nard · BoardGameRSIBench"
  description="Play Backgammon against a bot or a friend. Review your moves with WildBG in Nard."
/>

{#if opponents && opponent}
  {#key opponent.id}
    <Nard {opponents} {opponent} onSelectOpponent={selectBot} />
  {/key}
{:else}
  <div class="wrap page">
    <h1>Backgammon</h1>
    {#if opponents}
      <p>This opponent is unavailable on this device. Choose another opponent to play.</p>
      <a class="button primary" href="/play/backgammon">Play against WildBG</a>
      <a class="button" href="/play">All playable games</a>
    {:else}
      <p role="status">Loading Nard…</p>
    {/if}
  </div>
{/if}
