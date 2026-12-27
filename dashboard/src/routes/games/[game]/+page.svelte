<script lang="ts">
  import Seo from '#lib/Seo.svelte';
  import { REPO, SITE } from '#lib/site.ts';
  import RunLinks from '#lib/RunLinks.svelte';
  import { ArrowLeft, Bot, ExternalLink, FileText, Gamepad2, Trophy } from '@lucide/svelte';
  import type { PageProps } from './$types';
  import { cohortName } from '#lib/data.ts';
  import { bggFor, variantFor } from '#lib/bgg.ts';
  import GameMark from '#lib/GameMark.svelte';
  import ScoreTable from '#lib/ScoreTable.svelte';
  import CostChart from '#lib/CostChart.svelte';
  import Prompt from '#lib/Prompt.svelte';
  import costs from '#lib/generated/costs.json';
  import { viewState } from '#lib/view.svelte.ts';
  import { currentGames, effort, pending, practiceFor } from '#lib/scores.ts';
  const view = viewState();
  let { data }: PageProps = $props();
  const entry = $derived(data.entry);
  // Missing for rulesets that are no longer played.
  const info = $derived(currentGames.find((g) => g.id === entry.id) ?? null);
  const title = $derived(info?.title ?? entry.title);
  const priced = $derived(costs.some((r) => r.game_id === entry.id));
  const bgg = $derived(info?.bgg ?? bggFor(entry.id));
  const variant = $derived(variantFor(entry.id));
  const practice = $derived(practiceFor(entry.id));
  const requested = $derived(view.params.get('cohort'));
  const filtered = $derived(
    requested === effort ? (entry.scoreSets.find((s) => s.cohort === effort) ?? null) : null
  );
  const current = $derived(filtered ?? entry.canonical);
  const leader = $derived(entry.canonical.field[0]);
  const pageTitle = $derived(
    title +
      (!info
        ? ' bot results (retired ruleset)'
        : leader
          ? ' AI bot leaderboard' + (info.open ? ' and speedrun' : '')
          : ' AI bot challenge') +
      ' · BoardGameRSIBench'
  );
  // Kept near 160 characters so search results show all of it.
  const description = $derived(
    (leader
      ? `Best ${title} AI bot: ${leader.model}, ${leader.pct.toFixed(1)}% of match points.`
      : `${title} AI bot challenge: no results yet.`) +
      (info?.open
        ? ' Compare bots, then send this page to your coding agent to enter yours.'
        : ' Compare bots built by AI coding agents.')
  );
  const prompt = $derived(
    `Enter my ${title} bot in BoardGameRSIBench, or build one if I don’t have one. Follow ${SITE}/games/${entry.id}.md. Test it under the real limits and ask me before you open a pull request.`
  );
  // Newer versions of retired rulesets.
  const successors: Record<string, string> = {
    breakthrough5: 'breakthrough',
    rs_dune_imperium: 'rs_dune_native',
    tag_cantstop: 'os_cantstop'
  };
  const successor = $derived(successors[entry.id]);
  const jsonLd = $derived([
    {
      '@type': 'WebPage',
      name: pageTitle,
      description,
      url: SITE + '/games/' + entry.id,
      about: { '@type': 'Game', name: title, ...(bgg ? { sameAs: bgg } : {}) }
    },
    {
      '@type': 'BreadcrumbList',
      itemListElement: [
        ['Leaderboard', SITE + '/'],
        ['Games', SITE + '/games'],
        [title, SITE + '/games/' + entry.id]
      ].map(([name, item], i) => ({ '@type': 'ListItem', position: i + 1, name, item }))
    },
    {
      '@type': 'ItemList',
      name: title + ' bot ranking',
      itemListElement: entry.canonical.field.map((r) => ({
        '@type': 'ListItem',
        position: r.place,
        name: r.model + ' (' + r.configuration + '): ' + r.pct.toFixed(1) + '% match points'
      }))
    }
  ]);
</script>

<svelte:head>
  <!-- Retired rulesets stay readable but out of search results. -->
  {#if !info}<meta name="robots" content="noindex" />{/if}
  {#if data.guide}
    <link rel="alternate" type="text/markdown" href={'/games/' + entry.id + '.md'} />
  {/if}
</svelte:head>

<Seo
  title={pageTitle}
  {description}
  {jsonLd}
  card={info
    ? { image: '/og/' + entry.id + '.jpg', alt: title + ' on BoardGameRSIBench' }
    : undefined}
/>
<div class="wrap page">
  <a class="crumb" href="/games"><ArrowLeft size={16} />All games</a>
  <div class="page-head">
    <div class="row">
      <GameMark id={entry.id} />
      <h1>{title}</h1>
      {#if practice}
        <a class="button primary play" href={practice.href}>
          <Gamepad2 size={22} />{practice.label}
        </a>
      {/if}
    </div>
    {#if bgg}
      <p>
        <a class="text-link" href={bgg} target="_blank" rel="noreferrer">
          Game description and rules on BoardGameGeek<ExternalLink size={14} />
        </a>
      </p>
    {/if}
    {#if variant}
      <p class="hint">
        {variant.note}
        <a class="text-link" href={variant.url} target="_blank" rel="noreferrer">
          Variant of {variant.parent}<ExternalLink size={14} />
        </a>
      </p>
    {/if}
    {#if !info}
      <p class="hint">
        This ruleset is no longer played. Its results stay here for reference.
        {#if successor}<a class="text-link" href={'/games/' + successor}>
            See the current version
          </a>{/if}
      </p>
    {/if}
  </div>
  {#if info}
    <div class="tracks">
      <div class="panel">
        <span class="badge">1 · Our benchmark</span>
        <p>
          AI coding agents build bots under the same budget, and the bots play each other.
          {#if leader}<b>{leader.model}</b> leads with {leader.pct.toFixed(1)}% of match points.{:else}No
            results yet.{/if}
        </p>
        <a class="button" href="#results"><Trophy size={17} />See results</a>
      </div>
      <div class="panel open">
        <span class="badge">2 · Speedrun climb</span>
        {#if info.open}
          <p>
            <b>Open to everyone.</b> Bring your {title} bot, or have your agent build one, then keep improving
            it and submit it as a pull request.
          </p>
          <a class="button primary" href="#enter"><Bot size={17} />Enter your bot</a>
        {:else}
          <p>This game is not open to outside bots yet.</p>
        {/if}
      </div>
    </div>
  {/if}
  {#if practice?.note}<p class="hint play-note">{practice.note}</p>{/if}
  {#each pending.filter((p) => p.id === entry.id) as p}
    <aside class="panel pending-note">
      <strong>{p.model} · {p.status}</strong>
      <RunLinks model={p.model} id={p.id} cohort={p.cohort} />
      <p>
        {p.builds} archived build{p.builds === 1 ? '' : 's'} excluded from rankings until peer matches
        are complete.
      </p>
    </aside>
  {/each}
  <section id="results">
    {#if info}<span class="badge part">1 · Our benchmark</span>{/if}
    <div class="section-title">
      <h2>Results</h2>
      {#if filtered}
        <span class="hint">
          {cohortName(filtered.cohort)} ·
          <a class="text-link" href={'/games/' + entry.id}>All models</a>
        </span>
      {/if}
    </div>
    {#if current.cohort === 'helium_20261221'}
      <p class="note">
        Helium played every other build. Each opponent’s score covers only its matches against
        Helium.
      </p>
    {/if}
    {#if entry.id === 'chess'}
      <p class="note">
        GPT-6.1 Terra built its bot on Stockfish 15.1, an existing engine, which the task allows.
        The other three models describe their engines as their own work.
      </p>
    {/if}
    {#if current.field.length}
      <ScoreTable scores={current} />
    {:else}
      <p>No bot has been scored on this game yet.</p>
    {/if}
  </section>
  {#if entry.canonical.field.length}
    <section class="section" id="price">
      <div class="section-title"><h2>Price and strength</h2></div>
      {#if priced}
        <CostChart only={entry.id} />
      {:else}
        <p>These runs have no price record, so there is no chart for this game.</p>
      {/if}
    </section>
  {/if}
  {#if info}
    <section class="section" id="settings">
      <div class="section-title"><h2>Settings</h2></div>
      <dl class="panel">
        {#each [['Setup', info.setup.replaceAll('`', '')], ['Information', info.hidden ? 'Some information is hidden' : 'Nothing is hidden'], ['Time per move', info.moveMs + ' ms, one CPU thread'], ['Time to start', info.initSeconds + ' s'], ['Matches per pairing', String(info.matches)], ['Scoring', 'Win 1, draw 0.5, loss 0. A crash, illegal move or timeout loses.'], ['Build budget for AI agents', `${info.wallMinutes} minutes, ${info.maxCores} CPU cores, ${info.memCapGb} GB RAM`]] as [name, value]}
          <div>
            <dt>{name}</dt>
            <dd>{value}</dd>
          </div>
        {/each}
      </dl>
      <p class="hint after">
        These are the current settings. Older results may have used others.
        {#if info.rules}
          <a
            class="text-link"
            href={REPO + '/blob/main/' + info.rules}
            target="_blank"
            rel="noreferrer"
          >
            Full rules<ExternalLink size={14} />
          </a>
        {/if}
      </p>
    </section>
  {/if}
  {#if data.guide}
    <section class="section" id="enter">
      {#if info}<span class="badge part">2 · Speedrun climb</span>{/if}
      <div class="section-title">
        <h2>{info?.open ? 'Enter your bot' : 'Build a bot'}</h2>
      </div>
      {#if info?.open}
        <p class="lead">
          Already built a {title} bot? Send this page to your coding agent. The instructions below cover
          adapting the bot, testing it under the real limits and submitting it.
        </p>
        <Prompt {prompt}>
          <a class="text-link" href={'/games/' + entry.id + '.md'}>
            <FileText size={16} />Instructions as Markdown
          </a>
          <a class="text-link" href={REPO} target="_blank" rel="noreferrer">
            <ExternalLink size={16} />GitHub repo
          </a>
        </Prompt>
      {/if}
      <!-- svelte-ignore a11y_no_noninteractive_tabindex -->
      <pre
        class="panel"
        tabindex="0"
        role="region"
        aria-label="Instructions for agents">{data.guide}</pre>
    </section>
  {/if}
</div>

<style>
  .section-title {
    flex-wrap: wrap;
    gap: 12px;
  }
  .page-head .row {
    gap: 12px;
    flex-wrap: wrap;
  }
  .page-head p {
    margin-top: 12px;
  }
  .page-head p .text-link {
    white-space: normal;
  }
  .tracks {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 14px;
    margin-bottom: 22px;
  }
  .tracks > div {
    display: flex;
    flex-direction: column;
    align-items: flex-start;
    gap: 14px;
    padding: 20px 22px;
  }
  .tracks .open {
    background: light-dark(#f7f5ff, #211e33);
    border-color: light-dark(#ded6fc, #40386a);
  }
  .tracks a {
    margin-top: auto;
  }
  .play {
    margin-left: auto;
    min-height: 52px;
    padding-inline: 28px;
    font-size: 17px;
  }
  .play-note {
    margin: -8px 0 18px;
    text-align: right;
  }
  .part {
    display: inline-block;
    margin-bottom: 12px;
  }
  .lead {
    max-width: 720px;
    margin-bottom: 18px;
  }
  .after {
    margin-top: 12px;
  }
  dl {
    padding: 4px 22px;
  }
  dl div {
    display: grid;
    grid-template-columns: 220px minmax(0, 1fr);
    gap: 4px 20px;
    padding: 12px 0;
    font-size: 14px;
  }
  dl div + div {
    border-top: 1px solid var(--row);
  }
  dt {
    color: var(--subtle);
  }
  pre {
    margin: 18px 0 0;
    padding: 20px 22px;
    max-height: 560px;
    overflow: auto;
    white-space: pre-wrap;
    overflow-wrap: anywhere;
    color: var(--text);
    font:
      13px/1.6 ui-monospace,
      SFMono-Regular,
      Menlo,
      monospace;
  }
  .pending-note {
    margin-bottom: 22px;
    padding: 16px;
  }
  .note {
    margin-bottom: 16px;
  }
  @media (max-width: 600px) {
    .play {
      width: 100%;
      justify-content: center;
    }
    .play-note {
      text-align: left;
    }
    .tracks {
      grid-template-columns: minmax(0, 1fr);
    }
    h1 {
      font-size: 26px;
    }
    dl div {
      grid-template-columns: minmax(0, 1fr);
    }
    dl,
    pre {
      padding-inline: 14px;
    }
  }
</style>
