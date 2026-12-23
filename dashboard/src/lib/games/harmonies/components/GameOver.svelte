<script lang="ts">
  // The final score sheet.
  import { cardById, type PlayerView, type ScoreBreakdown } from '../engine';

  import { GAME, SCORE_ROWS, TOKENS, CUBE, playerName, playerColor } from '../game/theme';

  interface Props {
    scores: ScoreBreakdown[];
    players: PlayerView[];
    winners: number[];
    me?: number;
    names?: (string | null | undefined)[] | null;
    canRematch?: boolean;
    waitingMessage?: string | null;
    hotseat?: boolean;
    onagain: () => void;
    onclose: () => void;
  }

  let {
    scores,
    players,
    winners,
    me = 0,
    names = null,
    canRematch = true,
    waitingMessage = null,
    hotseat = false,
    onagain,
    onclose
  }: Props = $props();

  const numPlayers = $derived(players.length);

  const order = $derived.by(() => {
    const seats = Array.from({ length: numPlayers }, (_, i) => i);
    return seats.sort((a, b) => {
      const aWin = winners.includes(a);
      const bWin = winners.includes(b);
      if (aWin !== bWin) return aWin ? -1 : 1;
      const totalDiff = (scores[b]?.total ?? 0) - (scores[a]?.total ?? 0);
      if (totalDiff !== 0) return totalDiff;
      const cubesDiff = (players[b]?.cubesPlaced ?? 0) - (players[a]?.cubesPlaced ?? 0);
      if (cubesDiff !== 0) return cubesDiff;
      return a - b;
    });
  });

  const won = $derived(!hotseat && winners.includes(me));
  const shared = $derived(winners.length > 1);
  const labelSeat = $derived(hotseat ? null : me);

  const maxTotal = $derived(Math.max(...scores.map((s) => s?.total ?? 0)));
  const tiedForTop = $derived(
    Array.from({ length: numPlayers }, (_, i) => i).filter(
      (i) => (scores[i]?.total ?? 0) === maxTotal
    )
  );
  const showTieBreak = $derived(tiedForTop.length > 1);
  const tieBreakList = $derived(
    tiedForTop
      .map((p) => `${playerName(p, numPlayers, labelSeat, names)}: ${players[p]?.cubesPlaced ?? 0}`)
      .join(', ')
  );

  const headline = $derived.by(() => {
    if (shared) return 'A shared victory';
    if (won) return 'You win!';
    const winnerSeat = winners[0] ?? order[0];
    return `${playerName(winnerSeat, numPlayers, labelSeat, names)} wins`;
  });

  const animals = (player: PlayerView) =>
    [
      ...player.completed,
      ...player.cards.flatMap((c) => (c && c.cubesPlaced > 0 ? [c.cardId] : []))
    ]
      .map((id) => cardById(id).name)
      .join(', ');
</script>

<svelte:window onkeydown={(e) => e.key === 'Escape' && onclose()} />

<div class="backdrop" role="presentation" onclick={onclose}></div>
<div class="sheet" role="dialog" aria-modal="true" aria-label="Final score">
  <p class="over">The game is over</p>
  <h2 class:lost={!won && !shared && !hotseat}>{headline}</h2>
  {#if showTieBreak}
    <p class="tie">
      Tied on points: the most animal cubes placed wins ({tieBreakList}).
    </p>
  {/if}

  <div class="pad">
    <div class="line head" style="--cols: {numPlayers}">
      <span></span>
      {#each order as p (p)}
        <span class="who" class:winner={winners.includes(p)} class:is-me={!hotseat && p === me}>
          <span class="dot" style="background-color: {playerColor(p, numPlayers, labelSeat)}"
          ></span>
          <span class="who-text">{playerName(p, numPlayers, labelSeat, names)}</span>
        </span>
      {/each}
    </div>
    {#each SCORE_ROWS as row (row.key)}
      <div class="line" style="--cols: {numPlayers}">
        <span class="label">
          <svg viewBox="-12 -12 24 24" aria-hidden="true">
            {#if row.color}
              <ellipse cx="0" cy="3" rx="10" ry="8" fill={TOKENS[row.color].side} />
              <ellipse cx="0" cy="-1" rx="10" ry="8" fill={TOKENS[row.color].top} />
            {:else}
              <path d="M0,-9 l9,4.2 l-9,4.2 l-9,-4.2 z" fill={CUBE.top} />
              <path d="M-9,-4.8 l9,4.2 v9.4 l-9,-4.2 z" fill={CUBE.left} />
              <path d="M9,-4.8 l-9,4.2 v9.4 l9,-4.2 z" fill={CUBE.right} />
            {/if}
          </svg>
          {row.label}
        </span>
        {#each order as p (p)}
          <span class="num" class:is-me={!hotseat && p === me}>{scores[p]?.[row.key] ?? 0}</span>
        {/each}
      </div>
    {/each}
    <div class="line total" style="--cols: {numPlayers}">
      <span class="label">Total</span>
      {#each order as p (p)}
        <span class="num" class:winner={winners.includes(p)} class:is-me={!hotseat && p === me}>
          {scores[p]?.total ?? 0}
        </span>
      {/each}
    </div>
  </div>

  {#if me >= 0 && players[me] && animals(players[me])}
    <p class="animals">
      Your animals: {animals(players[me])}
    </p>
  {/if}

  <footer>
    <button class="btn ghost" onclick={onclose}>Look at the boards</button>
    {#if canRematch}
      <button class="btn primary" onclick={onagain}>Play again</button>
    {:else if waitingMessage}
      <span class="waiting-note">{waitingMessage}</span>
    {/if}
  </footer>
</div>

<style>
  .backdrop {
    position: fixed;
    inset: 0;
    z-index: 50;
    background: rgba(47, 33, 25, 0.6);
  }

  .sheet {
    position: fixed;
    z-index: 51;
    left: 50%;
    top: 50%;
    translate: -50% -50%;
    width: min(540px, calc(100vw - 24px));
    max-height: calc(100dvh - 24px);
    overflow: auto;
    padding: 22px 24px 24px;
    border-radius: 22px;
    background: var(--cream);
    text-align: center;
    box-shadow:
      inset 0 0 0 2px rgba(74, 44, 16, 0.14),
      0 24px 60px rgba(47, 33, 25, 0.5);
    animation: rise 360ms cubic-bezier(0.3, 1.3, 0.5, 1) both;
  }

  @keyframes rise {
    from {
      opacity: 0;
      translate: -50% -44%;
    }
  }

  .over {
    margin: 0;
    color: var(--ink-soft);
    font: 400 1.1rem var(--font-hand);
  }

  h2 {
    margin: 0 0 10px;
    color: var(--teal-deep);
    font: 900 clamp(2.1rem, 7vw, 3rem) / 1.05 var(--font-display);
    letter-spacing: 0.04em;
    text-transform: uppercase;
  }

  h2.lost {
    color: var(--berry);
  }

  .tie {
    margin: 0 0 10px;
    font-size: 0.9rem;
  }

  .pad {
    display: grid;
    gap: 3px;
    text-align: left;
  }

  .line {
    display: grid;
    grid-template-columns: minmax(70px, 1fr) repeat(var(--cols, 2), minmax(2.8rem, 4.6rem));
    align-items: center;
    column-gap: 4px;
    padding: 3px 6px;
  }

  .who {
    color: var(--ink-soft);
    font: 400 1.05rem var(--font-hand);
    display: flex;
    align-items: center;
    justify-content: center;
    gap: 4px;
    text-align: center;
    padding: 2px 4px;
    border-radius: 6px;
  }

  .who.is-me {
    background: rgba(31, 107, 117, 0.1);
    color: var(--teal-deep);
    font-weight: 600;
  }

  .who.winner {
    font-weight: 700;
  }

  .dot {
    width: 7px;
    height: 7px;
    border-radius: 50%;
    flex: none;
  }

  .who-text {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .label {
    display: flex;
    align-items: center;
    gap: 10px;
    font-weight: 600;
    white-space: nowrap;
  }

  .label svg {
    width: 22px;
    height: 22px;
    flex: none;
  }

  .num {
    font: 400 1.4rem / 1.1 var(--font-display);
    text-align: center;
    font-variant-numeric: tabular-nums;
    padding: 2px 0;
    border-radius: 4px;
  }

  .num.is-me {
    background: rgba(31, 107, 117, 0.07);
    color: var(--bark);
    font-weight: 600;
  }

  .total {
    margin-top: 6px;
    padding-top: 8px;
    border-top: 2px dashed rgba(74, 44, 16, 0.25);
  }

  .total .label {
    font: 400 1.3rem var(--font-display);
    letter-spacing: 0.04em;
    text-transform: uppercase;
  }

  .total .num {
    font-size: 2rem;
  }

  .total .num.winner {
    color: var(--teal-deep);
  }

  .animals {
    margin: 12px 0 0;
    color: var(--ink-soft);
    font-size: 0.85rem;
  }

  .waiting-note {
    font: 400 1.05rem var(--font-hand);
    color: var(--ink-soft);
    padding: 8px 16px;
    align-self: center;
  }

  footer {
    display: flex;
    justify-content: center;
    gap: 12px;
    margin-top: 18px;
  }

  @media (max-width: 480px) {
    .sheet {
      padding: 16px 12px 18px;
      border-radius: 18px;
      width: calc(100vw - 16px);
    }

    .line {
      grid-template-columns: minmax(60px, 1fr) repeat(var(--cols, 2), minmax(2.1rem, 3.4rem));
      padding: 2px 3px;
      column-gap: 2px;
    }

    .label {
      gap: 6px;
      font-size: 0.85rem;
    }

    .label svg {
      width: 18px;
      height: 18px;
    }

    .num {
      font-size: 1.15rem;
    }

    .total .num {
      font-size: 1.5rem;
    }

    footer {
      flex-direction: column;
      gap: 8px;
    }

    footer :global(.btn) {
      width: 100%;
    }
  }
</style>
