<script module lang="ts">
  type Run = {
    id: string;
    game: string;
    model: string;
    setup: string;
    attempt: string;
    url: string;
    trace: boolean;
    refs: [string, string][];
  };

  let index: Promise<Run[]> | undefined;
</script>

<script lang="ts">
  import { onMount } from 'svelte';
  import { ArrowUpRight, X } from '@lucide/svelte';

  let {
    model,
    id,
    setup,
    cohort
  }: { model: string; id?: string; setup?: string; cohort?: string } = $props();
  let dialog = $state<HTMLDialogElement>();
  let runs = $state.raw<Run[]>([]);

  const load = (url: string): Promise<Run[]> =>
    fetch(url)
      .then((response) => (response.ok ? response.json() : []))
      .catch(() => []);

  onMount(() => {
    // An operator's own run index wins in dev; everyone else gets the public dataset.
    index ??= import.meta.env.DEV
      ? load('/_local/runs').then((rows) => (rows.length ? rows : load('/data/runs.json')))
      : load('/data/runs.json');
    index.then((rows) => (runs = rows));
  });

  const related = $derived(runs.filter((r) => r.model === model && (!id || r.id === id)));
  const matches = $derived(
    related.filter((r) =>
      r.refs.some(([config, group]) => (!setup || config === setup) && group === cohort)
    )
  );
  const exact = $derived(Boolean(cohort && matches.length));
  const links = $derived(exact ? matches : related.filter((r) => !setup || r.setup === setup));
  const title = $derived(cohort && !exact ? 'Related runs' : 'Runs');
</script>

{#snippet files(run: Run)}
  <a href={run.url} target="_blank" rel="noreferrer">
    Code <ArrowUpRight size={12} />
  </a>
  {#if run.trace}
    <a href={run.url.replace('/tree/', '/blob/') + '/trace.md'} target="_blank" rel="noreferrer">
      Trace
    </a>
  {/if}
{/snippet}

{#if links.length}
  <div class="runs">
    {#if links.length === 1 && exact}
      {@render files(links[0])}
    {:else}
      <button type="button" aria-haspopup="dialog" onclick={() => dialog?.showModal()}>
        {title} ({links.length})
      </button>
      <dialog bind:this={dialog} aria-label={model + ' · ' + title}>
        <header>
          <strong>{model} · {title}</strong>
          <button type="button" aria-label="Close" onclick={() => dialog?.close()}>
            <X size={18} />
          </button>
        </header>
        {#if cohort && !exact}
          <p>
            These builds share the same model and game. The score record does not identify a
            specific run.
          </p>
        {/if}
        {#each links as run, i}
          <section>
            <b>{i + 1}. {run.game}</b>
            <small>{run.setup} · {run.attempt}</small>
            <div class="runs">{@render files(run)}</div>
          </section>
        {/each}
      </dialog>
    {/if}
  </div>
{/if}

<style>
  .runs,
  header {
    display: flex;
    align-items: center;
    gap: 10px;
    flex-wrap: wrap;
  }
  .runs {
    position: relative;
    z-index: 1;
    width: fit-content;
    margin-top: 4px;
    font-size: 12px;
    line-height: 1.55;
    text-align: left;
  }
  button,
  a {
    display: inline-flex;
    align-items: center;
    color: var(--accent);
    background: transparent;
    border: 0;
    font: inherit;
    font-weight: 600;
    padding: 0;
    cursor: pointer;
  }
  button:hover,
  a:hover {
    text-decoration: underline;
  }
  dialog {
    width: min(440px, 92vw);
    max-height: 72vh;
    margin: auto;
    padding: 0 20px;
    border: 1px solid var(--line);
    border-radius: 14px;
    color: inherit;
    font-size: 14px;
    white-space: normal;
  }
  dialog::backdrop {
    background: light-dark(rgb(20 18 42 / 35%), rgb(0 0 0 / 60%));
  }
  header {
    justify-content: space-between;
    position: sticky;
    top: 0;
    background: var(--surface);
    padding: 16px 0;
    z-index: 2;
  }
  section {
    padding: 12px 0;
    border-top: 1px solid var(--line);
  }
  small,
  p {
    display: block;
    color: var(--subtle);
    font-weight: 400;
  }
  p {
    margin: 0 0 12px;
  }
</style>
