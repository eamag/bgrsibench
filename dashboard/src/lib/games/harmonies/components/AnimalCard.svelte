<script lang="ts">
  // An animal card: picture, the track of cubes and points down the right edge (coloured like
  // the token the cube goes on), and the habitat pattern at the bottom.
  import type { CardDef } from '../engine';
  import { cardArt, CUBE, TOKENS } from '../game/theme';

  import HabitatArt from './HabitatArt.svelte';

  interface Props {
    card: CardDef;
    /** Cubes already moved from this card to the board. */
    cubesPlaced?: number;
    /** Can be clicked (taken, or chosen to place a cube from). */
    actionable?: boolean;
    /** A cube of this card can be placed right now. */
    ready?: boolean;
    selected?: boolean;
    dimmed?: boolean;
    /** What a click does, for screen readers and the hover hint. */
    hint?: string;
    onclick?: () => void;
  }

  let {
    card,
    cubesPlaced = 0,
    actionable = false,
    ready = false,
    selected = false,
    dimmed = false,
    hint = '',
    onclick
  }: Props = $props();

  const dest = $derived(card.pattern.find((p) => p.is_cube_dest) ?? card.pattern[0]);
  const stripe = $derived(TOKENS[dest.color]);
  const art = $derived(cardArt(card));
  const name = $derived(card.name);
  /** Track from the top of the card down: highest points first. Cubes leave from the bottom. */
  const track = $derived(
    card.points_track
      .map((points, i) => ({
        points,
        covered: i >= cubesPlaced,
        scoring: i === cubesPlaced - 1
      }))
      .reverse()
  );
  const others = $derived([
    ...new Set(card.pattern.filter((p) => !p.is_cube_dest).map((p) => p.color))
  ]);
  const far = $derived(TOKENS[others[0] ?? dest.color]);
  const mid = $derived(TOKENS[others[1] ?? others[0] ?? dest.color]);
  const shape = $derived(card.id % 3);
</script>

<button
  type="button"
  class="card"
  class:actionable
  class:interactive={actionable || !!onclick}
  class:ready
  class:selected
  class:dimmed
  disabled={!actionable && !onclick}
  title={hint || name}
  aria-label="{name}. {hint}"
  {onclick}
>
  <svg class="scene" viewBox="0 0 100 150" preserveAspectRatio="none" aria-hidden="true">
    <defs>
      <linearGradient id="sky-{card.id}" x1="0" y1="0" x2="0" y2="1">
        <stop offset="0" stop-color={art.sky[0]} />
        <stop offset="1" stop-color={art.sky[1]} />
      </linearGradient>
    </defs>
    <rect width="100" height="150" fill="url(#sky-{card.id})" />
    <circle cx={shape === 1 ? 24 : 74} cy="22" r="11" fill="#fff8dc" opacity="0.85" />
    <g opacity="0.9">
      {#if shape === 0}
        <path d="M-5,78 Q22,48 48,70 T105,58 V150 H-5 Z" fill={far.top} opacity="0.55" />
        <path d="M-5,96 Q30,74 58,92 T105,84 V150 H-5 Z" fill={mid.top} opacity="0.75" />
      {:else if shape === 1}
        <path
          d="M-5,70 L18,46 L34,66 L56,38 L78,68 L105,52 V150 H-5 Z"
          fill={far.top}
          opacity="0.55"
        />
        <path d="M-5,98 Q26,82 50,94 T105,88 V150 H-5 Z" fill={mid.top} opacity="0.75" />
      {:else}
        <path d="M-5,66 Q30,58 52,74 T105,70 V150 H-5 Z" fill={far.top} opacity="0.55" />
        <path d="M-5,100 Q20,78 44,96 T105,80 V150 H-5 Z" fill={mid.top} opacity="0.75" />
      {/if}
    </g>
    <path d="M-5,112 Q28,100 52,108 T105,104 V150 H-5 Z" fill={stripe.side} />
    <path d="M-5,122 Q40,112 105,120 V150 H-5 Z" fill="#2a1c14" opacity="0.5" />
  </svg>

  <span class="animal" aria-hidden="true">{art.emoji}</span>
  <span class="name">{name}</span>

  <span class="track" style:--stripe={stripe.top} style:--stripe-dark={stripe.side}>
    {#each track as slot, i (i)}
      <span class="slot" class:scoring={slot.scoring}>
        <svg viewBox="-12 -12 24 24" class="pip" class:covered={slot.covered} aria-hidden="true">
          {#if slot.covered}
            <path d="M0,-9 l9,4.2 l-9,4.2 l-9,-4.2 z" fill={CUBE.top} />
            <path d="M-9,-4.8 l9,4.2 v9.4 l-9,-4.2 z" fill={CUBE.left} />
            <path d="M9,-4.8 l-9,4.2 v9.4 l9,-4.2 z" fill={CUBE.right} />
          {:else}
            <path d="M0,-8 l8,3.8 v8.4 l-8,3.8 l-8,-3.8 v-8.4 z" fill="rgba(0,0,0,0.28)" />
          {/if}
        </svg>
        <span class="points">{slot.points}</span>
      </span>
    {/each}
  </span>

  <span class="pattern"><HabitatArt pattern={card.pattern} /></span>
</button>

<style>
  .card {
    position: relative;
    display: block;
    width: 100%;
    aspect-ratio: 5 / 7.4;
    padding: 0;
    border: 0;
    border-radius: 7% / 4.8%;
    overflow: hidden;
    background: #2a1c14;
    box-shadow: var(--shadow-card);
    container-type: inline-size;
    text-align: left;
    cursor: default;
    transition:
      translate 140ms,
      box-shadow 140ms,
      filter 140ms;
  }

  .card:disabled {
    color: inherit;
  }

  .scene {
    position: absolute;
    inset: 0;
    width: 100%;
    height: 100%;
  }

  /* Model cards: the picture fills the card; title, track and footprint sit on top of it. */
  .animal {
    position: absolute;
    left: 0;
    right: 21%;
    top: 13%;
    font-size: 31cqw;
    line-height: 1;
    text-align: center;
    filter: drop-shadow(0 0.04em 0 rgba(255, 255, 255, 0.7))
      drop-shadow(0 0.1em 0.08em rgba(42, 28, 20, 0.35));
  }

  .name {
    position: absolute;
    left: 6%;
    top: 4%;
    right: 24%;
    color: #3a2a1c;
    font: 400 10.5cqw / 1 var(--font-display);
    letter-spacing: 0.02em;
    text-shadow: 0 1px 0 rgba(255, 255, 255, 0.55);
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }

  .track {
    position: absolute;
    top: 0;
    right: 0;
    bottom: 0;
    width: 21%;
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 2.5cqw;
    padding-top: 5cqw;
    background: linear-gradient(var(--stripe), var(--stripe-dark));
    box-shadow: -1px 0 0 rgba(0, 0, 0, 0.18);
  }

  .slot {
    display: flex;
    flex-direction: column;
    align-items: center;
    width: 100%;
  }

  .pip {
    width: 15cqw;
    height: 15cqw;
    filter: drop-shadow(0 1px 1px rgba(0, 0, 0, 0.3));
  }

  .pip:not(.covered) {
    filter: none;
  }

  .points {
    margin-top: -1cqw;
    min-width: 13cqw;
    padding: 0 1.5cqw;
    border-radius: 3cqw;
    color: #fff;
    font: 400 11cqw / 1.15 var(--font-display);
    text-align: center;
    text-shadow: 0 1px 0 rgba(0, 0, 0, 0.3);
  }

  .slot.scoring .points {
    background: #fff6dc;
    color: #33241a;
    text-shadow: none;
  }

  .pattern {
    position: absolute;
    left: 2%;
    right: 23%;
    bottom: 2%;
    height: 42%;
    display: flex;
    align-items: flex-end;
    justify-content: center;
    pointer-events: none;
  }

  .pattern :global(svg) {
    width: 100%;
    max-width: 100%;
    height: 100%;
  }

  .card.actionable,
  .card.interactive {
    cursor: pointer;
  }

  .card.actionable:hover,
  .card.actionable:focus-visible,
  .card.interactive:hover,
  .card.interactive:focus-visible {
    translate: 0 -4px;
    box-shadow:
      0 0 0 3px #fff6dc,
      0 12px 20px rgba(74, 44, 16, 0.32);
  }

  .card.ready {
    box-shadow:
      0 0 0 3px var(--cube),
      var(--shadow-card);
    animation: ready 1.7s ease-in-out infinite;
  }

  .card.selected {
    translate: 0 -6px;
    box-shadow:
      0 0 0 4px var(--cube),
      0 14px 22px rgba(74, 44, 16, 0.32);
    animation: none;
  }

  .card.dimmed {
    filter: saturate(0.55) brightness(0.92);
  }

  @keyframes ready {
    50% {
      box-shadow:
        0 0 0 6px rgba(226, 118, 44, 0.45),
        var(--shadow-card);
    }
  }
</style>
