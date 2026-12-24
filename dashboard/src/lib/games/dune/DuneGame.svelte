<script lang="ts">
  import { onMount } from 'svelte';
  import { RefreshCw } from '@lucide/svelte';
  import { ArenaBot } from '../../arena/arenaBot';
  import engineUrl from './dune_engine.wasm?url';
  import { botObservation, DuneEngine, type Catalog, type View } from './engine';
  import {
    ACCESS,
    cardText,
    describeAction,
    FACTIONS,
    parseAction,
    placementChoice,
    SCHEMES,
    spaceName,
    spaceText,
    themed
  } from './describe';

  const BOT_NAME = 'Mistral 5 Flash';
  const BOT_URL = '/play/bots/mistral/dune.wasm';
  const MOVE_TIME_MS = 200;

  const PHASES: Record<string, string> = {
    agent: 'send an agent, or reveal your hand',
    acquire: 'buy cards with your Authority',
    combat_intrigue: 'combat Schemes',
    conflict_reward: 'choose your conflict reward',
    combat_win_intrigue: 'victory Schemes',
    endgame_intrigue: 'endgame Schemes'
  };

  type Entry = { who: string; text: string };

  let engine: DuneEngine | undefined;
  let bot: ArenaBot | undefined;
  let run = 0; // bumped on every new game, so a stale bot loop stops

  let catalog = $state.raw<Catalog>();
  let view = $state.raw<View>();
  let seat = $state(0);
  let seed = $state(0);
  let status = $state<'loading' | 'ready' | 'thinking' | 'error'>('loading');
  let error = $state('');
  let log = $state.raw<Entry[]>([]);
  let cardChoice = $state('');

  const game = $derived(view?.observation);
  const myTurn = $derived(!!view && !view.terminal && view.current === seat && status === 'ready');
  const actions = $derived(
    view && myTurn
      ? view.legal.map((id, i) => ({
          id,
          name: view!.names[i],
          action: parseAction(view!.names[i])
        }))
      : []
  );
  // Card key -> space key -> the choices for that placement.
  const placements = $derived.by(() => {
    const cards = new Map<string, Map<string, { id: number; name: string; label: string }[]>>();
    for (const { id, name, action } of actions) {
      if (action.kind !== 'agent' || !catalog) continue;
      const spaces = cards.get(action.card) ?? new Map();
      cards.set(action.card, spaces);
      const choices = spaces.get(action.space) ?? [];
      spaces.set(action.space, choices);
      choices.push({ id, name, label: placementChoice(action, catalog) });
    }
    return cards;
  });
  const chosen = $derived(
    placements.has(cardChoice) ? cardChoice : (placements.keys().next().value ?? '')
  );
  const others = $derived(actions.filter((a) => a.action.kind !== 'agent'));
  const order = $derived([seat, 1 - seat, 2, 3]);
  // The engine never offers a free reserve pile for purchase.
  const forSale = $derived([
    ...(game?.imperiumRow ?? []),
    ...(game?.reserves ?? []).filter((r) => r.count && r.card.acquireCost).map((r) => r.card)
  ]);

  const who = (s: number) => (s === seat ? 'You' : s === 1 - seat ? BOT_NAME : `Engine ${s + 1}`);

  function withTimeout<T>(work: Promise<T>, ms: number): Promise<T> {
    return new Promise((resolve, reject) => {
      const timer = setTimeout(
        () => reject(new Error(`No answer within ${ms / 1000} seconds`)),
        ms
      );
      work.then(resolve, reject).finally(() => clearTimeout(timer));
    });
  }

  async function loadEngine() {
    const response = await fetch(engineUrl);
    if (!response.ok) throw new Error(`Game engine: HTTP ${response.status}`);
    return DuneEngine.load(await response.arrayBuffer());
  }

  function dropBot() {
    bot?.dispose();
    bot = undefined;
  }

  async function readyBot() {
    bot ??= new ArenaBot(BOT_URL, MOVE_TIME_MS);
    await withTimeout(bot.newGame(), 30_000);
  }

  function fail(cause: unknown) {
    error = cause instanceof Error ? cause.message : String(cause);
    status = 'error';
    dropBot();
  }

  function apply(action: number, name: string, mine: boolean) {
    const before = view!.observation;
    const entry = {
      who: mine ? 'You' : BOT_NAME,
      text: describeAction(name, catalog!, before.conflict?.key)
    };
    engine!.apply(action);
    view = engine!.view(seat);
    const after = view.observation;
    const entries = [entry];
    if (after.round !== before.round) {
      const scores = order.map((s) => `${who(s)} ${after.players[s].vp}`).join(', ');
      entries.unshift({ who: `Round ${after.round}`, text: `Renown: ${scores}` });
    }
    log = [...entries, ...log];
  }

  async function botTurns(id: number) {
    while (id === run && view && !view.terminal && view.current !== null && view.current !== seat) {
      status = 'thinking';
      const viewSeed = crypto.getRandomValues(new BigUint64Array(1))[0];
      const observation = botObservation(engine!, viewSeed);
      const action = await withTimeout(bot!.decide(observation), 10_000);
      if (id !== run) return;
      apply(action, observation.names[observation.legal.indexOf(action)], false);
      await new Promise((resolve) => setTimeout(resolve, 300));
    }
    if (id === run) status = 'ready';
  }

  async function start() {
    const id = ++run;
    status = 'loading';
    error = '';
    view = undefined;
    log = [];
    dropBot();
    try {
      engine ??= await loadEngine();
      await readyBot();
      if (id !== run) return;
      const next = crypto.getRandomValues(new Uint32Array(1))[0];
      await engine.newGame(next);
      if (id !== run) return;
      seed = next;
      catalog ??= engine.catalog();
      view = engine.view(seat);
      await botTurns(id);
    } catch (cause) {
      if (id === run) fail(cause);
    }
  }

  async function retry() {
    if (!view) return start();
    const id = run;
    status = 'loading';
    error = '';
    try {
      await readyBot();
      await botTurns(id);
    } catch (cause) {
      if (id === run) fail(cause);
    }
  }

  async function play(action: number, name: string) {
    if (!myTurn) return;
    const id = run;
    try {
      apply(action, name, true);
      await botTurns(id);
    } catch (cause) {
      if (id === run) fail(cause);
    }
  }

  function sit(next: number) {
    if (next === seat) return;
    seat = next;
    start();
  }

  const result = $derived.by(() => {
    if (!view?.terminal || !game) return '';
    const mine = game.players[seat].vp;
    const theirs = game.players[1 - seat].vp;
    const verdict = mine > theirs ? 'You win' : mine < theirs ? `${BOT_NAME} wins` : 'Draw';
    const winner = view.winners[0];
    const table = winner > 1 ? ` Table winner: ${who(winner)}.` : '';
    return `Game over. ${verdict}, ${mine} to ${theirs} Renown.${table}`;
  });

  onMount(() => {
    start();
    return () => {
      run++;
      dropBot();
    };
  });
</script>

<div class="game">
  <div class="between controls">
    <div class="row seats">
      <b>Your seat</b>
      <div class="segmented" role="group" aria-label="Your seat">
        <button type="button" aria-pressed={seat === 0} onclick={() => sit(0)}>Seat 1</button>
        <button type="button" aria-pressed={seat === 1} onclick={() => sit(1)}>Seat 2</button>
      </div>
    </div>
    <div class="row">
      {#if view}<span class="hint">Deal {seed}</span>{/if}
      <button class="button" type="button" onclick={start}><RefreshCw size={16} />New game</button>
    </div>
  </div>

  <div class="panel status" role="status" data-status={view?.terminal ? 'over' : status}>
    {#if status === 'error'}
      <b>Stopped</b>
    {:else if status === 'loading'}
      <b>Loading {BOT_NAME}…</b>
    {:else if result}
      <b>{result}</b>
    {:else if game}
      <b>
        Round {game.round} of 10 · {myTurn
          ? `Your turn: ${PHASES[game.phase] ?? 'choose an action'}`
          : `${BOT_NAME} is thinking…`}
      </b>
      <span class="hint">{who(game.firstPlayer)} started this round.</span>
    {/if}
  </div>

  {#if status === 'error'}
    <div class="panel failure" role="alert">
      <p><b>{BOT_NAME} or the game engine is unavailable.</b> {error}</p>
      <p class="hint">No other opponent is substituted.</p>
      <button class="button primary" type="button" onclick={retry}>Try again</button>
    </div>
  {/if}

  {#if game && catalog}
    <div class="columns">
      <div class="column">
        <section class="panel" aria-labelledby="dune-actions" data-testid="actions">
          <h2 id="dune-actions">Your actions</h2>
          {#if game.snooperTopCard}
            <p class="hint">Top card of your deck: {game.snooperTopCard.name}</p>
          {/if}
          {#if placements.size}
            <p class="hint">Choose a card to play, then a board space.</p>
            <div class="choices" role="group" aria-label="Card to play">
              {#each placements.keys() as key (key)}
                <button
                  type="button"
                  class="button chip"
                  aria-pressed={key === chosen}
                  onclick={() => (cardChoice = key)}
                >
                  {catalog.cards[key]?.name}
                </button>
              {/each}
            </div>
            <ul class="spaces">
              {#each placements.get(chosen) ?? [] as [space, choices] (space)}
                {@const info = game.boardSpaces.find((s) => s.key === space)}
                <li>
                  <div>
                    <b>{spaceName(catalog, space)}</b>
                    {#if info}<span class="hint">{spaceText(info)}</span>{/if}
                  </div>
                  <div class="choices">
                    {#each choices as choice (choice.id)}
                      <button
                        type="button"
                        class="button small"
                        data-action
                        aria-label="{spaceName(catalog, space)}: {choice.label}"
                        onclick={() => play(choice.id, choice.name)}
                      >
                        {choice.label}
                      </button>
                    {/each}
                  </div>
                </li>
              {/each}
            </ul>
          {/if}
          {#if others.length}
            <div class="choices other">
              {#each others as option (option.id)}
                <button
                  type="button"
                  class="button"
                  data-action
                  onclick={() => play(option.id, option.name)}
                >
                  {describeAction(option.name, catalog, game.conflict?.key)}
                </button>
              {/each}
            </div>
          {:else if !actions.length}
            <p class="hint">{view?.terminal ? 'The game is over.' : 'Waiting.'}</p>
          {/if}
        </section>

        <section class="panel" aria-labelledby="dune-hand">
          <h2 id="dune-hand">Your hand</h2>
          <ul class="cards">
            {#each game.players[seat].cards.hand ?? [] as card, i (i)}
              {@const text = cardText(card)}
              <li>
                <b>{card.name}</b>
                <span>Access: {text.access}</span>
                {#if text.agent}<span>Agent: {text.agent}</span>{/if}
                <span>Reveal: {text.reveal || 'nothing'}</span>
              </li>
            {:else}
              <li class="hint">No cards in hand.</li>
            {/each}
          </ul>
          <h3>Your Schemes</h3>
          <ul class="cards">
            {#each game.players[seat].cards.intrigue ?? [] as card, i (i)}
              <li>
                <b>{SCHEMES[card.key]?.name ?? 'Scheme'}</b>
                <span>{SCHEMES[card.key]?.text}</span>
              </li>
            {:else}
              <li class="hint">None.</li>
            {/each}
          </ul>
          {#if game.players[seat].leader}
            {@const leader = catalog.leaders[game.players[seat].leader!]}
            <p class="hint">
              <b>{leader.name}.</b>
              {themed(leader.passive.text)} Office Seal: {themed(leader.signet.text)}
            </p>
          {/if}
        </section>
      </div>

      <div class="column">
        <section class="panel" aria-labelledby="dune-conflict">
          <h2 id="dune-conflict">Conflict: {game.conflict?.name ?? 'none'}</h2>
          <ol>
            {#each game.conflict?.rewards ?? [] as reward (reward.rank)}
              <li>{reward.text}</li>
            {/each}
          </ol>
          <p class="hint">
            Strength is 2 for each Cohort in the conflict plus 1 for each Force; with no Cohort
            there it is 0. Tied players drop one place.
          </p>
        </section>

        <section class="panel" aria-labelledby="dune-players">
          <h2 id="dune-players">Players</h2>
          <!-- svelte-ignore a11y_no_noninteractive_tabindex -->
          <div class="table-scroll" role="region" aria-label="Player resources" tabindex="0">
            <table>
              <thead>
                <tr>
                  <th scope="col"><span class="screen-reader">Value</span></th>
                  {#each order as s (s)}<th scope="col">{who(s)}</th>{/each}
                </tr>
              </thead>
              <tbody>
                <tr>
                  <th scope="row">Leader</th>
                  {#each order as s (s)}
                    <td>{catalog.leaders[game.players[s].leader ?? '']?.name ?? ''}</td>
                  {/each}
                </tr>
                <tr>
                  <th scope="row">Renown</th>
                  {#each order as s (s)}<td><b>{game.players[s].vp}</b></td>{/each}
                </tr>
                {#each [['Crowns', 'solari'], ['Emberstone', 'spice'], ['Condensate', 'water']] as const as [title, key] (key)}
                  <tr>
                    <th scope="row">{title}</th>
                    {#each order as s (s)}<td>{game.players[s].resources[key]}</td>{/each}
                  </tr>
                {/each}
                {#each Object.entries(FACTIONS) as [key, title] (key)}
                  <tr>
                    <th scope="row">{title}</th>
                    {#each order as s (s)}
                      <td>
                        {game.players[s].influence[key] ?? 0}{game.players[s].alliances[key]
                          ? ' (alliance)'
                          : ''}
                      </td>
                    {/each}
                  </tr>
                {/each}
                {#each [['Cohorts in garrison', 'garrison'], ['Cohorts in conflict', 'conflict'], ['Strength', 'strength']] as const as [title, key] (key)}
                  <tr>
                    <th scope="row">{title}</th>
                    {#each order as s (s)}<td>{game.players[s].troops[key]}</td>{/each}
                  </tr>
                {/each}
                <tr>
                  <th scope="row">Force revealed</th>
                  {#each order as s (s)}<td>{game.players[s].reveal.swords}</td>{/each}
                </tr>
                <tr>
                  <th scope="row">Agents used</th>
                  {#each order as s (s)}
                    <td>{game.players[s].agents.placed} of {game.players[s].agents.max}</td>
                  {/each}
                </tr>
                <tr>
                  <th scope="row">Hand / deck / discard</th>
                  {#each order as s (s)}
                    {@const cards = game.players[s].cards}
                    <td>{cards.handCount} / {cards.deckCount} / {cards.discardCount}</td>
                  {/each}
                </tr>
                <tr>
                  <th scope="row">Schemes held</th>
                  {#each order as s (s)}<td>{game.players[s].cards.intrigueCount}</td>{/each}
                </tr>
              </tbody>
            </table>
          </div>
          {#if game.players[seat].reveal.done}
            <p class="hint">Authority left: {game.players[seat].reveal.remainingPersuasion}</p>
          {/if}
        </section>

        <section class="panel" aria-labelledby="dune-log">
          <h2 id="dune-log">Moves</h2>
          <!-- svelte-ignore a11y_no_noninteractive_tabindex -->
          <div class="log" role="region" aria-label="Move log, newest first" tabindex="0">
            <ul>
              {#each log as entry, i (log.length - i)}
                <li data-who={entry.who}><b>{entry.who}:</b> {entry.text}</li>
              {:else}
                <li class="hint">No moves yet.</li>
              {/each}
            </ul>
          </div>
          <p class="hint">
            Engine 3 and 4 are the benchmark's built-in players. Their turns resolve automatically.
          </p>
        </section>
      </div>
    </div>

    <section class="panel" aria-labelledby="dune-board">
      <h2 id="dune-board">Board</h2>
      <ul class="board">
        {#each game.boardSpaces as space (space.key)}
          <li class:taken={space.occupiedBy.length > 0}>
            <b>{space.name}</b>
            <span class="hint">{ACCESS[space.icon] ?? ''} access. {spaceText(space)}</span>
            {#if space.occupiedBy.length}
              <span>Agent: {space.occupiedBy.map(who).join(', ')}</span>
            {/if}
          </li>
        {/each}
      </ul>
    </section>

    <section class="panel" aria-labelledby="dune-row">
      <h2 id="dune-row">Concord Row</h2>
      <ul class="cards">
        {#each forSale as card, i (i)}
          {@const text = cardText(card)}
          <li>
            <b>{card.name}</b>
            <span>Costs {card.acquireCost} Authority</span>
            <span>Access: {text.access}</span>
            {#if text.agent}<span>Agent: {text.agent}</span>{/if}
            <span>Reveal: {text.reveal || 'nothing'}</span>
          </li>
        {/each}
      </ul>
    </section>
  {/if}
</div>

<style>
  .game,
  .column {
    display: grid;
    gap: 14px;
    align-content: start;
    min-width: 0;
  }
  .columns {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 14px;
  }
  .controls,
  .seats,
  .choices {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
    align-items: center;
  }
  section,
  .status,
  .failure {
    padding: 16px;
    min-width: 0;
  }
  .status {
    display: flex;
    flex-wrap: wrap;
    gap: 4px 12px;
    align-items: baseline;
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
  h3 {
    font-size: 15px;
    margin: 12px 0 6px;
  }
  ul {
    list-style: none;
    padding: 0;
  }
  ol {
    padding-left: 20px;
  }
  .hint {
    display: block;
    color: var(--subtle);
    font-size: 13px;
  }
  section > .hint {
    margin-top: 8px;
  }
  .chip[aria-pressed='true'] {
    background: var(--tint);
    border-color: var(--accent);
    color: var(--accent);
  }
  .choices .button {
    white-space: normal;
    text-align: left;
    max-width: 100%;
    height: auto;
    padding-block: 6px;
  }
  .small {
    font-size: 13px;
  }
  .spaces li {
    display: grid;
    gap: 6px;
    border-top: 1px solid var(--line);
    padding: 8px 0;
    margin-top: 8px;
  }
  .other {
    margin-top: 10px;
  }
  .cards,
  .board {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(min(100%, 170px), 1fr));
    gap: 8px;
  }
  .cards li,
  .board li {
    border: 1px solid var(--line);
    border-radius: 10px;
    padding: 8px 10px;
    font-size: 13px;
  }
  .cards span,
  .board span {
    display: block;
  }
  .board li.taken {
    background: var(--tint);
    border-color: var(--accent);
  }
  .board li.taken .hint {
    color: var(--text);
  }
  table {
    font-size: 13px;
    width: 100%;
  }
  th,
  td {
    padding: 4px 8px;
  }
  .log {
    max-height: 320px;
    overflow-y: auto;
    font-size: 13px;
  }
  .log li {
    padding: 3px 0;
    border-bottom: 1px solid var(--row);
  }
  @media (max-width: 900px) {
    .columns {
      grid-template-columns: minmax(0, 1fr);
    }
  }
</style>
