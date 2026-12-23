<script lang="ts">
  import '#lib/games/harmonies/harmonies.css';
  import { onMount } from 'svelte';
  import { page } from '$app/state';
  import Seo from '#lib/Seo.svelte';
  let { children } = $props();
  let mounted = $state(false);
  onMount(() => (mounted = true));
  // The game needs the browser; the guide is plain text, so crawlers get it too.
  const guide = $derived(page.url.pathname.replace(/\/$/, '').endsWith('/strategy'));
</script>

<!-- Outside the guard below, so the tags are in the prerendered page. -->
<Seo
  title={guide
    ? 'Harmonies strategy guide · BoardGameRSIBench'
    : 'Play Harmonies against a bot · BoardGameRSIBench'}
  description={guide
    ? 'Plan your terrain, choose animal cards and time your final turn in Harmonies.'
    : 'Play Harmonies in your browser against bots built by AI coding agents.'}
/>

{#if mounted || guide}
  <div class="harmonies-stage">
    {@render children()}
  </div>
{/if}
