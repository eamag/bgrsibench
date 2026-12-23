<script lang="ts">
  import { page } from '$app/state';
  import { ArrowLeft } from '@lucide/svelte';
</script>

<svelte:head>
  <title>{page.status} · BoardGameRSIBench</title>
  <meta name="robots" content="noindex" />
</svelte:head>
<div class="wrap page">
  <div class="page-head">
    <span class="badge">{page.status}</span>
    <h1>{page.status === 404 ? 'Page not found' : 'Couldn’t load this page'}</h1>
    <p>Return to the model leaderboard to explore the available games and results.</p>
  </div>
  <a class="button primary" href="/"><ArrowLeft size={16} />Leaderboard</a>
</div>

<style>
  h1 {
    margin-top: 12px;
  }
</style>
