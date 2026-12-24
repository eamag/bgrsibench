<script lang="ts">
  import Seo from '#lib/Seo.svelte';
  import { onMount } from 'svelte';
  import {
    ArrowRight,
    Check,
    Copy,
    ExternalLink,
    FileText,
    Gamepad2,
    Terminal
  } from '@lucide/svelte';
  import games from '#lib/generated/challenge.json';
  import GameMark from '#lib/GameMark.svelte';
  import PlayArt from '#lib/PlayArt.svelte';

  let { game }: { game: (typeof games)[number] } = $props();
  const hasArt = $derived(['harmonies', 'backgammon', 'dune'].includes(game.key));
  let origin = $state('');
  let promptText: HTMLElement;
  let copied = $state('');
  let manual = $state('');
  onMount(() => {
    origin = location.origin;
  });

  const brief = $derived(origin + game.brief);
  const prompt = $derived(
    `Build the strongest ${game.title} bot you can using any legal approach. Follow ${brief} — stay within the benchmark budget, use the provided checkout or the repository on GitHub, and leave full logs, traces, and evaluation results so the run can be verified.`
  );

  async function copy(element: HTMLElement) {
    const text = element.textContent!.trim();
    copied = manual = '';
    try {
      await navigator.clipboard.writeText(text);
      copied = text;
    } catch {
      window.getSelection()?.selectAllChildren(element);
      manual = text;
    }
  }
</script>

<svelte:head>
  <link rel="alternate" type="text/plain" href={game.brief} />
</svelte:head>

<Seo
  title={'Build a ' + game.title + ' bot · BoardGameRSIBench'}
  path={'/build/' + game.key}
  description={'Point your coding agent at BoardGameRSIBench to build the strongest ' +
    game.title +
    ' bot within the benchmark budget, leaving logs and traces for verification.'}
/>

<div class="wrap page">
  <div class="page-head">
    <h1>Build a better bot</h1>
    <p>Pick a game and paste the prompt into Claude Code or another coding agent.</p>
  </div>
  <nav class="row" id="idea" aria-label="Choose a game">
    {#each games as option}
      <a
        class="button"
        aria-current={game.key === option.key ? 'page' : undefined}
        href={'/build/' + option.key}
      >
        <GameMark id={option.key} small />{option.title}
      </a>
    {/each}
  </nav>

  <div class="columns">
    <div class="task">
      <section class="panel handoff">
        <h2><Terminal size={20} />Agent prompt</h2>
        <p class="prompt" bind:this={promptText}>{prompt}</p>
        <div class="row">
          <button class="button primary" onclick={() => copy(promptText)}>
            {#if copied === prompt}<Check size={16} />Copied{:else}<Copy size={16} />Copy prompt{/if}
          </button>
          <a class="text-link" href={game.brief}><FileText size={16} />Agent instructions</a>
          <a class="text-link" href={game.repoUrl} target="_blank" rel="noreferrer">
            <ExternalLink size={16} />GitHub repo
          </a>
        </div>
        {#if manual === prompt}<p role="status">
            Prompt selected. Use your device’s copy command.
          </p>{/if}
      </section>
      <section class="goal">
        <h2>Same budget, verifiable run</h2>
        <p>
          Build the strongest bot possible using any legal method — search, heuristics, self-play,
          or trained models{game.nativeCode ? ', including a native Rust extension' : ''}. Clone the
          repository from
          <a href={game.repoUrl} target="_blank" rel="noreferrer">eamag/bgrsibench</a> instead of downloading
          a starter from this site.
        </p>
        <p>
          Match the benchmark limits ({game.wallMinutes} min wall clock, {game.maxCores} CPU cores,
          {game.memCapGb} GB RAM, Metal GPU when available) and keep full logs and traces (<code>
            dev.log
          </code>
          or raw session transcript, <code>run.json</code>, <code>NOTES.md</code>, and match
          reports) so the run can be verified. Local runs don’t change the
          <a href="/">leaderboard</a>.
        </p>
      </section>
      <section class="goal">
        <h2>Submit to the leaderboard</h2>
        <p>
          Every game is an open speedrun: the goal is to keep building stronger bots under the same
          rules and budget. Submissions are Rust source compiled to WebAssembly. Open a source-only
          PR to
          <a href={game.repoUrl} target="_blank" rel="noreferrer">eamag/bgrsibench</a> adding
          <code>submissions/community/&lt;handle&gt;/{game.key}/&lt;bot&gt;/</code>. Maintainers
          build and run submissions by hand. Exact commands are in the
          <a href={game.brief}>agent instructions</a>.
        </p>
      </section>
    </div>

    <aside class="panel">
      <div class="between" class:illustrated={hasArt}>
        <h2>{game.title}</h2>
        {#if hasArt}
          <div class="board"><PlayArt game={game.key} /></div>
        {:else}
          <GameMark id={game.key} />
        {/if}
      </div>
      <p>
        <a href={game.bgg} target="_blank" rel="noreferrer">{game.title} on BoardGameGeek</a>
      </p>
      <dl>
        <div>
          <dt>Setup</dt>
          <dd>{game.requires}</dd>
        </div>
        <div>
          <dt>Build budget</dt>
          <dd>{game.wallMinutes} min · {game.maxCores} cores · {game.memCapGb} GB</dd>
        </div>
        <div>
          <dt>Start time</dt>
          <dd>{game.initSeconds} seconds</dd>
        </div>
        <div>
          <dt>Move time</dt>
          <dd>{game.moveMs} ms per move</dd>
        </div>
        <div>
          <dt>Max submission</dt>
          <dd>{game.maxSubmissionMiB} MiB</dd>
        </div>
      </dl>
      {#if game.play || game.id}
        <div class="row links">
          {#if game.play}
            <a class="text-link" href={'/play?game=' + game.key}>
              <Gamepad2 size={17} />Play {game.title}
            </a>
          {/if}
          {#if game.id}
            <a class="text-link" href={'/games/' + game.id}>
              See results <ArrowRight size={15} />
            </a>
          {/if}
        </div>
      {/if}
    </aside>
  </div>
</div>

<style>
  .page {
    max-width: 1032px;
  }
  nav,
  .links,
  .handoff .row {
    flex-wrap: wrap;
  }
  nav a[aria-current] {
    background: var(--tint);
    border-color: light-dark(#b7a3ff, #6a58ac);
    color: var(--accent);
  }
  .columns {
    display: grid;
    grid-template-columns: minmax(0, 1.65fr) minmax(0, 1fr);
    gap: clamp(24px, 3.2vw, 46px);
    margin-top: 20px;
    align-items: start;
  }
  .panel {
    padding: clamp(18px, 2.4vw, 28px);
  }
  h2 {
    display: flex;
    align-items: center;
    gap: 8px;
    font-size: 20px;
  }
  p + p,
  h2 + p {
    margin-top: 9px;
  }
  p a {
    color: var(--accent);
    text-decoration: underline;
    text-underline-offset: 3px;
  }
  .handoff {
    background: light-dark(#f7f5ff, #211e33);
    border-color: light-dark(#ded6fc, #40386a);
  }
  .handoff h2 {
    font-size: 15px;
    color: var(--accent);
    letter-spacing: -0.02em;
  }
  .prompt {
    font-size: clamp(17px, 1.55vw, 20px);
    line-height: 1.55;
    color: var(--ink);
    letter-spacing: -0.019em;
    overflow-wrap: anywhere;
    margin: 14px 0 22px;
  }
  .handoff .row,
  .links {
    gap: 15px 22px;
  }
  .goal {
    margin-top: 26px;
  }
  aside .between {
    margin: 0 0 10px;
  }
  aside .between.illustrated {
    margin: -12px 0 6px;
  }
  aside h2 {
    font-size: 23px;
  }
  .board {
    width: 96px;
    flex-shrink: 0;
  }
  dl {
    margin: 20px 0;
    border-top: 1px solid var(--row);
  }
  dl div {
    display: flex;
    justify-content: space-between;
    gap: 12px;
    font-size: 14px;
    padding: 11px 0;
    border-bottom: 1px solid var(--row);
  }
  dt {
    color: var(--subtle);
    flex-shrink: 0;
  }
  dd {
    text-align: right;
    font-weight: 550;
  }
  @media (max-width: 800px) {
    .columns {
      grid-template-columns: minmax(0, 1fr);
    }
    .board {
      width: 80px;
    }
  }
  @media (max-width: 480px) {
    nav .button {
      padding-inline: 8px;
      gap: 5px;
      font-size: 13px;
    }
    .handoff .row {
      gap: 14px;
    }
    aside h2 {
      font-size: 20px;
    }
    aside .between {
      gap: 5px;
    }
    .board {
      width: 65px;
    }
  }
</style>
