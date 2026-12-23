<script lang="ts">
  import { onDestroy, onMount } from 'svelte';
  import { dev } from '$app/env';
  import { ensureWasm, type BotKind } from '#lib/games/harmonies/engine.js';
  import { GameSession } from '#lib/games/harmonies/game/session.svelte.js';
  import { WasmBotClient } from '#lib/games/harmonies/game/wasm-bot.js';
  import { HarmoniesArenaBot } from '#lib/games/harmonies/game/arena-bot.js';
  import { GAME, playerName, playerColor } from '#lib/games/harmonies/game/theme.js';
  import GameOver from '#lib/games/harmonies/components/GameOver.svelte';
  import GameTable from '#lib/games/harmonies/components/GameTable.svelte';
  import HandOff from '#lib/games/harmonies/components/HandOff.svelte';
  import RulesCard from '#lib/games/harmonies/components/RulesCard.svelte';
  import TokenChip from '#lib/games/harmonies/components/TokenChip.svelte';
  import Coach from '#lib/games/harmonies/tutorial/Coach.svelte';
  import { Guide, loadProgress } from '#lib/games/harmonies/tutorial/guide.svelte.js';
  import { CHAPTERS } from '#lib/games/harmonies/tutorial/script.js';

  const chapters = CHAPTERS;

  const SAVE_KEY = 'harmonies.game';
  const RIVALS_KEY = 'harmonies.rivals';
  const BOT_KEY = 'harmonies.bot';
  const SEAT_KEY = 'harmonies.seat';
  const TUTORIAL_KEY = 'harmonies.tutorial';
  const HOTSEAT_SAVE_KEY = 'harmonies.hotseat.game';
  const HOTSEAT_NAMES_KEY = 'harmonies.hotseat.names';
  const HOTSEAT_COUNT_KEY = 'harmonies.hotseat.count';

  /** Submitted benchmark bots, shipped with the site and played through the arena ABI. */
  const ARENA_BOTS = { 'mistral-5-flash': '/play/bots/mistral/harmonies.wasm' } as const;
  type ArenaBotKind = keyof typeof ARENA_BOTS;
  const isArena = (kind: string): kind is ArenaBotKind => Object.hasOwn(ARENA_BOTS, kind);

  type BotChoice = BotKind | 'gemini_helium' | 'mistral' | 'deepseek' | ArenaBotKind;
  type WasmBotKind = 'gemini_helium' | 'mistral' | 'deepseek';
  const WASM_BOTS: WasmBotKind[] = ['gemini_helium', 'mistral', 'deepseek'];
  const BOT_LABELS: Record<BotChoice, string> = {
    'mistral-5-flash': 'Mistral 5 Flash',
    gemini_helium: 'Gemini Helium',
    mistral: 'Mistral Large 4',
    deepseek: 'DeepSeek V4.1 Flash',
    smart: 'Smart',
    mcts: 'MCTS',
    greedy: 'Greedy',
    random: 'Random'
  };
  const BOT_ALIASES: Record<string, BotChoice> = {
    helium: 'gemini_helium',
    helium_v5: 'gemini_helium',
    'mistral-large-4-vibe': 'mistral',
    'deepseek-v4-1-flash-vibe': 'deepseek'
  };

  let screen = $state<'home' | 'game' | 'tutorial'>('home');
  let session = $state<GameSession | null>(null);
  let guide = $state<Guide | null>(null);
  let ready = $state(false);
  let saved = $state<string | null>(null);
  let hotseatSaved = $state<string | null>(null);
  let rivalsCount = $state<1 | 2 | 3>(1);
  let seat = $state<0 | 1>(0);
  let hotseatCount = $state<2 | 3 | 4>(2);
  let hotseatNames = $state<string[]>(['Player 1', 'Player 2', 'Player 3', 'Player 4']);
  let progress = $state({ chapter: 0, done: false });
  let showRules = $state(false);
  let overDismissed = $state(false);
  let botKind = $state<BotChoice>('smart');
  let botUrls = $state<Partial<Record<WasmBotKind, string>>>({});
  let unavailableBot = $state(false);
  let wasmBot: WasmBotClient | null = null;
  let arenaBot: HarmoniesArenaBot | null = null;
  let loadingBot = $state(false);
  let loadError = $state<string | null>(null);

  const isWasmBot = $derived(WASM_BOTS.includes(botKind as WasmBotKind));
  const wasmBotAvailable = $derived(isWasmBot && !!botUrls[botKind as WasmBotKind]);
  const botLabel = $derived(BOT_LABELS[botKind]);
  const isArenaBot = $derived(isArena(botKind));
  /** Benchmark bots, of either kind, only play the 2-player game. */
  const twoPlayerBot = $derived(isWasmBot || isArenaBot);

  const rivalsDescription = $derived.by(() => {
    if (isArenaBot) {
      return `You against ${botLabel}, its WebAssembly bot from the benchmark (2-player Side A).`;
    }
    if (botKind === 'gemini_helium') {
      return 'You against Gemini Helium (Dual-Tower ResMLP + multi-ply search, 2-player Side A).';
    }
    if (botKind === 'mistral') {
      return 'You against Mistral Large 4 (512-iter browser search port, 2-player Side A).';
    }
    if (botKind === 'deepseek') {
      return 'You against DeepSeek V4.1 Flash (512-iter browser search port, 2-player Side A).';
    }
    if (rivalsCount === 1) {
      return `You against the ${GAME.opponent.toLowerCase()}, on the river side of the board.`;
    }
    return `You against ${rivalsCount} rivals, on the river side of the board.`;
  });

  const store = {
    get: (key: string) => {
      try {
        return localStorage.getItem(key);
      } catch {
        return null;
      }
    },
    set: (key: string, value: string | null) => {
      try {
        if (value === null) localStorage.removeItem(key);
        else localStorage.setItem(key, value);
      } catch {
        // Private browsing: the game just is not saved.
      }
    }
  };

  onMount(async () => {
    await ensureWasm();
    saved = store.get(SAVE_KEY);
    hotseatSaved = store.get(HOTSEAT_SAVE_KEY);
    const storedRivals = store.get(RIVALS_KEY);
    if (storedRivals === '2' || storedRivals === '3') {
      rivalsCount = Number(storedRivals) as 2 | 3;
    } else {
      rivalsCount = 1;
    }
    const storedSeat = store.get(SEAT_KEY);
    seat = storedSeat === '1' ? 1 : 0;
    const storedBot = store.get(BOT_KEY);
    if (dev) {
      // Probe all local Wasm bots. Keep every /_local/ fetch inside this
      // block so Vite dead-code eliminates them from the public bundle.
      const probes: [WasmBotKind, string[]][] = [
        ['gemini_helium', ['/_local/bots/gemini_helium.wasm', '/_local/bots/helium_v5.wasm']],
        ['mistral', ['/_local/bots/mistral.wasm']],
        ['deepseek', ['/_local/bots/deepseek.wasm']]
      ];
      await Promise.all(
        probes.map(async ([key, urls]) => {
          for (const url of urls) {
            try {
              const res = await fetch(url, { method: 'HEAD', cache: 'no-store' });
              if (res.status === 200 && res.headers.get('X-Bot-Local') === 'available') {
                botUrls[key] = url;
                break;
              }
            } catch {
              // Try next candidate URL.
            }
          }
        })
      );
    }
    // Migrate legacy stored preferences.
    const effectiveBot = storedBot ? (BOT_ALIASES[storedBot] ?? storedBot) : null;
    if (storedBot && BOT_ALIASES[storedBot]) {
      store.set(BOT_KEY, BOT_ALIASES[storedBot]);
    }
    if (
      effectiveBot === 'smart' ||
      effectiveBot === 'mcts' ||
      effectiveBot === 'greedy' ||
      (effectiveBot && isArena(effectiveBot)) ||
      (effectiveBot &&
        WASM_BOTS.includes(effectiveBot as WasmBotKind) &&
        botUrls[effectiveBot as WasmBotKind])
    ) {
      botKind = effectiveBot as BotChoice;
      if (isArena(botKind) || WASM_BOTS.includes(botKind as WasmBotKind)) rivalsCount = 1;
    }
    const storedHotseatCount = store.get(HOTSEAT_COUNT_KEY);
    if (storedHotseatCount === '2' || storedHotseatCount === '3' || storedHotseatCount === '4') {
      hotseatCount = Number(storedHotseatCount) as 2 | 3 | 4;
    } else {
      hotseatCount = 2;
    }
    const storedHotseatNames = store.get(HOTSEAT_NAMES_KEY);
    if (storedHotseatNames) {
      try {
        const parsed = JSON.parse(storedHotseatNames);
        if (Array.isArray(parsed)) {
          hotseatNames = [
            typeof parsed[0] === 'string' && parsed[0].trim() ? parsed[0] : 'Player 1',
            typeof parsed[1] === 'string' && parsed[1].trim() ? parsed[1] : 'Player 2',
            typeof parsed[2] === 'string' && parsed[2].trim() ? parsed[2] : 'Player 3',
            typeof parsed[3] === 'string' && parsed[3].trim() ? parsed[3] : 'Player 4'
          ];
        }
      } catch {}
    }
    progress = loadProgress(TUTORIAL_KEY);
    ready = true;

    // URL query params: ?bot= ?seat= ?mode=tutorial ?autostart=1
    const params = new URLSearchParams(window.location.search);
    const urlBot = params.get('bot');
    if (urlBot) {
      const resolved = BOT_ALIASES[urlBot] ?? urlBot;
      const isBuiltin = resolved === 'smart' || resolved === 'mcts' || resolved === 'greedy';
      const isWasm = WASM_BOTS.includes(resolved as WasmBotKind);
      if (isBuiltin || isArena(resolved) || (isWasm && botUrls[resolved as WasmBotKind])) {
        unavailableBot = false;
        botKind = resolved as BotChoice;
        if (isWasm || isArena(resolved)) rivalsCount = 1;
        store.set(BOT_KEY, resolved);
      } else {
        unavailableBot = true;
      }
    }
    const urlSeat = params.get('seat');
    if (urlSeat === '2') {
      seat = 1;
      store.set(SEAT_KEY, '1');
    } else if (urlSeat === '1') {
      seat = 0;
      store.set(SEAT_KEY, '0');
    }
    if (params.get('mode') === 'tutorial') {
      void learn(0);
      return;
    }
    if (params.get('autostart') === '1') {
      const requested = urlBot ? (BOT_ALIASES[urlBot] ?? urlBot) : null;
      const ok = requested
        ? requested === 'smart' ||
          requested === 'mcts' ||
          requested === 'greedy' ||
          isArena(requested) ||
          (WASM_BOTS.includes(requested as WasmBotKind) && !!botUrls[requested as WasmBotKind])
        : true;
      if (ok) void play(false);
    }
  });

  onDestroy(() => leave());

  function setRivals(n: 1 | 2 | 3) {
    rivalsCount = n;
    store.set(RIVALS_KEY, String(n));
  }

  function setSeat(s: 0 | 1) {
    seat = s;
    store.set(SEAT_KEY, String(s));
  }

  function setBot(kind: BotChoice) {
    unavailableBot = false;
    loadError = null;
    botKind = kind;
    if (isArena(kind) || WASM_BOTS.includes(kind as WasmBotKind)) rivalsCount = 1;
    store.set(BOT_KEY, kind);
  }

  function setHotseatCount(n: 2 | 3 | 4) {
    hotseatCount = n;
    store.set(HOTSEAT_COUNT_KEY, String(n));
  }

  function updateHotseatName(i: number, val: string) {
    hotseatNames[i] = val;
    store.set(HOTSEAT_NAMES_KEY, JSON.stringify(hotseatNames));
  }

  function leave() {
    guide?.destroy();
    guide = null;
    session?.dispose();
    session = null;
    wasmBot?.dispose();
    wasmBot = null;
    arenaBot?.dispose();
    arenaBot = null;
    loadingBot = false;
    loadError = null;
  }

  function home() {
    leave();
    progress = loadProgress(TUTORIAL_KEY);
    saved = store.get(SAVE_KEY);
    hotseatSaved = store.get(HOTSEAT_SAVE_KEY);
    showRules = false;
    screen = 'home';
  }

  function restartGame() {
    if (session?.hotseat) {
      const names = session.names ?? [];
      void playHotseat(false, names);
    } else {
      void play(false);
    }
  }

  async function playHotseat(resume = false, initialNames?: string[]) {
    leave();
    unavailableBot = false;
    overDismissed = false;
    let namesToUse: string[] = [];
    if (initialNames && initialNames.length >= 2) {
      namesToUse = initialNames;
    } else {
      for (let i = 0; i < hotseatCount; i++) {
        const trimmed = (hotseatNames[i] ?? '').trim();
        namesToUse.push(trimmed || `Player ${i + 1}`);
      }
    }

    let savedData: { snapshot: string; names?: string[] } | null = null;
    if (resume && hotseatSaved) {
      try {
        savedData = JSON.parse(hotseatSaved);
      } catch {
        store.set(HOTSEAT_SAVE_KEY, null);
        hotseatSaved = null;
      }
    }

    if (savedData?.names && savedData.names.length >= 2) {
      namesToUse = savedData.names;
    }

    const count = (savedData?.names?.length ?? namesToUse.length) as 2 | 3 | 4;
    const rivals = (count - 1) as 1 | 2 | 3;

    const game = await GameSession.create({
      rivals,
      side: 0,
      hotseat: true,
      names: namesToUse
    });

    game.onSave = (snapshot: string) => {
      if (game.view.gameOver) {
        store.set(HOTSEAT_SAVE_KEY, null);
        hotseatSaved = null;
      } else {
        const data = JSON.stringify({ snapshot, names: game.names });
        store.set(HOTSEAT_SAVE_KEY, data);
        hotseatSaved = data;
      }
    };

    if (resume && savedData?.snapshot) {
      try {
        game.resume(savedData.snapshot);
      } catch {
        store.set(HOTSEAT_SAVE_KEY, null);
        hotseatSaved = null;
      }
    }

    session = game;
    screen = 'game';
  }

  async function play(resume = false) {
    leave();
    unavailableBot = false;
    overDismissed = false;
    const useWasm = isWasmBot && wasmBotAvailable;
    const wasmUrl = useWasm ? botUrls[botKind as WasmBotKind]! : null;
    // The bot loads before the game starts. If it cannot, no game: never another opponent instead.
    let arena: HarmoniesArenaBot | null = null;
    if (isArena(botKind)) {
      const label = botLabel;
      arena = arenaBot = new HarmoniesArenaBot(ARENA_BOTS[botKind]);
      loadingBot = true;
      try {
        await arena.load();
      } catch (error) {
        if (arenaBot !== arena) return;
        leave();
        screen = 'home';
        const reason = error instanceof Error ? error.message : String(error);
        loadError = `${label} is not available, so no game was started. ${reason}`;
        return;
      }
      // The player went elsewhere while it was loading.
      if (arenaBot !== arena) return;
      loadingBot = false;
    }
    const customBot = useWasm || !!arena;
    const rivals = customBot ? 1 : rivalsCount;
    const humanSeat = rivals === 1 ? seat : 0;
    const game = await GameSession.create({
      rivals: rivals as 1 | 2 | 3,
      side: 0,
      bot: customBot ? 'smart' : (botKind as BotKind),
      human: humanSeat,
      names:
        customBot && rivals === 1
          ? humanSeat === 0
            ? [GAME.you, botLabel]
            : [botLabel, GAME.you]
          : undefined
    });
    if (useWasm && wasmUrl) {
      const client = new WasmBotClient(wasmUrl);
      wasmBot = client;
      game.customBot = async (_view, _legal, snapshot) => client.decide(snapshot);
    }
    if (arena) {
      const opponent = arena;
      game.customBot = async (_view, _legal, snapshot) => opponent.decide(snapshot);
    }
    // Games against a submitted bot are not saved: its memory of the game could not be restored, and a
    // saved game would later continue against another opponent.
    if (!arena) {
      game.onSave = (snapshot: string) => store.set(SAVE_KEY, game.view.gameOver ? null : snapshot);
    }
    // Never resume an old saved game when starting a benchmark Wasm bot.
    if (resume && saved && !customBot) {
      try {
        game.resume(saved);
        const savedRivals = (game.view.numPlayers - 1) as 1 | 2 | 3;
        if (savedRivals >= 1 && savedRivals <= 3) {
          rivalsCount = savedRivals;
          store.set(RIVALS_KEY, String(savedRivals));
        }
      } catch {
        store.set(SAVE_KEY, null);
      }
    }
    session = game;
    screen = 'game';
    // When the human goes second, the bot moves first.
    if (!game.myTurn && game.autoBot) {
      void game.runBot();
    }
  }

  async function learn(chapter = 0) {
    leave();
    const game = await GameSession.create({
      seed: 1,
      side: 0
    });
    const coach = new Guide(game, 0, undefined, TUTORIAL_KEY);
    if (chapter > 0) coach.gotoChapter(chapter);
    session = game;
    guide = coach;
    screen = 'tutorial';
  }
</script>

{#if screen === 'home' || !session}
  <main class="home">
    <div class="stacks" aria-hidden="true">
      <TokenChip layers={['Blue']} size={46} />
      <TokenChip layers={['Brown', 'Green']} size={46} />
      <TokenChip layers={['Grey', 'Grey', 'Grey']} cube size={46} />
      <TokenChip layers={['Brown', 'Brown', 'Green']} size={46} />
      <TokenChip layers={['Grey', 'Red']} size={46} />
      <TokenChip layers={['Yellow']} cube size={46} />
    </div>
    <h1>{GAME.title}</h1>
    <p class="tagline">{GAME.tagline}</p>

    {#if loadError}
      <p class="unavailable" role="alert">{loadError}</p>
    {/if}

    {#if unavailableBot}
      <p class="unavailable" role="alert">
        The requested bot isn’t included in this build. No game was started automatically. Choose
        Smart, MCTS, Greedy or another listed opponent.
      </p>
    {/if}

    <div class="choices">
      <button class="choice" class:main={!progress.done} disabled={!ready} onclick={() => learn()}>
        <span class="brush">Learn to play</span>
        <span class="what">A guided game, one rule at a time. About 5 minutes.</span>
      </button>
      <div class="choice-col">
        <button
          class="choice"
          class:main={progress.done}
          disabled={!ready || loadingBot}
          onclick={() => play(!!saved && !isArenaBot)}
        >
          <span class="brush bark">
            {saved && !isArenaBot ? 'Continue your game' : 'Play a game'}
          </span>
          <span class="what">{loadingBot ? `Loading ${botLabel}…` : rivalsDescription}</span>
        </button>
        <div class="rivals-control" role="group" aria-label="Rivals">
          <span class="rivals-label">Rivals:</span>
          <div class="segmented">
            {#each [1, 2, 3] as const as n (n)}
              <button
                type="button"
                class="seg-btn"
                class:active={rivalsCount === n}
                disabled={twoPlayerBot && n > 1}
                onclick={() => setRivals(n)}
                aria-pressed={rivalsCount === n}
              >
                {n}
              </button>
            {/each}
          </div>
          {#if twoPlayerBot}
            <span class="rivals-note">Benchmark bots are 2-player.</span>
          {/if}
        </div>
        <div class="rivals-control" role="group" aria-label="Bot strength">
          <span class="rivals-label">Bot:</span>
          <div class="segmented bots">
            {#each Object.keys(ARENA_BOTS) as ArenaBotKind[] as kind (kind)}
              <button
                type="button"
                class="seg-btn"
                class:active={botKind === kind}
                onclick={() => setBot(kind)}
                aria-pressed={botKind === kind}
              >
                {BOT_LABELS[kind]}
              </button>
            {/each}
            {#each WASM_BOTS as kind (kind)}
              {#if botUrls[kind]}
                <button
                  type="button"
                  class="seg-btn"
                  class:active={botKind === kind}
                  onclick={() => setBot(kind)}
                  aria-pressed={botKind === kind}
                >
                  {BOT_LABELS[kind]}
                </button>
              {/if}
            {/each}
            {#each [['smart', 'Smart'], ['mcts', 'MCTS'], ['greedy', 'Greedy']] as const as [kind, label] (kind)}
              <button
                type="button"
                class="seg-btn"
                class:active={botKind === kind}
                onclick={() => setBot(kind)}
                aria-pressed={botKind === kind}
              >
                {label}
              </button>
            {/each}
          </div>
        </div>
        {#if rivalsCount === 1}
          <div class="rivals-control" role="group" aria-label="Your seat">
            <span class="rivals-label">Your seat:</span>
            <div class="segmented">
              <button
                type="button"
                class="seg-btn"
                class:active={seat === 0}
                onclick={() => setSeat(0)}
                aria-pressed={seat === 0}
              >
                Go first
              </button>
              <button
                type="button"
                class="seg-btn"
                class:active={seat === 1}
                onclick={() => setSeat(1)}
                aria-pressed={seat === 1}
              >
                Go second
              </button>
            </div>
          </div>
        {/if}
      </div>
      <div class="choice-col hotseat-col">
        <div class="choice hotseat-card">
          <div class="hotseat-header">
            <span class="brush bark">Pass &amp; play</span>
            <span class="what">2–4 players take turns on one device. No bots.</span>
          </div>

          {#if hotseatSaved}
            <button
              type="button"
              class="btn primary hotseat-resume-btn"
              disabled={!ready}
              onclick={() => playHotseat(true)}
            >
              Resume pass &amp; play
            </button>
          {/if}

          <div class="hotseat-control" role="group" aria-label="Players count">
            <span class="control-label">Players:</span>
            <div class="segmented">
              {#each [2, 3, 4] as const as n (n)}
                <button
                  type="button"
                  class="seg-btn"
                  class:active={hotseatCount === n}
                  onclick={() => setHotseatCount(n)}
                  aria-pressed={hotseatCount === n}
                >
                  {n}
                </button>
              {/each}
            </div>
          </div>

          <div class="hotseat-names" aria-label="Player names">
            {#each Array.from({ length: hotseatCount }, (_, i) => i) as i (i)}
              <div class="name-row">
                <span
                  class="dot-small"
                  style="background-color: {playerColor(i, hotseatCount, null)}"
                ></span>
                <input
                  type="text"
                  class="name-input"
                  maxlength="16"
                  placeholder="Player {i + 1}"
                  value={hotseatNames[i]}
                  oninput={(e) => updateHotseatName(i, (e.target as HTMLInputElement).value)}
                />
              </div>
            {/each}
          </div>

          <button
            type="button"
            class="hotseat-start-btn btn"
            class:primary={!hotseatSaved}
            disabled={!ready}
            onclick={() => playHotseat(false)}
          >
            {hotseatSaved ? 'Start new game' : 'Start'}
          </button>
        </div>
      </div>
    </div>

    <div class="more">
      {#if saved}
        <button class="link" onclick={() => play(false)}>Start a new game</button>
      {/if}
      <button class="link" onclick={() => (showRules = true)}>Rules reminder</button>
      <a href="/play/harmonies/strategy" class="link">Strategy guide</a>
      <a href="/games/rs_harmonies" class="link">Benchmark results</a>
      <a href="/play" class="link">All games</a>
    </div>

    {#if progress.chapter > 0}
      <div class="chapters">
        <span class="note">Jump to a lesson:</span>
        {#each chapters as chapter, i (chapter.id)}
          <button class="link" onclick={() => learn(i)}>{chapter.title}</button>
        {/each}
      </div>
    {/if}

    <p class="credit">
      A fan-made digital table for Harmonies, the board game by Johan Benvenuto, published by
      Libellud.
    </p>
  </main>
{:else}
  <GameTable {session} spotlight={{ scoreFocus: guide?.scoreFocus ?? null }}>
    {#snippet menu()}
      <button class="btn small ghost" onclick={() => (showRules = true)}>Rules</button>
      <a href="/play/harmonies/strategy" class="btn small ghost" target="_blank" rel="noopener">
        Tips
      </a>
      {#if screen === 'game'}
        <button class="btn small ghost" onclick={restartGame}>New game</button>
      {/if}
      <button class="btn small ghost" onclick={home}>Menu</button>
      <a href="/play" class="btn small ghost">All games</a>
    {/snippet}
  </GameTable>

  {#if session.botError}
    <div class="bot-error" role="alert">
      <p><strong>{botLabel} could not move.</strong> {session.botError}</p>
      <button class="btn small primary" onclick={() => void session?.runBot()}>Try again</button>
      <button class="btn small ghost" onclick={home}>Menu</button>
    </div>
  {/if}

  {#if guide}
    <Coach {guide} onexit={home} onplay={() => play(false)} />
  {:else if session.view.gameOver && !overDismissed}
    <GameOver
      scores={session.scores}
      players={session.view.players}
      winners={session.winners}
      me={session.labelSeat ?? 0}
      names={session.names}
      hotseat={session.hotseat}
      onagain={restartGame}
      onclose={() => (overDismissed = true)}
    />
  {:else if session.hotseat && session.handingOff && !session.view.gameOver}
    <HandOff
      name={playerName(session.human, session.view.numPlayers, session.labelSeat, session.names)}
      color={playerColor(session.human, session.view.numPlayers, session.labelSeat)}
      onstart={() => session?.dismissHandOff()}
    />
  {/if}
{/if}

{#if showRules}
  <RulesCard onclose={() => (showRules = false)} />
{/if}

<style>
  .home {
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    gap: 6px;
    min-height: 100dvh;
    padding: 32px 20px;
    text-align: center;
  }

  .stacks {
    display: flex;
    align-items: flex-end;
    gap: 10px;
    max-width: 100%;
  }

  .stacks :global(.chip) {
    min-width: 0;
  }

  h1 {
    margin: 10px 0 0;
    color: var(--bark);
    font: 900 clamp(3.4rem, 11vw, 7rem) / 1 var(--font-display);
    letter-spacing: 0.16em;
    text-indent: 0.16em;
    text-transform: uppercase;
  }

  .tagline {
    margin: 0 0 22px;
    color: var(--ink-soft);
    font: 400 1.5rem var(--font-hand);
  }

  .unavailable {
    max-width: 520px;
    margin: 0 0 14px;
    padding: 10px 14px;
    border: 1px solid rgba(74, 44, 16, 0.2);
    border-radius: 10px;
    background: var(--cream);
    color: var(--ink-soft);
  }

  .choices {
    display: flex;
    flex-wrap: wrap;
    align-items: flex-start;
    justify-content: center;
    gap: 18px;
    width: 100%;
  }

  .choice-col {
    display: flex;
    flex-direction: column;
    gap: 8px;
    width: min(300px, 100%);
  }

  .rivals-control {
    display: flex;
    align-items: center;
    justify-content: center;
    gap: 8px;
    font: 400 0.95rem var(--font-hand);
    color: var(--ink-soft);
  }

  .segmented {
    display: inline-flex;
    background: rgba(74, 44, 16, 0.08);
    border-radius: 999px;
    padding: 2px;
    gap: 2px;
  }

  .seg-btn {
    border: 0;
    background: transparent;
    border-radius: 999px;
    padding: 2px 10px;
    font: 700 0.9rem var(--font-display);
    color: var(--ink-soft);
    cursor: pointer;
    transition:
      background 140ms ease,
      color 140ms ease,
      box-shadow 140ms ease;
  }

  .seg-btn:hover {
    color: var(--bark);
  }

  .seg-btn.active {
    background: var(--cream);
    color: var(--bark);
    box-shadow: 0 1px 3px rgba(47, 33, 25, 0.2);
  }

  .seg-btn:disabled {
    opacity: 0.35;
    cursor: not-allowed;
  }

  .segmented.bots {
    flex-wrap: wrap;
    justify-content: center;
    border-radius: 16px;
  }

  .bot-error {
    position: fixed;
    z-index: 50;
    inset: auto 16px 16px;
    max-width: 520px;
    margin: 0 auto;
    padding: 12px 16px;
    border: 2px solid var(--bark);
    border-radius: 12px;
    background: var(--cream);
    text-align: center;
  }

  .bot-error p {
    margin: 0 0 8px;
    overflow-wrap: anywhere;
  }

  .rivals-note {
    font: 400 0.8rem var(--font-hand);
    color: var(--ink-faint);
  }

  .choice {
    display: flex;
    flex-direction: column;
    align-items: flex-start;
    gap: 10px;
    width: min(300px, 100%);
    padding: 18px 20px 20px;
    border: 0;
    border-radius: 18px;
    background: var(--cream);
    text-align: left;
    cursor: pointer;
    box-shadow:
      inset 0 0 0 2px rgba(74, 44, 16, 0.14),
      0 4px 0 rgba(74, 44, 16, 0.25);
    transition:
      translate 120ms,
      box-shadow 120ms;
  }

  .choice .brush {
    font-size: 1.5rem;
  }

  .choice.main {
    box-shadow:
      inset 0 0 0 3px var(--teal),
      0 4px 0 var(--teal-deep);
  }

  .choice:hover:not(:disabled) {
    translate: 0 -3px;
    box-shadow:
      inset 0 0 0 3px var(--teal),
      0 7px 0 var(--teal-deep);
  }

  .choice:disabled {
    opacity: 0.6;
    cursor: wait;
  }

  .what {
    color: var(--ink-soft);
  }

  .more,
  .chapters {
    display: flex;
    flex-wrap: wrap;
    justify-content: center;
    gap: 6px 18px;
    margin-top: 16px;
    max-width: 720px;
  }

  .note {
    color: var(--ink-faint);
  }

  .link {
    padding: 0;
    border: 0;
    background: none;
    color: var(--teal-deep);
    font-weight: 600;
    text-decoration: underline;
    text-underline-offset: 3px;
    cursor: pointer;
  }

  .link:hover {
    color: var(--ink);
  }

  .credit {
    margin: 34px 0 0;
    max-width: 520px;
    color: var(--ink-faint);
    font-size: 0.8rem;
  }

  .hotseat-card {
    cursor: default;
    gap: 12px;
  }

  .hotseat-card:hover:not(:disabled) {
    translate: none;
    box-shadow:
      inset 0 0 0 2px rgba(74, 44, 16, 0.14),
      0 4px 0 rgba(74, 44, 16, 0.25);
  }

  .hotseat-header {
    display: flex;
    flex-direction: column;
    align-items: flex-start;
    gap: 6px;
    width: 100%;
    text-align: left;
  }

  .hotseat-control {
    display: flex;
    align-items: center;
    justify-content: space-between;
    width: 100%;
    font: 400 0.95rem var(--font-hand);
    color: var(--ink-soft);
  }

  .control-label {
    font-weight: 600;
    color: var(--bark);
  }

  .hotseat-names {
    display: flex;
    flex-direction: column;
    gap: 8px;
    width: 100%;
  }

  .name-row {
    display: flex;
    align-items: center;
    gap: 8px;
    width: 100%;
  }

  .name-row .dot-small {
    width: 12px;
    height: 12px;
    border-radius: 999px;
    flex-shrink: 0;
  }

  .name-input {
    flex: 1;
    min-width: 0;
    padding: 5px 8px;
    border-radius: 6px;
    border: 1px solid rgba(74, 44, 16, 0.2);
    background: #fff;
    font: 600 0.95rem var(--font-body, system-ui);
    color: var(--bark);
  }

  .name-input:focus {
    outline: none;
    border-color: var(--teal);
    box-shadow: 0 0 0 2px rgba(31, 107, 117, 0.25);
  }

  .hotseat-resume-btn,
  .hotseat-start-btn {
    width: 100%;
    padding: 8px 12px;
    font-size: 0.95rem;
    font-weight: 700;
  }

  .hotseat-resume-btn {
    margin-bottom: 2px;
  }

  @media (max-width: 375px) {
    .home h1 {
      font-size: clamp(2.5rem, 14vw, 3.4rem);
    }
    .stacks {
      gap: 4px;
    }
  }
</style>
