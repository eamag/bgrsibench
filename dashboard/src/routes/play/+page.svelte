<script lang="ts">
  import Seo from '#lib/Seo.svelte';
  import { onMount } from 'svelte';
  import { dev } from '$app/env';
  import {
    BookOpen,
    CodeXml,
    Bot,
    Check,
    ChevronRight,
    GraduationCap,
    Play,
    Users,
    ChartNoAxesColumn
  } from '@lucide/svelte';
  import { probe, hasHarmoniesPort } from '#lib/localPractice.ts';
  import { ports } from '#lib/data.ts';
  import { viewState } from '#lib/view.svelte.ts';
  import ModelMark from '#lib/ModelMark.svelte';
  import PlayArt from '#lib/PlayArt.svelte';
  import { localOpponents, type Opponent } from '#lib/games/backgammon/lib/opponents.ts';
  import challenges from '#lib/generated/challenge.json';

  const view = viewState();
  const games = [
    { id: 'harmonies', name: 'Harmonies' },
    { id: 'backgammon', name: 'Backgammon' },
    { id: 'dune', name: 'Dune: Imperium' },
    { id: 'poker', name: 'Poker' }
  ];
  const game = $derived(games.find((g) => g.id === view.params.get('game')) ?? games[0]);
  const bgg = $derived(challenges.find((c) => c.key === game.id)?.bgg ?? null);
  const harmonies = $derived(game.id === 'harmonies');
  const nard = $derived(game.id === 'backgammon');
  const dune = $derived(game.id === 'dune');
  const poker = $derived(game.id === 'poker');
  const standings = $derived(challenges.find((c) => c.key === game.id)?.id ?? game.id);
  const seat = $derived(view.params.get('seat') === '2' ? 2 : 1);
  let available = $state<string[]>([]);
  let local = $state<Opponent[]>([]);
  let duneReady = $state(false);
  let ready = $state(!dev);
  onMount(async () => {
    if (!dev) return;
    const [found, nardBots, hasDune] = await Promise.all([
      Promise.all(ports.map(({ id }) => hasHarmoniesPort(id))),
      localOpponents(),
      probe('/_local/dune/app.html', 'X-Dune-Local')
    ]);
    available = ports.filter((_, i) => found[i]).map((p) => p.id);
    local = nardBots;
    duneReady = hasDune;
    ready = true;
  });

  type Choice = { id: string; name: string; style: string; slug?: string };
  const choices = $derived<Choice[]>(
    poker
      ? [
          {
            id: 'claude-sonnet-5-6',
            name: 'Claude Sonnet 5.6',
            slug: 'claude-sonnet-5-6',
            style:
              'Learned a strategy by playing itself, and works out the last betting round as it plays.'
          }
        ]
      : nard
        ? [
            ...local.map(({ id, name }) => ({
              id,
              name,
              slug: id,
              style:
                id === 'helium'
                  ? 'Looks ahead at all 21 possible dice rolls for the opponent.'
                  : 'Uses a trained network to evaluate each legal position.'
            })),
            {
              id: 'wildbg',
              name: 'WildBG',
              style: 'Full game with hints, move analysis and the doubling cube.'
            },
            {
              id: 'mistral',
              name: 'Mistral 5 Flash',
              style: 'A WASM bot written by Mistral 5 Flash.'
            },
            {
              id: 'racer',
              name: 'Racer',
              style: 'A simpler opponent that races home and avoids exposed checkers.'
            }
          ]
        : [
            ...ports.filter((p) => available.includes(p.id)),
            {
              id: 'smart',
              name: 'Smart',
              style: 'A built-in opponent that balances terrain and habitats.'
            },
            {
              id: 'mistral-5-flash',
              name: 'Mistral 5 Flash',
              style: 'A WASM bot written by Mistral 5 Flash.'
            },
            {
              id: 'mcts',
              name: 'MCTS',
              style: 'Simulates possible turns before choosing a move.'
            },
            { id: 'greedy', name: 'Greedy', style: 'Goes for immediate points.' }
          ]
  );
  const requestedModel = $derived(view.params.get('model'));
  const matched = $derived(choices.find((b) => (b.slug ?? b.id) === requestedModel));
  const selected = $derived(matched ?? (requestedModel ? null : choices[0]));
  const unavailable = $derived(ready && !dune && !!requestedModel && !matched);
  const link = $derived(
    poker
      ? '/play/poker'
      : nard
        ? '/play/backgammon?bot=' + (selected?.id ?? '')
        : '/play/harmonies?bot=' + (selected?.id ?? '') + '&seat=' + seat + '&autostart=1'
  );
  const details = $derived.by(() => {
    if (!selected) return '';
    if (poker) return 'Heads-up no-limit Texas Hold’em over 50 hands.';
    if (nard) {
      return selected?.id === 'wildbg'
        ? 'Switch between money play and one-point games at the table.'
        : 'One-point game without a doubling cube.';
    }
    return ['mistral', 'deepseek'].includes(selected?.id)
      ? 'This version uses 512 search iterations per move.'
      : '';
  });
</script>

<Seo
  title="Play board game bots in your browser · BoardGameRSIBench"
  description="Play Backgammon, Harmonies, Dune: Imperium or Poker against bots built by AI coding agents, right in your browser."
/>

<div class="wrap page lobby">
  <div class="page-head">
    <h1>Play a bot</h1>
    <p>Practice games stay on your device and don’t affect the leaderboard.</p>
  </div>
  <div class="games" role="group" aria-label="Choose a game">
    {#each games as g}
      <button
        class={g.id}
        aria-pressed={game.id === g.id}
        onclick={() => view.update({ game: g.id, model: null, seat: null })}
      >
        <span class="art"><PlayArt game={g.id} /></span>
        <span><b>{g.name}</b></span>
      </button>
    {/each}
  </div>

  <section class="panel table" aria-label={game.name + ' setup'}>
    <div class="options">
      {#if dune}
        <h2>Ashen Concord</h2>
        <div class="rivals row">
          <Users size={20} />You, Mistral 5 Flash and two autopilot seats
        </div>
      {:else}
        <h2>Choose your opponent</h2>
        {#if ready}
          {#each choices as bot (bot.id)}
            <button
              class="choice"
              aria-pressed={selected?.id === bot.id}
              onclick={() => view.update({ model: bot.slug ?? bot.id })}
            >
              <span class="mark">
                {#if bot.slug}<ModelMark name={bot.name} size={23} />{:else}<Bot size={21} />{/if}
              </span>
              <span><b>{bot.name}</b><small>{bot.style}</small></span>
              <span class="check">
                {#if selected?.id === bot.id}<Check size={14} strokeWidth={3} />{/if}
              </span>
            </button>
          {/each}
        {:else}
          <p role="status">Loading opponents…</p>
        {/if}
      {/if}
    </div>
    <div class="start">
      <h2>{game.name}</h2>
      {#if bgg}
        <p>
          <a class="text-link" href={bgg} target="_blank" rel="noreferrer">
            {game.name} on BoardGameGeek
          </a>
        </p>
      {/if}
      {#if ready && dune}
        <a class="primary button" href="/play/dune"><Play size={16} />Start match</a>
      {:else if ready}
        {#if harmonies}
          <div class="between">
            <b>Your seat</b>
            <div class="segmented" role="group" aria-label="Your seat">
              <button aria-pressed={seat === 1} onclick={() => view.update({ seat: null })}>
                Go first
              </button>
              <button aria-pressed={seat === 2} onclick={() => view.update({ seat: '2' })}>
                Go second
              </button>
            </div>
          </div>
        {/if}
        {#if unavailable}
          <p class="hint" role="alert">
            The requested opponent isn’t included in this build. No match has been started. Choose a
            listed opponent.
          </p>
        {/if}
        {#if selected}
          <a class="primary button" href={link}><Play size={16} />Start match</a>
        {:else}
          <button class="primary button" disabled><Play size={16} />Start match</button>
        {/if}
        {#if selected && (details || selected.slug)}
          <p class="hint">
            {details}
            {selected.slug
              ? 'This local practice bot may choose different moves from the benchmark bot.'
              : ''}
          </p>
        {/if}
      {/if}
      <nav aria-label={game.name + ' resources'}>
        {#if harmonies || nard}
          <a href={nard ? '/play/backgammon?bot=pvp' : '/play/harmonies'}>
            <Users size={16} />{nard
              ? 'Pass and play'
              : 'More options & pass and play'}<ChevronRight size={15} />
          </a>
        {/if}
        {#if harmonies || (duneReady && dune)}
          <a href={'/play/' + game.id + '?mode=tutorial'}>
            <GraduationCap size={17} />Interactive tutorial<ChevronRight size={15} />
          </a>
        {/if}
        {#if harmonies || dune}
          <a href={'/play/' + game.id + '/strategy'}>
            <BookOpen size={16} />Strategy guide<ChevronRight size={15} />
          </a>
        {/if}
        {#if !dune}
          <a href={'/build/' + game.id}>
            <CodeXml size={16} />Build a bot<ChevronRight size={15} />
          </a>
        {/if}
        <a href={'/games/' + standings}>
          <ChartNoAxesColumn size={16} />Benchmark standings<ChevronRight size={15} />
        </a>
      </nav>
    </div>
  </section>
</div>

<style>
  .lobby {
    max-width: 1040px;
  }
  .games {
    display: grid;
    grid-template-columns: repeat(4, minmax(0, 1fr));
    gap: 16px;
    margin-bottom: 24px;
  }
  .games button {
    position: relative;
    isolation: isolate;
    display: flex;
    flex-direction: row-reverse;
    justify-content: space-between;
    align-items: center;
    overflow: hidden;
    text-align: left;
    border-radius: 14px;
    padding-left: clamp(14px, 2vw, 24px);
    border: 1px solid light-dark(#18183316, #ffffff14);
    transition:
      border-color 0.15s,
      box-shadow 0.15s;
    min-height: 112px;
  }
  .games b {
    font-size: clamp(17px, 1.6vw, 21px);
    line-height: 1.2;
    letter-spacing: -0.035em;
  }
  small {
    display: block;
    color: var(--subtle);
    font-size: 13px;
    line-height: 1.45;
    margin-top: 4px;
  }
  .art {
    width: 40%;
    align-self: stretch;
    flex: none;
    display: flex;
    align-items: end;
  }
  .art :global(svg) {
    width: 100%;
    height: auto;
  }
  .harmonies {
    background: light-dark(#e4f4ee, #18332b);
  }
  .backgammon {
    background: light-dark(#f0ebff, #29223f);
  }
  .dune {
    background: light-dark(#fff0d7, #3a2c17);
  }
  .poker {
    background: light-dark(#e3f3e6, #1b3324);
  }
  .games button:hover,
  .choice:hover {
    border-color: light-dark(#a192ed, #7564bd);
  }
  .games button[aria-pressed='true'] {
    border-color: var(--purple);
    box-shadow: inset 0 0 0 1px var(--purple);
  }
  .table {
    display: grid;
    grid-template-columns: minmax(0, 1.48fr) minmax(300px, 1fr);
    align-items: start;
    gap: clamp(24px, 4vw, 56px);
    padding: clamp(22px, 3vw, 36px);
  }
  .options,
  .start {
    display: grid;
    gap: 12px;
    min-width: 0;
  }
  h2 {
    font-size: 21px;
  }
  .options h2 {
    margin-bottom: 5px;
  }
  .choice {
    text-align: left;
    border: 1px solid var(--line);
    border-radius: 11px;
    display: grid;
    grid-template-columns: auto 1fr auto;
    gap: 14px;
    align-items: center;
    padding: 15px;
  }
  .choice[aria-pressed='true'] {
    border-color: var(--purple);
    background: light-dark(#f8f7ff, #232035);
  }
  .mark,
  .check {
    display: grid;
    place-items: center;
    flex: none;
  }
  .mark {
    width: 38px;
    height: 38px;
    border-radius: 10px;
    color: var(--subtle);
    background: var(--light);
  }
  .choice[aria-pressed='true'] .mark {
    background: var(--surface);
  }
  .check {
    width: 20px;
    height: 20px;
    border: 1px solid light-dark(#c6c7d1, #55566a);
    border-radius: 50%;
  }
  .choice[aria-pressed='true'] .check {
    background: var(--purple);
    border-color: var(--purple);
    color: white;
  }
  .rivals {
    margin-top: 12px;
    color: var(--text);
  }
  .start {
    font-size: 14px;
  }
  .between {
    gap: 8px;
    flex-wrap: wrap;
    margin-top: 6px;
  }
  .start .primary {
    min-height: 46px;
    margin-top: 6px;
    font-size: 15px;
  }
  .start .primary:disabled {
    opacity: 0.55;
    cursor: not-allowed;
  }
  nav {
    display: grid;
    border-top: 1px solid var(--line);
    margin-top: 8px;
    padding-top: 8px;
  }
  nav a {
    display: flex;
    gap: 10px;
    align-items: center;
    min-height: 41px;
    font-weight: 530;
    color: var(--text);
  }
  nav :global(svg:last-child) {
    margin-left: auto;
  }
  nav a:hover {
    color: var(--accent);
  }
  @media (max-width: 950px) {
    .games button {
      min-height: 90px;
    }
    .art {
      width: 34%;
    }
    .choice {
      gap: 10px;
      padding: 13px;
    }
    .table {
      gap: 24px;
    }
  }
  @media (max-width: 790px) {
    .games {
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 9px;
      margin-bottom: 16px;
    }
    .games button {
      flex-direction: column;
      align-items: center;
      text-align: center;
      padding: 5px 2px 12px;
      justify-content: flex-end;
    }
    .games b {
      font-size: clamp(12px, 3.4vw, 16px);
    }
    .art {
      width: 100%;
      align-self: center;
      justify-content: center;
      margin-bottom: 3px;
    }
    .art :global(svg) {
      height: clamp(54px, 14vw, 72px);
      width: auto;
      border-radius: 6px;
    }
    .table {
      grid-template-columns: minmax(0, 1fr);
      padding: 18px;
      gap: 18px;
    }
    h2 {
      font-size: 19px;
    }
    .options,
    .start {
      gap: 9px;
    }
    .start h2 {
      display: none;
    }
    .choice small {
      font-size: 12px;
    }
    .choice {
      padding: 11px;
    }
    .mark {
      width: 30px;
      height: 30px;
    }
    .lobby {
      padding-top: 24px;
    }
  }
  @media (max-width: 380px) {
    .games {
      gap: 5px;
    }
    .games b {
      font-size: 11px;
    }
    .choice {
      gap: 7px;
    }
    .table {
      padding: 13px;
    }
    .segmented button {
      padding-inline: 9px;
    }
  }
</style>
