<script lang="ts">
  import Seo from '#lib/Seo.svelte';
  import { onMount } from 'svelte';
  import { ArrowLeft, ArrowRight } from '@lucide/svelte';
  import GameMark from '#lib/GameMark.svelte';
  import DuneGame from '#lib/games/dune/DuneGame.svelte';
  import Practice from '#lib/games/dune/Practice.svelte';

  let tab = $state<'bot' | 'practice'>('bot');
  let practiceOpened = $state(false);

  function open(next: 'bot' | 'practice') {
    tab = next;
    if (next === 'practice') practiceOpened = true;
  }

  onMount(() => {
    const query = new URLSearchParams(window.location.search);
    if (query.get('view') === 'practice' || query.get('mode') === 'tutorial') open('practice');
  });
</script>

<Seo
  title="Dune: Imperium (Ashen Concord) · Play · BoardGameRSIBench"
  description="Play against the Mistral 5 Flash bot in your browser, on the benchmark's Dune: Imperium engine with original Ashen Concord names."
/>
<div class="wrap page">
  <div class="topbar between">
    <a class="crumb back" href="/play">
      <ArrowLeft size={16} />All playable games
    </a>
    <a class="text-link standings" href="/games/rs_dune_imperium">
      Historical WASM standings <ArrowRight size={15} />
    </a>
    <a class="text-link standings" href="/games/rs_dune_native">
      Current Rust standings <ArrowRight size={15} />
    </a>
  </div>
  <div class="page-head">
    <div class="row title-row">
      <GameMark id="dune" />
      <div class="title-text">
        <h1>Dune: Imperium (Ashen Concord)</h1>
        <p>
          You and the Mistral 5 Flash bot, with two built-in engine players, on the benchmark's own
          Rust engine.
        </p>
      </div>
    </div>
  </div>
  <div class="segmented tabs" role="group" aria-label="Opponent">
    <button type="button" aria-pressed={tab === 'bot'} onclick={() => open('bot')}>
      Play Mistral 5 Flash
    </button>
    <button type="button" aria-pressed={tab === 'practice'} onclick={() => open('practice')}>
      Practice app
    </button>
  </div>
  <div hidden={tab !== 'bot'}><DuneGame /></div>
  {#if practiceOpened}
    <div hidden={tab !== 'practice'}><Practice /></div>
  {/if}
</div>

<style>
  .topbar {
    flex-wrap: wrap;
    margin-bottom: 18px;
  }
  .back {
    margin-bottom: 0;
  }
  .title-row {
    gap: 14px;
    align-items: center;
    min-width: 0;
  }
  .title-text {
    min-width: 0;
  }
  .title-text h1 {
    font-size: clamp(24px, 3vw, 34px);
  }
  .title-text p {
    margin-top: 4px;
    font-size: 15px;
  }
  .tabs {
    margin-bottom: 16px;
    flex-wrap: wrap;
    width: fit-content;
    max-width: 100%;
  }
</style>
