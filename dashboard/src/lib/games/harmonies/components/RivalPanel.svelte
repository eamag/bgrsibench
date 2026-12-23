<script lang="ts">
  import { cardById, type GameView, type PlayerView } from '../engine';
  import type { GameSession, PlayedAction } from '../game/session.svelte';

  import AnimalCard from './AnimalCard.svelte';
  import PersonalBoard from './PersonalBoard.svelte';
  import TokenChip from './TokenChip.svelte';

  import { GAME, SCORE_ROWS, TOKENS, CUBE, playerName, playerColor } from '../game/theme';

  interface Props {
    session: GameSession;
    view: GameView;
    last: PlayedAction | null;
    rivalDrop: { hex: number; key: number; cube: boolean } | null;
    inspectedSpot?: number | null;
    oninspectcard?: (card: {
      spot: number;
      cardId: number;
      cubesPlaced: number;
      owner: string;
    }) => void;
  }

  let { session, view, last, rivalDrop, inspectedSpot = null, oninspectcard }: Props = $props();

  let overlayOpen = $state(false);
  let overlaySeat = $state(1);

  const rivals = $derived(session.rivals);
  const watchedSeat = $derived(session.watchedRival);
  const watchedPlayer = $derived(view.players[watchedSeat]);
  const humanSeat = $derived(session.labelSeat);
  const watchedName = $derived(playerName(watchedSeat, view.numPlayers, humanSeat, session.names));

  const overlayPlayer = $derived(view.players[overlaySeat] ?? watchedPlayer);
  const overlayName = $derived(playerName(overlaySeat, view.numPlayers, humanSeat, session.names));

  const isPlaying = $derived(
    !session.myTurn && !view.gameOver && view.currentPlayer === watchedSeat
  );

  const rivalNews = $derived.by(() => {
    if (!last || last.player !== watchedSeat) return null;
    const a = last.action;
    if (a.type === 'draft') return { text: 'took', tokens: last.tokens, card: null };
    if (a.type === 'place') return { text: 'placed', tokens: last.tokens, card: null };
    if (a.type === 'card' && last.cardId)
      return {
        text: 'took',
        tokens: [],
        card: cardById(last.cardId).name
      };
    if (a.type === 'cube' && last.cardId)
      return {
        text: 'welcomed',
        tokens: [],
        card: cardById(last.cardId).name
      };
    if (a.type === 'end') return { text: 'ended turn', tokens: [], card: null };
    return null;
  });

  function togglePin(seat: number) {
    if (session.pinnedRival === seat) {
      session.pinnedRival = null;
    } else {
      session.pinnedRival = seat;
    }
  }

  function openOverlay(seat: number) {
    overlaySeat = seat;
    overlayOpen = true;
  }

  function closeOverlay() {
    overlayOpen = false;
  }

  function stepPrev() {
    if (rivals.length <= 1) return;
    const idx = rivals.indexOf(overlaySeat);
    overlaySeat = rivals[(idx - 1 + rivals.length) % rivals.length];
  }

  function stepNext() {
    if (rivals.length <= 1) return;
    const idx = rivals.indexOf(overlaySeat);
    overlaySeat = rivals[(idx + 1) % rivals.length];
  }
</script>

<svelte:window
  onkeydown={(e) => {
    if (!overlayOpen) return;
    if (e.key === 'Escape') closeOverlay();
    else if (e.key === 'ArrowLeft') stepPrev();
    else if (e.key === 'ArrowRight') stepNext();
  }}
/>

<div class="rival" class:playing={isPlaying} data-coach="rival">
  {#if rivals.length > 1}
    <div class="rival-tabs" role="tablist" aria-label="Rivals">
      {#each rivals as r (r)}
        <button
          type="button"
          role="tab"
          class="rival-tab"
          class:active={r === watchedSeat}
          class:pinned={r === session.pinnedRival}
          aria-selected={r === watchedSeat}
          onclick={() => togglePin(r)}
          title={r === session.pinnedRival
            ? `Pinned: ${playerName(r, view.numPlayers, humanSeat, session.names)} (click to unpin)`
            : `Watch ${playerName(r, view.numPlayers, humanSeat, session.names)} (click to pin)`}
        >
          <span
            class="tab-dot"
            style="background-color: {playerColor(r, view.numPlayers, humanSeat)}"
          ></span>
          <span class="tab-name">{playerName(r, view.numPlayers, humanSeat, session.names)}</span>
          <span class="tab-score">{session.scores[r]?.total ?? 0}</span>
          {#if view.currentPlayer === r && !view.gameOver && !session.myTurn}
            <span class="pulse-dot" title="Playing now" aria-label="Playing now"></span>
          {/if}
          {#if session.pinnedRival === r}
            <span class="pin-badge" aria-label="Pinned">📌</span>
          {/if}
        </button>
      {/each}
    </div>
  {/if}

  <div class="label-row">
    <span
      class="brush rival-label"
      style:background-color={playerColor(watchedSeat, view.numPlayers, humanSeat)}
    >
      {watchedName}
    </span>
    {#if session.pinnedRival === watchedSeat}
      <span class="pinned-indicator" title="Pinned to this rival">📌 Pinned</span>
    {/if}
    <span class="note">{watchedPlayer.emptySpaces} spaces left</span>
  </div>

  <div
    class="rival-board-interactive"
    role="button"
    tabindex="0"
    title="Click to look closer at {watchedName}'s board"
    aria-label="Look closer at {watchedName}'s board"
    onclick={() => openOverlay(watchedSeat)}
    onkeydown={(e) => {
      if (e.key === 'Enter' || e.key === ' ') {
        e.preventDefault();
        openOverlay(watchedSeat);
      }
    }}
  >
    <div class="rival-board">
      <PersonalBoard
        side={view.side}
        stacks={watchedPlayer.stacks}
        compact
        dropHex={rivalDrop?.hex ?? null}
        dropKey={rivalDrop?.key ?? null}
        dropIsCube={rivalDrop?.cube ?? false}
        label="{watchedName}'s board"
      />
    </div>
    <span class="look-closer-hint">Look closer 🔍</span>
  </div>

  <div class="rival-cards" role="region" aria-label="{watchedName}'s cards">
    {#each watchedPlayer.cards as hand, spot (spot)}
      <div
        class="card-spot"
        class:pinned={inspectedSpot === spot}
        role="button"
        tabindex="0"
        onclick={() =>
          hand &&
          oninspectcard?.({
            spot,
            cardId: hand.cardId,
            cubesPlaced: hand.cubesPlaced,
            owner: watchedName
          })}
        onkeydown={(e) => {
          if (hand && (e.key === 'Enter' || e.key === ' ')) {
            e.preventDefault();
            oninspectcard?.({
              spot,
              cardId: hand.cardId,
              cubesPlaced: hand.cubesPlaced,
              owner: watchedName
            });
          }
        }}
      >
        {#if hand}
          <AnimalCard card={cardById(hand.cardId)} cubesPlaced={hand.cubesPlaced} />
        {:else}
          <div class="empty-spot"></div>
        {/if}
      </div>
    {/each}
  </div>

  <p class="news" aria-live="polite">
    {#if rivalNews}
      {watchedName}
      {rivalNews.text}
      {#if rivalNews.card}
        <strong>{rivalNews.card}</strong>
      {/if}
      {#each rivalNews.tokens as color, i (i)}<TokenChip layers={[color]} size={18} />{/each}
    {:else if watchedPlayer.completed.length > 0}
      {watchedPlayer.completed.length} finished animal{watchedPlayer.completed.length > 1
        ? 's'
        : ''}
    {:else}
      &nbsp;
    {/if}
  </p>
</div>

{#if overlayOpen}
  <div class="inspect-backdrop" role="presentation" onclick={closeOverlay}></div>
  <div
    class="inspect-sheet rival-overlay"
    role="dialog"
    aria-modal="true"
    aria-label="{overlayName}'s board"
  >
    <div class="overlay-header">
      <div class="overlay-stepper">
        <button
          type="button"
          class="btn small ghost step-btn"
          onclick={stepPrev}
          disabled={rivals.length <= 1}
          aria-label="Previous rival"
          title="Previous rival (Left Arrow)"
        >
          ‹
        </button>
        <h2 class="overlay-title">
          <span
            class="dot-large"
            style="background-color: {playerColor(overlaySeat, view.numPlayers, humanSeat)}"
          ></span>
          {overlayName}’s board
        </h2>
        <button
          type="button"
          class="btn small ghost step-btn"
          onclick={stepNext}
          disabled={rivals.length <= 1}
          aria-label="Next rival"
          title="Next rival (Right Arrow)"
        >
          ›
        </button>
      </div>
      <button
        class="btn small ghost close-btn"
        type="button"
        onclick={closeOverlay}
        aria-label="Close"
      >
        ✕
      </button>
    </div>

    <div class="overlay-content">
      <div class="overlay-board-container">
        <PersonalBoard
          side={view.side}
          stacks={overlayPlayer.stacks}
          interactive={false}
          label="{overlayName}'s board"
        />
      </div>

      <div class="overlay-side-panel">
        <div class="overlay-section">
          <div class="overlay-score-box">
            <h3 class="section-heading">Score</h3>
            <div class="score-summary-grid">
              {#each SCORE_ROWS as row (row.key)}
                <div class="score-row">
                  <span class="score-name">{row.label}</span>
                  <span class="score-val">{session.scores[overlaySeat]?.[row.key] ?? 0}</span>
                </div>
              {/each}
              <div class="score-row total-row">
                <span class="score-name">Total</span>
                <span class="score-val">{session.scores[overlaySeat]?.total ?? 0}</span>
              </div>
            </div>
          </div>
        </div>

        <div class="overlay-section">
          <h3 class="section-heading">
            Animals ({overlayPlayer.completed.length} finished)
          </h3>
          {#if overlayPlayer.completed.length > 0}
            <div class="completed-tags">
              {#each overlayPlayer.completed as id (id)}
                <span class="completed-tag">{cardById(id).name}</span>
              {/each}
            </div>
          {/if}
          <div class="overlay-hand-grid">
            {#each overlayPlayer.cards as hand, spot (spot)}
              <div class="overlay-card-wrapper">
                {#if hand}
                  <AnimalCard card={cardById(hand.cardId)} cubesPlaced={hand.cubesPlaced} />
                {:else}
                  <div class="empty-card-slot">Empty spot</div>
                {/if}
              </div>
            {/each}
          </div>
        </div>
      </div>
    </div>
  </div>
{/if}

<style>
  /* The rival's own colour, with a dark scrim over it so the white lettering
     stays readable on the lighter rival colours (amber, purple). */
  .rival-label {
    background-image: linear-gradient(rgba(0, 0, 0, 0.32), rgba(0, 0, 0, 0.32));
  }

  .rival {
    display: flex;
    flex-direction: column;
    gap: 6px;
    flex: 1;
    min-height: 0;
    padding: 8px 10px 10px;
    border-radius: 16px;
    background: rgba(255, 246, 220, 0.55);
    box-shadow: inset 0 0 0 2px rgba(74, 44, 16, 0.1);
    transition: box-shadow 200ms;
  }

  .rival.playing {
    box-shadow: inset 0 0 0 3px var(--berry);
  }

  .rival-tabs {
    display: flex;
    gap: 4px;
    padding-bottom: 4px;
    border-bottom: 1px dashed rgba(74, 44, 16, 0.15);
  }

  .rival-tab {
    flex: 1;
    display: flex;
    align-items: center;
    justify-content: center;
    gap: 4px;
    padding: 4px 6px;
    border: 0;
    border-radius: 8px;
    background: rgba(74, 44, 16, 0.05);
    color: var(--ink-soft);
    font: 400 0.88rem var(--font-hand);
    cursor: pointer;
    transition:
      background 140ms ease,
      box-shadow 140ms ease;
  }

  .rival-tab:hover {
    background: rgba(74, 44, 16, 0.1);
  }

  .rival-tab.active {
    background: var(--cream);
    color: var(--bark);
    font-weight: 700;
    box-shadow: 0 1px 3px rgba(47, 33, 25, 0.15);
  }

  .rival-tab.pinned {
    box-shadow: inset 0 0 0 1.5px var(--teal);
  }

  .tab-dot {
    width: 7px;
    height: 7px;
    border-radius: 50%;
    flex: none;
  }

  .tab-name {
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }

  .tab-score {
    font-family: var(--font-display);
    font-size: 0.95rem;
    color: var(--bark);
  }

  .pulse-dot {
    width: 6px;
    height: 6px;
    border-radius: 50%;
    background: var(--berry);
    animation: pulse 1s infinite alternate ease-in-out;
  }

  @keyframes pulse {
    0% {
      scale: 0.8;
      opacity: 0.4;
    }
    100% {
      scale: 1.3;
      opacity: 1;
    }
  }

  .pin-badge {
    font-size: 0.7rem;
    line-height: 1;
  }

  .label-row {
    display: flex;
    justify-content: space-between;
    align-items: baseline;
    gap: 6px;
  }

  .pinned-indicator {
    font-size: 0.75rem;
    color: var(--teal-deep);
    font-family: var(--font-hand);
  }

  .note {
    color: var(--ink-faint);
    font-size: 0.8rem;
  }

  .rival-board-interactive {
    flex: 1;
    min-height: 0;
    display: flex;
    flex-direction: column;
    justify-content: center;
    position: relative;
    cursor: pointer;
    border-radius: 12px;
    transition: transform 120ms ease;
  }

  .rival-board-interactive:hover {
    filter: brightness(1.02);
  }

  .rival-board-interactive:hover .look-closer-hint {
    opacity: 1;
  }

  .look-closer-hint {
    position: absolute;
    bottom: 2px;
    right: 4px;
    font-size: 0.72rem;
    font-family: var(--font-hand);
    color: var(--ink-soft);
    background: rgba(255, 246, 220, 0.85);
    padding: 1px 5px;
    border-radius: 6px;
    opacity: 0;
    pointer-events: none;
    transition: opacity 150ms ease;
  }

  .rival-board {
    width: 100%;
    height: 100%;
    display: flex;
    justify-content: center;
    align-items: center;
  }

  .rival-board :global(svg) {
    width: auto;
    max-width: 100%;
  }

  .rival-cards {
    display: flex;
    justify-content: center;
    gap: 6px;
    height: 23%;
    min-height: 64px;
    flex: none;
  }

  .rival-cards .card-spot {
    height: 100%;
    aspect-ratio: 5 / 7.4;
    min-width: 0;
    transition:
      scale 140ms ease,
      box-shadow 140ms ease;
    transform-origin: 50% 100%;
    cursor: pointer;
  }

  .rival-cards .empty-spot {
    width: 100%;
    height: 100%;
    border: 2px dashed rgba(74, 44, 16, 0.25);
    border-radius: 7% / 4.8%;
  }

  .rival-cards .card-spot:hover:not(.pinned):has(:global(.card)) {
    position: relative;
    z-index: 10;
    scale: 2.2;
  }

  .rival-cards .card-spot.pinned {
    position: relative;
    z-index: 20;
    scale: 2.2;
    box-shadow: 0 8px 24px rgba(47, 33, 25, 0.45);
  }

  .news {
    margin: 0;
    display: flex;
    align-items: center;
    justify-content: center;
    gap: 4px;
    min-height: 22px;
    color: var(--ink-soft);
    font-size: 0.82rem;
  }

  /* ---- Look closer overlay ---- */
  .inspect-backdrop {
    position: fixed;
    inset: 0;
    z-index: 60;
    background: rgba(47, 33, 25, 0.6);
    animation: fadeIn 180ms ease both;
  }

  .inspect-sheet.rival-overlay {
    position: fixed;
    z-index: 61;
    left: 50%;
    top: 50%;
    translate: -50% -50%;
    width: min(840px, calc(100vw - 32px));
    max-height: calc(100dvh - 32px);
    overflow-y: auto;
    padding: 20px 24px 24px;
    border-radius: 20px;
    background: #fff6dc;
    box-shadow:
      inset 0 0 0 2px rgba(74, 44, 16, 0.14),
      0 20px 50px rgba(47, 33, 25, 0.5);
    animation: popIn 220ms cubic-bezier(0.3, 1.4, 0.5, 1) both;
  }

  @keyframes fadeIn {
    from {
      opacity: 0;
    }
    to {
      opacity: 1;
    }
  }

  @keyframes popIn {
    from {
      opacity: 0;
      translate: -50% -46%;
      scale: 0.94;
    }
    to {
      opacity: 1;
      translate: -50% -50%;
      scale: 1;
    }
  }

  .overlay-header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    margin-bottom: 16px;
    padding-bottom: 10px;
    border-bottom: 2px dashed rgba(74, 44, 16, 0.18);
  }

  .overlay-stepper {
    display: flex;
    align-items: center;
    gap: 10px;
  }

  .step-btn {
    font-size: 1.4rem;
    padding: 0 10px;
    line-height: 1;
    height: 32px;
  }

  .overlay-title {
    margin: 0;
    display: flex;
    align-items: center;
    gap: 8px;
    color: var(--bark);
    font: 900 1.6rem / 1.1 var(--font-display);
    letter-spacing: 0.03em;
  }

  .dot-large {
    width: 10px;
    height: 10px;
    border-radius: 50%;
    flex: none;
  }

  .close-btn {
    font-size: 1.1rem;
    padding: 0 8px;
  }

  .overlay-content {
    display: flex;
    gap: 24px;
    align-items: flex-start;
  }

  .overlay-board-container {
    flex: 1;
    max-width: 440px;
    min-width: 280px;
  }

  .overlay-side-panel {
    flex: 1;
    display: flex;
    flex-direction: column;
    gap: 16px;
  }

  .section-heading {
    margin: 0 0 6px;
    font: 700 0.95rem var(--font-hand);
    color: var(--ink-soft);
    text-transform: uppercase;
    letter-spacing: 0.04em;
  }

  .overlay-score-box {
    background: rgba(74, 44, 16, 0.05);
    padding: 10px 14px;
    border-radius: 12px;
  }

  .score-summary-grid {
    display: grid;
    grid-template-columns: repeat(3, 1fr);
    gap: 6px 14px;
  }

  .score-row {
    display: flex;
    justify-content: space-between;
    align-items: baseline;
    font-size: 0.88rem;
  }

  .score-name {
    color: var(--ink-soft);
  }

  .score-val {
    font-family: var(--font-display);
    font-weight: 700;
    font-size: 1.05rem;
    color: var(--bark);
  }

  .score-row.total-row {
    grid-column: 1 / -1;
    border-top: 1px dashed rgba(74, 44, 16, 0.2);
    padding-top: 4px;
    margin-top: 2px;
  }

  .score-row.total-row .score-val {
    font-size: 1.35rem;
    color: var(--teal-deep);
  }

  .completed-tags {
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
    margin-bottom: 8px;
  }

  .completed-tag {
    background: rgba(31, 107, 117, 0.12);
    color: var(--teal-deep);
    padding: 2px 8px;
    border-radius: 999px;
    font-size: 0.8rem;
    font-weight: 600;
  }

  .overlay-hand-grid {
    display: grid;
    grid-template-columns: repeat(2, 1fr);
    gap: 10px;
  }

  .overlay-card-wrapper {
    max-width: 150px;
  }

  .empty-card-slot {
    aspect-ratio: 5 / 7.4;
    border: 2px dashed rgba(74, 44, 16, 0.2);
    border-radius: 8px;
    display: flex;
    align-items: center;
    justify-content: center;
    color: var(--ink-faint);
    font: 400 0.85rem var(--font-hand);
  }

  @media (max-width: 760px) {
    .overlay-content {
      flex-direction: column;
      align-items: center;
    }

    .overlay-board-container {
      width: 100%;
      max-width: 340px;
    }

    .overlay-side-panel {
      width: 100%;
    }

    .score-summary-grid {
      grid-template-columns: repeat(3, 1fr);
    }
  }

  @media (max-width: 480px) {
    .inspect-sheet.rival-overlay {
      position: fixed;
      inset: 0;
      left: 0;
      top: 0;
      translate: none;
      width: 100vw;
      height: 100dvh;
      max-height: 100dvh;
      border-radius: 0;
      padding: 16px 14px 20px;
    }

    .overlay-hand-grid {
      grid-template-columns: repeat(2, 1fr);
    }
  }
</style>
