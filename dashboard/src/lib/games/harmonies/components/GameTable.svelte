<script lang="ts" module>
  import { boardAspect, type Badge } from './PersonalBoard.svelte';
  import type { ScoreKey } from '../game/theme';

  export interface Spotlight {
    outlined?: number[];
    badges?: Badge[];
    scoreFocus?: ScoreKey | null;
  }
</script>

<script lang="ts">
  // The whole table: shared supply on top (central board, animal cards), the player's own
  // area below (their animals, the tokens in hand, their board), the rival and the score
  // sheet on the right.
  import type { Snippet } from 'svelte';
  import { cardById } from '../engine';
  import type { GameSession } from '../game/session.svelte';

  import { GAME, playerName, playerColor } from '../game/theme';
  import AnimalCard from './AnimalCard.svelte';
  import CentralBoard from './CentralBoard.svelte';
  import PersonalBoard from './PersonalBoard.svelte';
  import RivalPanel from './RivalPanel.svelte';
  import ScorePad from './ScorePad.svelte';
  import TokenChip from './TokenChip.svelte';

  interface Props {
    session: GameSession;
    /** Extra highlights requested by the tutorial. */
    spotlight?: Spotlight;
    /** Buttons on the right of the top bar. */
    menu?: Snippet;
  }

  let { session, spotlight = {}, menu }: Props = $props();

  let scoreHover = $state<ScoreKey | null>(null);
  let scorePinned = $state<ScoreKey | null>(null);
  let hoveredHex = $state<number | null>(null);
  let inspectedCard = $state<{
    spot: number;
    cardId: number;
    cubesPlaced: number;
    owner: string;
  } | null>(null);

  const view = $derived(session.view);
  const me = $derived(session.me);
  const rivalIndex = $derived(session.watchedRival);
  const rival = $derived(view.players[rivalIndex]);
  const held = $derived(session.heldSlot !== null ? view.pending[session.heldSlot] : null);
  const scoreFocus = $derived(spotlight.scoreFocus ?? scorePinned ?? scoreHover);

  /** Spaces of the habitat that would receive the cube under the pointer. */
  const habitat = $derived.by(() => {
    const spot = session.activeCard;
    if (spot === null || hoveredHex === null) return [];
    const card = me.cards[spot];
    if (!card || !session.cubeTargets[spot].includes(hoveredHex)) return [];
    return session.engine.habitat(session.human, card.cardId, hoveredHex);
  });

  /** Where the points of the pointed score row come from. */
  const scoring = $derived.by(() => {
    const explain = session.explains[session.human];
    const badges: Badge[] = [];
    let outlined: number[] = [];
    let path: number[] = [];
    const add = (hex: number, points: number, zero = '0') =>
      badges.push({
        hex,
        text: points > 0 ? String(points) : zero,
        tone: points > 0 ? 'good' : 'none'
      });
    if (!explain || !scoreFocus) return { badges, outlined, path };
    if (scoreFocus === 'trees') explain.trees.forEach((t) => add(t.hex, t.points));
    if (scoreFocus === 'mountains') explain.mountains.forEach((m) => add(m.hex, m.points));
    if (scoreFocus === 'fields') {
      for (const field of explain.fields) {
        add(field.hexes[0], field.points);
        if (field.points > 0) outlined = outlined.concat(field.hexes);
      }
    }
    if (scoreFocus === 'buildings') {
      explain.buildings.forEach((b) => add(b.hex, b.points, `${Math.min(b.colors, 3)}/3`));
    }
    if (scoreFocus === 'water') {
      path = explain.river;
      if (explain.river.length > 0)
        add(explain.river[explain.river.length - 1], explain.totals.water);
      outlined = explain.islands.length > 1 ? [] : outlined;
    }
    if (scoreFocus === 'cards') {
      outlined = me.stacks.flatMap((stack, hex) => (stack.cube ? [hex] : []));
    }
    return { badges, outlined, path };
  });

  const last = $derived(session.last);
  const dropFor = (player: number) =>
    last && last.player === player && (last.action.type === 'place' || last.action.type === 'cube')
      ? {
          hex: last.action.hex,
          key: last.seq,
          cube: last.action.type === 'cube'
        }
      : null;
  const myDrop = $derived(dropFor(session.human));
  const rivalDrop = $derived(dropFor(rivalIndex));
  const takenWell = $derived(last && last.action.type === 'draft' ? last.action.slot : null);

  const cubesReady = $derived(session.cubeTargets.some((targets) => targets.length > 0));

  const humanSeat = $derived(session.labelSeat);

  const status = $derived.by(() => {
    if (view.gameOver) return 'The game is over.';
    if (!session.myTurn) {
      const activeBot = view.currentPlayer;
      const botName = playerName(activeBot, view.numPlayers, humanSeat, session.names);
      if (session.hotseat) return `Pass the device to ${botName}.`;
      if (session.botError) return `${botName} could not move.`;
      return `${botName} is playing…`;
    }
    if (session.activeCard !== null) return 'Choose the space for the animal cube.';
    if (!view.tokensDrafted) {
      return session.canTakeCard
        ? `Take 3 tokens from the central board. You may take an ${GAME.card} at any time.`
        : `Take 3 tokens from the central board.`;
    }
    if (session.pendingCount > 0) {
      return session.pendingCount === 1
        ? 'Place your last token on your board.'
        : `Place your ${session.pendingCount} tokens on your board.`;
    }
    if (cubesReady) return 'A habitat is ready: click the glowing card to place its cube.';
    if (session.canTakeCard) return `Take an ${GAME.card} if you like, then end your turn.`;
    return 'End your turn.';
  });

  function clickMyCard(spot: number) {
    session.chooseCard(session.activeCard === spot ? null : spot);
  }
</script>

<div class="table" class:guided={!!session.scripted}>
  <header class="top">
    <h1 class="logo">{GAME.title}</h1>
    <div class="chips">
      <span class="chip">Round {view.round}</span>
      {#if view.endTriggered && !view.gameOver}
        <span class="chip last">Last round</span>
      {/if}
    </div>
    {#if view.numPlayers > 2 || session.hotseat}
      <div class="turn-order" role="status" aria-label="Turn order">
        {#each Array.from({ length: view.numPlayers }, (_, i) => i) as seat (seat)}
          <span class="turn-chip" class:current={view.currentPlayer === seat && !view.gameOver}>
            <span
              class="dot-small"
              style="background-color: {playerColor(seat, view.numPlayers, humanSeat)}"
            ></span>
            {playerName(seat, view.numPlayers, humanSeat, session.names)}
          </span>
          {#if seat < view.numPlayers - 1}
            <span class="turn-sep" aria-hidden="true">&gt;</span>
          {/if}
        {/each}
      </div>
    {/if}
    <div class="menu">
      {@render menu?.()}
    </div>
  </header>

  <section class="supply">
    <div class="central" data-coach="central">
      <CentralBoard
        depots={view.depots}
        pouch={view.pouch}
        enabled={[0, 1, 2, 3, 4].map((slot) => session.canDraftSlot(slot))}
        taken={takenWell}
        ontake={(slot) => session.draft(slot)}
      />
    </div>
    <div class="market">
      <div class="label-row">
        <span class="brush">Animal cards</span>
        <span class="note">{view.deckLeft} in the deck</span>
      </div>
      <div class="market-row" data-coach="market">
        {#each view.market as cardId, slot (slot)}
          <div class="card-spot" data-coach="market-{slot}">
            {#if cardId !== null}
              <AnimalCard
                card={cardById(cardId)}
                actionable={session.canTakeSlot(slot)}
                hint={session.canTakeSlot(slot)
                  ? 'Take this card'
                  : view.cardTaken && session.myTurn
                    ? 'You already took a card this turn'
                    : ''}
                onclick={() => session.takeCard(slot)}
              />
            {:else}
              <div class="empty-spot"></div>
            {/if}
          </div>
        {/each}
      </div>
    </div>
  </section>

  <section class="mine">
    <div class="my-cards">
      <div class="label-row">
        <span class="brush bark">
          {session.hotseat
            ? `${playerName(session.human, view.numPlayers, humanSeat, session.names)}’s animals`
            : 'Your animals'}
        </span>
        {#if me.completed.length > 0}
          <span class="note done" title={me.completed.map((id) => cardById(id).name).join(', ')}>
            {me.completed.length} finished
          </span>
        {/if}
      </div>
      <div class="card-grid" data-coach="my-cards">
        {#each me.cards as hand, spot (spot)}
          <div class="card-spot" data-coach="my-card-{spot}">
            {#if hand}
              {@const ready = session.cubeTargets[spot].length > 0}
              <AnimalCard
                card={cardById(hand.cardId)}
                cubesPlaced={hand.cubesPlaced}
                actionable={ready}
                ready={ready && session.activeCard !== spot}
                selected={session.activeCard === spot}
                hint={ready ? 'Place a cube from this card' : 'Build its habitat to place a cube'}
                onclick={() => clickMyCard(spot)}
              />
            {:else}
              <div class="empty-spot" aria-hidden="true">
                <span>🐾</span>
              </div>
            {/if}
          </div>
        {/each}
      </div>
    </div>

    <div class="tray" data-coach="tray">
      <span class="tray-title">In hand</span>
      {#each view.pending as color, slot (slot)}
        {#if color && session.myTurn}
          <button
            type="button"
            class="in-hand"
            class:held={session.heldSlot === slot && session.activeCard === null}
            aria-label="Place the {color} token"
            onclick={() => session.hold(slot)}
          >
            <TokenChip layers={[color]} size={44} />
          </button>
        {:else}
          <span class="in-hand none"></span>
        {/if}
      {/each}
    </div>

    <div class="my-board" data-coach="my-board" style:--board-aspect={boardAspect(view.side)}>
      <PersonalBoard
        side={view.side}
        stacks={me.stacks}
        interactive={session.myTurn}
        placeable={session.activeCard === null ? session.placeable : []}
        cubeTargets={session.activeCard !== null ? session.cubeTargets[session.activeCard] : []}
        ghost={session.activeCard === null ? held : null}
        outlined={[...habitat, ...scoring.outlined, ...(spotlight.outlined ?? [])]}
        path={scoring.path}
        badges={[...scoring.badges, ...(spotlight.badges ?? [])]}
        dropHex={myDrop?.hex ?? null}
        dropKey={myDrop?.key ?? null}
        dropIsCube={myDrop?.cube ?? false}
        label={session.hotseat
          ? `${playerName(session.human, view.numPlayers, humanSeat, session.names)}’s board`
          : 'Your board'}
        onhex={(hex) => session.clickHex(hex)}
        onhover={(hex) => (hoveredHex = hex)}
      />
    </div>
  </section>

  <aside class="side">
    <RivalPanel
      {session}
      {view}
      {last}
      {rivalDrop}
      inspectedSpot={inspectedCard?.spot ?? null}
      oninspectcard={(card) => (inspectedCard = card)}
    />
    <ScorePad
      scores={session.scores}
      me={humanSeat}
      names={session.names}
      numPlayers={view.numPlayers}
      watchedRival={session.watchedRival}
      pinnedRival={session.pinnedRival}
      onpinrival={(seat) => {
        if (session.hotseat && seat === session.human) return;
        session.pinnedRival = session.pinnedRival === seat ? null : seat;
      }}
      focus={scoreFocus}
      pinned={scorePinned}
      onfocus={(key) => (scoreHover = key)}
      ontogglepin={(key) => {
        scorePinned = scorePinned === key ? null : key;
      }}
    />
  </aside>

  <div class="bar-wrap">
    <footer class="bar">
      <p class="status" class:waiting={!session.myTurn} aria-live="polite">
        {status}
      </p>
      <div class="actions">
        {#if !session.myTurn && !view.gameOver && !session.hotseat}
          <button class="btn ghost skip-btn" type="button" onclick={() => session.skipBots()}>
            Skip ahead
          </button>
        {/if}
        {#if session.allowUndo}
          <button
            class="btn"
            disabled={!session.myTurn || session.undoDepth === 0}
            onclick={() => session.undo()}
          >
            Undo
          </button>
        {/if}
        <button
          class="btn primary end"
          class:nudge={session.canEnd && !cubesReady}
          data-coach="end-turn"
          disabled={!session.canEnd}
          onclick={() => session.endTurn()}
        >
          End turn
        </button>
      </div>
    </footer>
  </div>
</div>

<svelte:window
  onkeydown={(e) => {
    if (e.key === 'Escape' && inspectedCard) inspectedCard = null;
  }}
/>

{#if inspectedCard}
  <div class="inspect-backdrop" role="presentation" onclick={() => (inspectedCard = null)}></div>
  <div
    class="inspect-sheet"
    role="dialog"
    aria-modal="true"
    aria-label="Inspect {cardById(inspectedCard.cardId).name}"
  >
    <div class="inspect-head">
      <span class="brush berry">{inspectedCard.owner}'s animal</span>
      <button class="btn small ghost" type="button" onclick={() => (inspectedCard = null)}>
        Close
      </button>
    </div>
    <div class="inspect-body">
      <div class="inspect-card">
        <AnimalCard card={cardById(inspectedCard.cardId)} cubesPlaced={inspectedCard.cubesPlaced} />
      </div>
      <div class="inspect-details">
        <h2 class="inspect-title">
          {cardById(inspectedCard.cardId).name}
        </h2>
        <div class="inspect-stat">
          <span class="stat-label">Cubes placed:</span>
          <span class="stat-value">
            {inspectedCard.cubesPlaced} / {cardById(inspectedCard.cardId).points_track.length}
          </span>
        </div>
        <div class="inspect-stat">
          <span class="stat-label">Current score:</span>
          <span class="stat-value highlight">
            {inspectedCard.cubesPlaced > 0
              ? cardById(inspectedCard.cardId).points_track[inspectedCard.cubesPlaced - 1]
              : 0} pts
          </span>
        </div>
        <div class="inspect-stat">
          <span class="stat-label">Max potential:</span>
          <span class="stat-value">
            {cardById(inspectedCard.cardId).points_track[
              cardById(inspectedCard.cardId).points_track.length - 1
            ]} pts
          </span>
        </div>
        <p class="inspect-hint">
          Animal cube settles on this completed habitat pattern to score points.
        </p>
      </div>
    </div>
  </div>
{/if}

<style>
  .table {
    display: grid;
    height: 100dvh;
    min-height: 640px;
    padding: 10px 22px 12px;
    gap: 10px 22px;
    grid-template-columns: minmax(0, 1fr) clamp(236px, 20vw, 300px);
    grid-template-rows: auto minmax(0, 0.82fr) minmax(0, 1.5fr) auto;
    grid-template-areas:
      'top top'
      'supply side'
      'mine side'
      'bar bar';
  }

  /* ---- Top bar ---- */
  .top {
    grid-area: top;
    display: flex;
    align-items: center;
    gap: 18px;
  }

  .logo {
    margin: 0;
    color: var(--bark);
    font: 900 2rem / 1 var(--font-display);
    letter-spacing: 0.14em;
    text-transform: uppercase;
  }

  .chips {
    display: flex;
    gap: 8px;
    flex: 1;
  }

  .chip {
    padding: 2px 12px;
    border-radius: 999px;
    background: rgba(47, 33, 25, 0.1);
    font: 400 1.05rem var(--font-hand);
  }

  .chip.last {
    background: var(--berry);
    color: #fff;
  }

  .turn-order {
    display: flex;
    align-items: center;
    gap: 4px;
    padding: 2px 8px;
    border-radius: 999px;
    background: rgba(47, 33, 25, 0.08);
    font: 400 0.92rem var(--font-hand);
  }

  .turn-chip {
    display: flex;
    align-items: center;
    gap: 4px;
    padding: 1px 6px;
    border-radius: 999px;
    color: var(--ink-soft);
    transition:
      background-color 140ms ease,
      color 140ms ease;
  }

  .turn-chip.current {
    background: var(--cream);
    color: var(--bark);
    font-weight: 700;
    box-shadow: 0 1px 2px rgba(47, 33, 25, 0.15);
  }

  .dot-small {
    width: 6px;
    height: 6px;
    border-radius: 50%;
    flex: none;
  }

  .turn-sep {
    color: var(--ink-faint);
    font-size: 0.8rem;
  }

  .skip-btn {
    font-size: 0.95rem;
  }

  .menu {
    display: flex;
    align-items: center;
    gap: 8px;
  }

  /* ---- Shared supply ---- */
  .supply {
    grid-area: supply;
    display: flex;
    gap: 26px;
    min-height: 0;
  }

  .central {
    height: 100%;
    aspect-ratio: 1;
    flex: none;
  }

  .market {
    display: flex;
    flex-direction: column;
    gap: 6px;
    min-width: 0;
    flex: 1;
  }

  .label-row {
    display: flex;
    align-items: center;
    gap: 12px;
    flex: none;
  }

  .note {
    color: var(--ink-soft);
    font: 400 1rem var(--font-hand);
  }

  .note.done {
    color: var(--teal-deep);
  }

  .market-row {
    display: flex;
    gap: 12px;
    flex: 1;
    min-height: 0;
  }

  .card-spot {
    height: 100%;
    aspect-ratio: 5 / 7.4;
    min-width: 0;
  }

  .empty-spot {
    display: grid;
    place-items: center;
    width: 100%;
    height: 100%;
    border: 2.5px dashed rgba(74, 44, 16, 0.25);
    border-radius: 7% / 4.8%;
    font-size: 1.6rem;
    opacity: 0.8;
  }

  .empty-spot span {
    opacity: 0.35;
    filter: grayscale(1);
  }

  /* ---- The player's own area ---- */
  .mine {
    grid-area: mine;
    display: flex;
    gap: 18px;
    min-height: 0;
  }

  .my-cards {
    display: flex;
    flex-direction: column;
    gap: 6px;
    min-height: 0;
    flex: none;
  }

  .card-grid {
    display: grid;
    grid-template-columns: 1fr 1fr;
    grid-template-rows: minmax(0, 1fr) minmax(0, 1fr);
    gap: 10px;
    flex: 1;
    min-height: 0;
    aspect-ratio: 10.4 / 15;
    align-self: flex-start;
  }

  .card-grid .card-spot {
    width: 100%;
    height: 100%;
    aspect-ratio: auto;
  }

  .tray {
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    gap: 10px;
    width: 92px;
    flex: none;
    margin-left: auto;
  }

  .tray-title {
    color: var(--ink-soft);
    font: 400 1.05rem var(--font-hand);
  }

  .in-hand {
    display: grid;
    place-items: center;
    width: 78px;
    height: 70px;
    padding: 0;
    border: 0;
    border-radius: 18px;
    background: rgba(255, 246, 220, 0.75);
    box-shadow: inset 0 0 0 2px rgba(74, 44, 16, 0.14);
    cursor: pointer;
    transition:
      translate 120ms,
      box-shadow 120ms;
  }

  .in-hand.none {
    background: transparent;
    box-shadow: inset 0 0 0 2px rgba(74, 44, 16, 0.1);
    border-radius: 18px;
    cursor: default;
  }

  .in-hand.held {
    translate: 6px 0;
    background: #fff;
    box-shadow:
      inset 0 0 0 3px var(--teal),
      0 6px 12px rgba(74, 44, 16, 0.2);
  }

  .my-board {
    height: 100%;
    aspect-ratio: var(--board-aspect, 480 / 532);
    flex: none;
    margin-right: auto;
  }

  /* ---- Rival and scores ---- */
  .side {
    grid-area: side;
    display: flex;
    flex-direction: column;
    gap: 12px;
    min-height: 0;
  }

  /* ---- Card Inspector Dialog ---- */
  .inspect-backdrop {
    position: fixed;
    inset: 0;
    z-index: 60;
    background: rgba(47, 33, 25, 0.6);
    animation: fadeIn 180ms ease both;
  }

  .inspect-sheet {
    position: fixed;
    z-index: 61;
    left: 50%;
    top: 50%;
    translate: -50% -50%;
    width: min(440px, calc(100vw - 28px));
    max-height: calc(100dvh - 32px);
    overflow: auto;
    padding: 18px 20px 20px;
    border-radius: 20px;
    background: var(--cream);
    box-shadow:
      inset 0 0 0 2px rgba(74, 44, 16, 0.14),
      0 20px 50px rgba(47, 33, 25, 0.5);
    animation: popIn 220ms cubic-bezier(0.3, 1.4, 0.5, 1) both;
  }

  @keyframes fadeIn {
    from {
      opacity: 0;
    }
  }

  @keyframes popIn {
    from {
      opacity: 0;
      translate: -50% -46%;
      scale: 0.94;
    }
  }

  .inspect-head {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    margin-bottom: 14px;
  }

  .inspect-body {
    display: flex;
    gap: 18px;
    align-items: center;
  }

  .inspect-card {
    width: 140px;
    flex: none;
  }

  .inspect-details {
    display: flex;
    flex-direction: column;
    gap: 8px;
    flex: 1;
    min-width: 0;
  }

  .inspect-title {
    margin: 0;
    color: var(--bark);
    font: 900 1.8rem / 1.1 var(--font-display);
    letter-spacing: 0.03em;
  }

  .inspect-stat {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
    font-size: 0.95rem;
    padding: 2px 0;
    border-bottom: 1px dashed rgba(74, 44, 16, 0.15);
  }

  .stat-label {
    color: var(--ink-soft);
  }

  .stat-value {
    font-weight: 700;
    font-size: 1.1rem;
    color: var(--bark);
  }

  .stat-value.highlight {
    color: var(--teal-deep);
    font-size: 1.25rem;
  }

  .inspect-hint {
    margin: 6px 0 0;
    color: var(--ink-soft);
    font: 400 0.95rem / 1.3 var(--font-hand);
  }

  @media (max-width: 440px) {
    .inspect-sheet {
      padding: 16px 14px 18px;
    }

    .inspect-body {
      flex-direction: column;
      gap: 12px;
    }

    .inspect-card {
      width: 130px;
    }

    .inspect-details {
      width: 100%;
    }
  }

  /* ---- Bottom bar ---- */
  .bar-wrap {
    grid-area: bar;
    display: flex;
    flex-direction: column;
    gap: 6px;
    z-index: 30;
  }

  .bar {
    position: relative;
    overflow: hidden;
    display: flex;
    align-items: center;
    gap: 16px;
    padding: 8px 10px 8px 20px;
    border-radius: 16px;
    background: var(--bark);
    color: var(--cream);
    box-shadow: 0 4px 0 rgba(47, 33, 25, 0.35);
  }

  .status {
    flex: 1;
    margin: 0;
    font: 400 1.35rem / 1.2 var(--font-hand);
  }

  .status.waiting {
    color: #d9c08c;
  }

  .actions {
    display: flex;
    gap: 10px;
  }

  .end.nudge {
    animation: nudge 1.4s ease-in-out infinite;
  }

  @keyframes nudge {
    50% {
      box-shadow:
        inset 0 0 0 2px rgba(255, 255, 255, 0.18),
        0 3px 0 var(--teal-deep),
        0 0 0 6px rgba(28, 147, 173, 0.35);
    }
  }

  @media (max-width: 1100px) {
    .table {
      height: auto;
      min-height: 100dvh;
      padding: 10px 14px 16px;
      gap: 16px;
      grid-template-columns: minmax(0, 1fr);
      grid-template-rows: auto;
      grid-template-areas:
        'top'
        'supply'
        'mine'
        'side'
        'bar';
      overflow-x: hidden;
      max-width: 100vw;
    }

    .top {
      flex-wrap: wrap;
      justify-content: space-between;
      gap: 8px 12px;
    }

    .supply {
      flex-direction: column;
      align-items: center;
      gap: 14px;
      width: 100%;
      min-height: auto;
    }

    .central {
      width: 100%;
      max-width: 270px;
      height: auto;
      aspect-ratio: 1;
      margin: 0 auto;
      flex: none;
    }

    .market {
      width: 100%;
      max-width: 600px;
      margin: 0 auto;
    }

    .market-row {
      display: grid;
      grid-template-columns: repeat(5, minmax(0, 1fr));
      gap: 8px;
      width: 100%;
      height: auto;
      flex: none;
    }

    .market-row .card-spot {
      width: 100%;
      height: auto;
      aspect-ratio: 5 / 7.4;
    }

    .mine {
      flex-direction: column;
      align-items: center;
      gap: 14px;
      width: 100%;
      min-height: auto;
    }

    .tray {
      order: 1;
      flex-direction: row;
      flex-wrap: wrap;
      justify-content: center;
      align-items: center;
      width: auto;
      height: auto;
      margin: 0 auto;
      gap: 10px;
      padding: 6px 14px;
      border-radius: 14px;
      background: rgba(255, 246, 220, 0.65);
      box-shadow: inset 0 0 0 2px rgba(74, 44, 16, 0.1);
    }

    .tray-title {
      font-size: 1.05rem;
      margin-right: 4px;
    }

    .in-hand {
      width: 62px;
      height: 56px;
      border-radius: 14px;
    }

    .in-hand.held {
      translate: 0 -4px;
    }

    .my-board {
      order: 2;
      width: 100%;
      max-width: 440px;
      height: auto;
      aspect-ratio: var(--board-aspect, 480 / 532);
      margin: 0 auto;
    }

    .my-cards {
      order: 3;
      width: 100%;
      max-width: 440px;
      margin: 0 auto;
    }

    .card-grid {
      display: grid;
      grid-template-columns: repeat(4, minmax(0, 1fr));
      gap: 8px;
      width: 100%;
      height: auto;
      aspect-ratio: auto;
      align-self: stretch;
    }

    .card-grid .card-spot {
      width: 100%;
      height: auto;
      aspect-ratio: 5 / 7.4;
    }

    .side {
      width: 100%;
      min-height: auto;
    }

    .bar-wrap {
      position: sticky;
      bottom: calc(8px + env(safe-area-inset-bottom, 0px));
      z-index: 30;
    }

    .table:not(.guided) {
      overflow-x: clip;
    }
  }

  @media (min-width: 680px) and (max-width: 1100px) {
    .side {
      flex-direction: row;
      justify-content: center;
      align-items: flex-start;
      gap: 16px;
    }

    .side :global(.rival) {
      flex: 1;
      max-width: 380px;
    }

    .side :global(.pad) {
      flex: 1;
      max-width: 360px;
    }
  }

  @media (max-width: 679px) {
    .side {
      flex-direction: column;
      align-items: center;
      gap: 14px;
    }

    .side :global(.rival) {
      width: 100%;
      max-width: 380px;
    }

    .side :global(.pad) {
      width: 100%;
      max-width: 380px;
    }
  }

  @media (max-width: 640px) {
    .table {
      padding: 8px 10px 16px;
      gap: 14px;
    }

    .bar-wrap {
      bottom: calc(4px + env(safe-area-inset-bottom, 0px));
    }

    .bar {
      flex-direction: column;
      align-items: stretch;
      gap: 8px;
      padding: 10px 14px;
      border-radius: 14px;
    }

    .status {
      font-size: 1.15rem;
      text-align: center;
    }

    .actions {
      display: flex;
      justify-content: center;
      gap: 8px;
      width: 100%;
    }

    .actions :global(.btn) {
      flex: 1;
      max-width: 180px;
    }
  }
</style>
