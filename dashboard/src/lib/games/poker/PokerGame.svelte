<script lang="ts">
  import { onMount } from 'svelte';
  import { RefreshCw } from '@lucide/svelte';
  import { ArenaBot } from '../../arena/arenaBot';
  import ModelMark from '../../ModelMark.svelte';
  import Card from './Card.svelte';
  import engineUrl from './poker_engine.wasm?url';
  import {
    betTo,
    cardText,
    CHECK_OR_CALL,
    clinchedBy,
    describe,
    FOLD,
    PokerEngine,
    type HandResult,
    type View
  } from './engine';

  const BOT_NAME = 'Claude Sonnet 5.6';
  const BOT_URL = '/play/bots/sonnet/poker.wasm';
  // The bot had 100 ms a move in the benchmark. WebAssembly is slower than its native build.
  const MOVE_TIME_MS = 200;
  const STREETS = ['Before the flop', 'Flop', 'Turn', 'River'];
  const ME = 0;
  const BOT = 1;

  type Entry = { who: string; text: string };
  /** A finished hand stays on the table until the next one is dealt. */
  type Finished = HandResult & { hole: string[]; theirs: string[] };

  let engine: PokerEngine | undefined;
  let bot: ArenaBot | undefined;
  let run = 0; // bumped on every new match, so a stale bot loop stops

  let view = $state.raw<View>();
  let finished = $state.raw<Finished | null>(null);
  let status = $state<'loading' | 'ready' | 'thinking' | 'error'>('loading');
  let error = $state('');
  let log = $state.raw<Entry[]>([]);
  let reveal = $state(false);
  let lastMove = $state('');
  let raiseTo = $state(0);
  let nextButton = $state<HTMLButtonElement>();

  const myTurn = $derived(
    !!view && !finished && !view.terminal && view.current_player === ME && status === 'ready'
  );
  const canRaise = $derived(myTurn && view!.max_bet > 0);
  const target = $derived(
    view ? Math.min(view.max_bet, Math.max(view.min_raise_to, Math.round(raiseTo) || 0)) : 0
  );
  const presets = $derived.by(() => {
    if (!view || !canRaise) return [];
    const potAfterCall = view.pot + view.to_call;
    const size = (share: number) =>
      Math.min(
        view!.max_bet,
        Math.max(view!.min_raise_to, view!.current_bet + Math.round(share * potAfterCall))
      );
    const all = [
      { label: 'Min', chips: view.min_raise_to },
      { label: '½ pot', chips: size(0.5) },
      { label: 'Pot', chips: size(1) },
      { label: 'All-in', chips: view.max_bet }
    ];
    return all.filter(
      (p, i) => p.label === 'All-in' || (p.chips < view!.max_bet && p.chips !== all[i - 1]?.chips)
    );
  });
  const table = $derived.by(() => {
    if (!view) return null;
    if (finished) {
      return {
        hand: finished.hand_number,
        button: finished.button,
        board: finished.board,
        pot: finished.pot,
        mine: finished.hole,
        theirs: finished.shown_hands?.[BOT] ?? (reveal ? finished.theirs : undefined),
        stacks: finished.delta.map((d) => view!.initial_stack + d),
        bets: [0, 0]
      };
    }
    return {
      hand: view.hand_number,
      button: view.button,
      board: view.board,
      pot: view.pot,
      mine: view.hole_cards,
      theirs: undefined,
      stacks: view.stacks,
      bets: view.street_bets
    };
  });
  const clinched = $derived(view ? clinchedBy(view) : null);
  const score = $derived(view?.cum_chips[ME] ?? 0);
  const chips = (n: number) => (n === 1 ? '1 chip' : `${n} chips`);
  const signed = (n: number) => (n > 0 ? '+' : n < 0 ? '−' : '') + Math.abs(n);

  const handText = $derived.by(() => {
    if (!finished) return '';
    const won = finished.delta[ME];
    const outcome =
      won > 0 ? `You win ${chips(won)}` : won < 0 ? `You lose ${chips(-won)}` : 'Split pot';
    const names = finished.hand_categories?.map((c) => c.toLowerCase());
    return names
      ? `${outcome}. You had ${names[ME]}, ${BOT_NAME} had ${names[BOT]}.`
      : `${outcome}. ${won > 0 ? BOT_NAME : 'You'} folded.`;
  });
  const matchText = $derived.by(() => {
    if (!view?.terminal) return '';
    if (score === 0) return 'Match over: a draw.';
    return score > 0
      ? `You win the match by ${chips(score)}.`
      : `${BOT_NAME} wins the match by ${chips(-score)}.`;
  });

  function withTimeout<T>(work: Promise<T>, ms: number): Promise<T> {
    return new Promise((resolve, reject) => {
      const timer = setTimeout(
        () => reject(new Error(`No answer within ${ms / 1000} seconds`)),
        ms
      );
      work.then(resolve, reject).finally(() => clearTimeout(timer));
    });
  }

  const pause = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));
  const randomSeed = () => crypto.getRandomValues(new BigUint64Array(1))[0];

  async function loadEngine() {
    const response = await fetch(engineUrl);
    if (!response.ok) throw new Error(`Game engine: HTTP ${response.status}`);
    return PokerEngine.load(await response.arrayBuffer());
  }

  function dropBot() {
    bot?.dispose();
    bot = undefined;
  }

  async function readyBot() {
    bot ??= new ArenaBot(BOT_URL, MOVE_TIME_MS);
    await withTimeout(bot.newGame(), 60_000);
  }

  function fail(cause: unknown) {
    error = cause instanceof Error ? cause.message : String(cause);
    status = 'error';
    dropBot();
  }

  function dealt(from: number, board: string[]): Entry[] {
    return [
      [3, 'Flop'],
      [4, 'Turn'],
      [5, 'River']
    ]
      .filter(([size]) => (size as number) > from && (size as number) <= board.length)
      .map(([size, name]) => ({
        who: name as string,
        text: board
          .slice(size === 3 ? 0 : (size as number) - 1, size as number)
          .map(cardText)
          .join(' ')
      }));
  }

  function apply(action: number, name: string, seat: number) {
    const before = view!;
    engine!.apply(action);
    const after = engine!.view(ME);
    const entries = [{ who: seat === ME ? 'You' : BOT_NAME, text: describe(name) }];
    if (seat === BOT) lastMove = describe(name);
    const over = after.terminal || after.hand_number !== before.hand_number;
    view = after;
    if (over) {
      finished = {
        ...after.last_hand!,
        hole: before.hole_cards,
        theirs: engine!.lastCards()![BOT]
      };
      entries.push(...dealt(before.board.length, finished.board));
      entries.push({ who: `Hand ${before.hand_number + 1}`, text: handText });
    } else {
      entries.push(...dealt(before.board.length, after.board));
      raiseTo = after.min_raise_to;
    }
    log = [...entries.reverse(), ...log];
  }

  async function botTurns(id: number) {
    while (id === run && view && !finished && !view.terminal && view.current_player === BOT) {
      status = 'thinking';
      const observation = engine!.botObservation(randomSeed());
      const [action] = await Promise.all([
        withTimeout(bot!.decide(observation), 15_000),
        pause(600)
      ]);
      if (id !== run) return;
      apply(action, observation.names[observation.legal.indexOf(action)], BOT);
    }
    if (id === run) status = 'ready';
  }

  async function start() {
    const id = ++run;
    status = 'loading';
    error = '';
    view = undefined;
    finished = null;
    lastMove = '';
    log = [];
    dropBot();
    try {
      engine ??= await loadEngine();
      await readyBot();
      if (id !== run) return;
      await engine.newMatch(randomSeed());
      if (id !== run) return;
      view = engine.view(ME);
      raiseTo = view.min_raise_to;
      await botTurns(id);
    } catch (cause) {
      if (id === run) fail(cause);
    }
  }

  async function play(action: number, name: string) {
    if (!myTurn) return;
    const id = run;
    try {
      apply(action, name, ME);
      await botTurns(id);
    } catch (cause) {
      if (id === run) fail(cause);
    }
  }

  function raise() {
    const { max_bet, current_bet } = view!;
    const verb = target === max_bet ? 'all_in' : current_bet ? 'raise_to' : 'bet';
    void play(betTo(target), `${verb} ${target}`);
  }

  async function nextHand() {
    const id = run;
    finished = null;
    lastMove = '';
    raiseTo = view!.min_raise_to;
    try {
      await botTurns(id);
    } catch (cause) {
      if (id === run) fail(cause);
    }
  }

  // The action buttons go away when a hand ends, so keyboard focus moves on to the next step.
  $effect(() => nextButton?.focus({ preventScroll: true }));

  onMount(() => {
    void start();
    return () => {
      run++;
      dropBot();
    };
  });
</script>

{#snippet dealer(seat: number)}
  {#if table?.button === seat}
    <span class="dealer" role="img" aria-label="Dealer button" title="Dealer button">D</span>
  {/if}
{/snippet}

<div class="game">
  {#if status === 'error'}
    <div class="panel failure" role="alert">
      <p><b>{BOT_NAME} or the game engine is unavailable.</b> {error}</p>
      <p class="hint">No other opponent is substituted. Trying again starts a new match.</p>
      <button class="button primary" type="button" onclick={start}>Try again</button>
    </div>
  {/if}

  <div class="columns">
    <div class="felt" data-testid="table">
      <div class="between line">
        <span>{table && view ? `Hand ${table.hand + 1} of ${view.max_hands}` : ''}</span>
        {#if view}
          <span data-testid="score">Match score: <b>{signed(score)}</b></span>
        {/if}
      </div>

      <div class="seat">
        <div class="who">
          <span class="mark"><ModelMark name={BOT_NAME} size={20} /></span>
          <b>{BOT_NAME}</b>{@render dealer(BOT)}
          {#if table}<span class="chips">{table.stacks[BOT]} chips</span>{/if}
        </div>
        <div class="cards">
          {#each [0, 1] as i (i)}<Card card={table?.theirs?.[i]} order={i} />{/each}
        </div>
        <p class="bet">
          {#if table?.bets[BOT]}In front: {table.bets[BOT]}{/if}
          {#if lastMove && !finished}<span class="move">{lastMove}</span>{/if}
        </p>
      </div>

      <div class="middle">
        <div class="cards board" role="group" aria-label="Board">
          {#each [0, 1, 2, 3, 4] as i (i + (table?.board[i] ?? ''))}
            <Card card={table?.board[i]} empty={!table?.board[i]} order={i < 3 ? i : 0} />
          {/each}
        </div>
        <p class="pot">Pot <b>{table?.pot ?? 0}</b></p>
      </div>

      <div class="seat">
        <p class="bet">
          {#if table?.bets[ME]}In front: {table.bets[ME]}{/if}
        </p>
        <div class="cards" role="group" aria-label="Your cards">
          {#each table?.mine ?? [undefined, undefined] as card, i (i + (card ?? ''))}
            <Card {card} order={i} />
          {/each}
        </div>
        <div class="who">
          <b>You</b>{@render dealer(ME)}
          {#if table}<span class="chips">{table.stacks[ME]} chips</span>{/if}
        </div>
      </div>
    </div>

    <div class="side">
      <section class="panel" aria-label="Your move" data-testid="actions">
        <p class="status" role="status" data-status={view?.terminal ? 'over' : status}>
          {#if status === 'error'}
            Stopped
          {:else if !view}
            Loading {BOT_NAME} (2 MB)…
          {:else if finished}
            {handText}
            {#if matchText}<strong>{matchText}</strong>{/if}
          {:else if myTurn}
            {STREETS[view.street_index]}: your turn{view.to_call ? `, ${view.to_call} to call` : ''}
          {:else}
            {BOT_NAME} is thinking…
          {/if}
        </p>

        {#if finished && view && status !== 'error'}
          {#if view.terminal}
            <button class="button primary" type="button" bind:this={nextButton} onclick={start}>
              Play another match
            </button>
          {:else}
            <button class="button primary" type="button" bind:this={nextButton} onclick={nextHand}>
              Next hand
            </button>
          {/if}
        {:else}
          <div class="moves">
            {#if view && myTurn && view.to_call}
              <button class="button" type="button" onclick={() => play(FOLD, 'fold')}>Fold</button>
            {/if}
            <button
              class="button"
              type="button"
              disabled={!myTurn}
              onclick={() => play(CHECK_OR_CALL, view!.to_call ? `call ${view!.to_call}` : 'check')}
            >
              {myTurn && view!.to_call ? `Call ${view!.to_call}` : 'Check'}
            </button>
            {#if canRaise}
              <button class="button primary" type="button" onclick={raise}>
                {target === view!.max_bet
                  ? `All-in, ${target}`
                  : view!.current_bet
                    ? `Raise to ${target}`
                    : `Bet ${target}`}
              </button>
            {/if}
          </div>
          {#if canRaise && view!.min_raise_to < view!.max_bet}
            <div class="sizes" role="group" aria-label="Bet size">
              {#each presets as preset (preset.label)}
                <button
                  class="button"
                  type="button"
                  aria-pressed={target === preset.chips}
                  onclick={() => (raiseTo = preset.chips)}
                >
                  {preset.label}
                </button>
              {/each}
            </div>
            <label class="slider">
              <span class="screen-reader">Bet or raise to</span>
              <input
                type="range"
                min={view!.min_raise_to}
                max={view!.max_bet}
                bind:value={raiseTo}
              />
            </label>
          {/if}
        {/if}

        <label class="reveal">
          <input type="checkbox" bind:checked={reveal} />
          Show the bot’s cards after every hand
        </label>

        {#if clinched !== null && status !== 'error'}
          <p class="hint clinched">
            {clinched === ME
              ? 'You have already won this match: your lead is larger than the blinds you still have to post.'
              : `${BOT_NAME} has already won this match: its lead is larger than the blinds it still has to post, so it now checks or folds every hand.`}
          </p>
        {/if}
      </section>

      <section class="panel log-panel" aria-labelledby="poker-log">
        <div class="between">
          <h2 id="poker-log">Moves</h2>
          <button class="button" type="button" onclick={start}>
            <RefreshCw size={15} />New match
          </button>
        </div>
        <!-- svelte-ignore a11y_no_noninteractive_tabindex -->
        <div class="log" role="region" aria-label="Move log, newest first" tabindex="0">
          <ul>
            {#each log as entry, i (log.length - i)}
              <li><b>{entry.who}:</b> {entry.text}</li>
            {:else}
              <li class="hint">No moves yet.</li>
            {/each}
          </ul>
        </div>
      </section>
    </div>
  </div>
</div>

<style>
  .game,
  .side {
    display: grid;
    gap: 14px;
    align-content: start;
    min-width: 0;
  }
  .columns {
    display: grid;
    grid-template-columns: minmax(0, 1.65fr) minmax(290px, 1fr);
    align-items: start;
    gap: 14px;
  }
  .felt {
    --card: 62px;
    display: grid;
    align-content: space-between;
    gap: 14px;
    min-height: 540px;
    padding: 18px;
    border-radius: 22px;
    color: #fff;
    background: #17603f;
    border: 6px solid light-dark(#0f4a30, #0c3a26);
  }
  .felt .line {
    font-size: 14px;
  }
  .seat,
  .middle {
    display: grid;
    justify-items: center;
    gap: 9px;
  }
  .who {
    display: flex;
    flex-wrap: wrap;
    justify-content: center;
    align-items: center;
    gap: 8px;
  }
  .mark {
    display: grid;
    place-items: center;
    width: 30px;
    height: 30px;
    border-radius: 50%;
    background: #fff;
  }
  .chips {
    padding: 3px 9px;
    border-radius: 20px;
    font-size: 13px;
    background: #0c3f28;
  }
  .dealer {
    display: grid;
    place-items: center;
    width: 22px;
    height: 22px;
    border-radius: 50%;
    font-size: 12px;
    font-weight: 750;
    color: #3b2a05;
    background: #f5cd7a;
  }
  .cards {
    display: flex;
    gap: 7px;
  }
  .bet {
    display: flex;
    align-items: center;
    gap: 8px;
    min-height: 24px;
    color: #fff;
    font-size: 14px;
  }
  .move {
    padding: 2px 10px;
    border-radius: 20px;
    font-weight: 600;
    color: #17324a;
    background: #fff;
  }
  .pot {
    color: #fff;
    font-size: 16px;
  }
  section,
  .failure {
    padding: 16px;
    min-width: 0;
  }
  section[data-testid='actions'] {
    display: grid;
    gap: 12px;
    align-content: start;
  }
  .status {
    min-height: 48px;
    font-weight: 570;
    color: var(--ink);
  }
  .status strong {
    display: block;
  }
  .moves,
  .sizes {
    display: grid;
    grid-auto-flow: column;
    grid-auto-columns: minmax(0, 1fr);
    gap: 8px;
  }
  .moves .button {
    min-height: 46px;
    padding-inline: 6px;
  }
  .sizes .button {
    padding-inline: 4px;
    font-size: 13px;
  }
  .sizes .button[aria-pressed='true'] {
    background: var(--tint);
    border-color: var(--accent);
    color: var(--accent);
  }
  .slider input {
    width: 100%;
    height: 28px;
    margin: 0;
    accent-color: var(--purple);
  }
  .reveal {
    display: flex;
    align-items: center;
    gap: 8px;
    font-size: 14px;
    cursor: pointer;
  }
  .reveal input {
    width: 17px;
    height: 17px;
    margin: 0;
    accent-color: var(--purple);
  }
  .clinched {
    padding: 10px 12px;
    border-radius: 9px;
    color: var(--text);
    background: var(--tint);
  }
  .failure {
    border-color: light-dark(#a32525, #e07070);
    display: grid;
    gap: 8px;
    justify-items: start;
    overflow-wrap: anywhere;
  }
  h2 {
    font-size: 18px;
    margin-bottom: 8px;
  }
  .log {
    height: 240px;
    overflow-y: auto;
    font-size: 13px;
  }
  .log ul {
    list-style: none;
    padding: 0;
  }
  .log li {
    padding: 4px 0;
    border-bottom: 1px solid var(--row);
  }
  @media (max-width: 860px) {
    .columns {
      grid-template-columns: minmax(0, 1fr);
    }
    .felt {
      --card: clamp(40px, 11.5vw, 56px);
      min-height: 0;
      padding: 12px;
      gap: 8px;
    }
    .felt .cards {
      gap: 5px;
    }
    .status {
      min-height: 0;
    }
  }
</style>
