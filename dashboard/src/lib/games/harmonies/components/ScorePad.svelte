<script lang="ts">
  // The score sheet, kept up to date all game long. Pointing at a row shows on the board
  // where those points come from.
  import type { ScoreBreakdown } from '../engine';
  import type { ScoreKey } from '../game/theme';

  import { GAME, SCORE_ROWS, TOKENS, CUBE, playerName, playerColor } from '../game/theme';

  interface Props {
    scores: ScoreBreakdown[];
    /** Index of the human player's column. */
    me?: number | null;
    names?: (string | null | undefined)[] | null;
    numPlayers?: number;
    watchedRival?: number;
    pinnedRival?: number | null;
    onpinrival?: (seat: number) => void;
    focus?: ScoreKey | null;
    pinned?: ScoreKey | null;
    onfocus?: (key: ScoreKey | null) => void;
    ontogglepin?: (key: ScoreKey) => void;
  }

  let {
    scores,
    me = 0,
    names = null,
    numPlayers,
    watchedRival,
    pinnedRival = null,
    onpinrival,
    focus = null,
    pinned = null,
    onfocus,
    ontogglepin
  }: Props = $props();

  const count = $derived(numPlayers ?? scores.length ?? 2);
  const seats = $derived(Array.from({ length: count }, (_, i) => i));
</script>

<div class="pad" data-coach="score" style="--cols: {count}">
  <div class="head">
    <span></span>
    {#each seats as p (p)}
      {#if me !== null && me !== -1 && p === me}
        <span class="who is-me" class:watched={p === watchedRival}>
          <span class="who-name">{GAME.you}</span>
        </span>
      {:else}
        <button
          type="button"
          class="who-btn"
          class:watched={p === watchedRival}
          class:pinned={p === pinnedRival}
          onclick={() => onpinrival?.(p)}
          title={p === pinnedRival
            ? `Unpin ${playerName(p, count, me, names)}`
            : `Pin ${playerName(p, count, me, names)}`}
          aria-pressed={p === pinnedRival}
        >
          <span class="dot" style="background-color: {playerColor(p, count, me)}"></span>
          <span class="who-name">{playerName(p, count, me, names)}</span>
          {#if p === pinnedRival}
            <span class="pin-mark" aria-hidden="true">📌</span>
          {/if}
        </button>
      {/if}
    {/each}
  </div>
  {#each SCORE_ROWS as row (row.key)}
    <button
      type="button"
      class="row"
      class:focus={focus === row.key || pinned === row.key}
      class:pinned={pinned === row.key}
      data-coach="score-{row.key}"
      onclick={() => ontogglepin?.(row.key)}
      onpointerenter={() => onfocus?.(row.key)}
      onpointerleave={() => onfocus?.(null)}
      onfocus={() => onfocus?.(row.key)}
      onblur={() => onfocus?.(null)}
    >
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
      {#each seats as p (p)}
        <span class="num" class:other={p !== me} class:watched={p === watchedRival}>
          {scores[p]?.[row.key] ?? 0}
        </span>
      {/each}
    </button>
  {/each}
  <div class="total">
    <span class="label">Total</span>
    {#each seats as p (p)}
      <span class="num" class:other={p !== me} class:watched={p === watchedRival}>
        {scores[p]?.total ?? 0}
      </span>
    {/each}
  </div>
</div>

<style>
  .pad {
    display: grid;
    /* One column grid for the whole sheet, so every row's numbers line up. */
    grid-template-columns: max-content repeat(var(--cols, 2), minmax(20px, 1fr));
    gap: 2px;
    padding: 8px 8px 10px;
    border-radius: 14px;
    background: var(--cream);
    box-shadow:
      inset 0 0 0 2px rgba(74, 44, 16, 0.12),
      0 3px 0 rgba(74, 44, 16, 0.18);
  }

  .head,
  .row,
  .total {
    display: grid;
    grid-column: 1 / -1;
    grid-template-columns: subgrid;
    align-items: center;
    column-gap: 2px;
  }

  .who {
    color: var(--ink-soft);
    font: 400 0.85rem var(--font-hand);
    text-align: center;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
    padding: 2px 1px;
    border-radius: 4px;
  }

  .who.is-me {
    color: var(--teal-deep);
    font-weight: 600;
  }

  .who-btn {
    display: flex;
    align-items: center;
    justify-content: center;
    gap: 2px;
    padding: 2px 1px;
    border: 0;
    border-radius: 4px;
    background: transparent;
    color: var(--ink-soft);
    font: 400 0.85rem var(--font-hand);
    cursor: pointer;
    white-space: nowrap;
    overflow: hidden;
    transition:
      background-color 120ms ease,
      color 120ms ease;
  }

  .who-btn:hover {
    background: rgba(0, 0, 0, 0.05);
    color: var(--ink);
  }

  .who-btn.watched {
    background: rgba(0, 0, 0, 0.06);
    font-weight: 600;
    color: var(--bark);
  }

  .who-btn.pinned {
    box-shadow: inset 0 0 0 1.5px var(--teal);
  }

  .dot {
    width: 6px;
    height: 6px;
    border-radius: 50%;
    flex: none;
  }

  .who-name {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .pin-mark {
    font-size: 0.65rem;
    line-height: 1;
    margin-left: -1px;
  }

  .row {
    padding: 2px 4px;
    border: 0;
    border-radius: 6px;
    background: transparent;
    text-align: left;
    cursor: pointer;
    transition: background-color 120ms ease;
  }

  .row:hover,
  .row.focus {
    background: var(--honey-soft);
  }

  .row.pinned {
    background: var(--honey-soft);
    box-shadow: inset 0 0 0 2px var(--teal);
  }

  .label {
    display: flex;
    align-items: center;
    gap: 5px;
    font-weight: 600;
    font-size: 0.8rem;
    white-space: nowrap;
  }

  .label svg {
    width: 16px;
    height: 16px;
    flex: none;
  }

  .num {
    font: 400 1.15rem / 1.1 var(--font-display);
    text-align: center;
    font-variant-numeric: tabular-nums;
    border-radius: 3px;
    padding: 1px 0;
  }

  .num.other {
    color: var(--ink-faint);
  }

  .num.watched {
    background: rgba(74, 44, 16, 0.06);
    color: var(--bark);
    font-weight: 600;
  }

  .total {
    margin-top: 4px;
    padding: 5px 4px 0;
    border-top: 2px dashed rgba(74, 44, 16, 0.22);
  }

  .total .label {
    font: 400 1.1rem var(--font-display);
    letter-spacing: 0.03em;
    text-transform: uppercase;
  }

  .total .num {
    font-size: 1.4rem;
  }

  .total .num.watched {
    background: rgba(74, 44, 16, 0.07);
    color: var(--bark);
  }
</style>
