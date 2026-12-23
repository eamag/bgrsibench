<script lang="ts">
  // The coach: a card that sits next to whatever it is talking about, rings around those
  // things, and (for explanations) a soft dimming of everything else.
  import type { Color } from '../engine';
  import TokenChip from '../components/TokenChip.svelte';
  import type { Guide } from './guide.svelte';
  import { type Anchor } from './script';

  interface Props {
    guide: Guide;
    onexit: () => void;
    /** Leave the tutorial and start a real game. */
    onplay: () => void;
  }

  let { guide, onexit, onplay }: Props = $props();

  interface Box {
    x: number;
    y: number;
    w: number;
    h: number;
    /** A space of the board (drawn as a round marker rather than a frame). */
    hex?: boolean;
  }

  const step = $derived(guide.step);
  const anchors = $derived(guide.anchors);
  /** The learner is about to click something: point at it instead of dimming the table. */
  const acting = $derived(
    step.kind !== 'explain' &&
      step.kind !== 'finish' &&
      step.kind !== 'rival' &&
      guide.phase === 'doing'
  );
  /** The table is being watched (the rival plays): no dimming either. */
  const watching = $derived(step.kind === 'rival' && guide.phase !== 'done');
  const centered = $derived(step.kind === 'finish' || anchors.length === 0);

  let targets = $state.raw<Box[]>([]);
  /** The learner's board and hand, kept clear whenever the coach talks about a space. */
  let keepClear = $state.raw<Box | null>(null);
  let viewport = $state.raw({ w: 1280, h: 800 });
  let cardSize = $state.raw({ w: 360, h: 220 });
  let cardEl = $state<HTMLElement | null>(null);
  let shaking = $state(false);

  function selector(anchor: Anchor): string {
    if (typeof anchor === 'string') return `[data-coach="${anchor}"]`;
    return `[data-coach="my-board"] [data-hex="${anchor.hex}"]`;
  }

  function measure() {
    const next: Box[] = [];
    for (const anchor of anchors) {
      const el = document.querySelector(selector(anchor));
      if (!el) continue;
      const r = el.getBoundingClientRect();
      if (r.width === 0) continue;
      const hex = typeof anchor !== 'string';
      const pad = hex ? 4 : 8;
      next.push({
        x: r.x - pad,
        y: r.y - pad,
        w: r.width + 2 * pad,
        h: r.height + 2 * pad,
        hex
      });
    }
    let clear: Box | null = null;
    if (next.some((t) => t.hex)) {
      const board = document.querySelector('[data-coach="my-board"]')?.getBoundingClientRect();
      const tray = document.querySelector('[data-coach="tray"]')?.getBoundingClientRect();
      if (board) {
        const x0 = Math.min(board.x, tray?.x ?? board.x);
        clear = { x: x0, y: board.y, w: board.right - x0, h: board.height };
      }
    }
    if (JSON.stringify(clear) !== JSON.stringify(keepClear)) keepClear = clear;
    const same =
      next.length === targets.length &&
      next.every((b, i) => {
        const t = targets[i];
        return (
          Math.abs(b.x - t.x) + Math.abs(b.y - t.y) + Math.abs(b.w - t.w) + Math.abs(b.h - t.h) < 1
        );
      });
    if (!same) targets = next;
    if (viewport.w !== window.innerWidth || viewport.h !== window.innerHeight) {
      viewport = { w: window.innerWidth, h: window.innerHeight };
    }
    if (cardEl) {
      const r = cardEl.getBoundingClientRect();
      if (Math.abs(r.width - cardSize.w) + Math.abs(r.height - cardSize.h) > 1) {
        cardSize = { w: r.width, h: r.height };
      }
    }
  }

  // The table moves (animations, resizes, scripted turns), so keep measuring while open.
  $effect(() => {
    void anchors;
    measure();
    const timer = setInterval(measure, 120);
    return () => clearInterval(timer);
  });

  $effect(() => {
    if (guide.shake === 0) return;
    shaking = true;
    const timer = setTimeout(() => (shaking = false), 420);
    return () => clearTimeout(timer);
  });

  function unionOf(boxes: Box[]): Box | null {
    if (boxes.length === 0) return null;
    const x0 = Math.min(...boxes.map((t) => t.x));
    const y0 = Math.min(...boxes.map((t) => t.y));
    const x1 = Math.max(...boxes.map((t) => t.x + t.w));
    const y1 = Math.max(...boxes.map((t) => t.y + t.h));
    return { x: x0, y: y0, w: x1 - x0, h: y1 - y0 };
  }

  /** What the card is placed around: the targets, widened to the whole board for spaces. */
  const union = $derived(unionOf(keepClear ? [...targets, keepClear] : targets));
  const focus = $derived(unionOf(targets));
  /** Explanations dim the table except these areas. */
  const holes = $derived(keepClear ? [...targets.filter((t) => !t.hex), keepClear] : targets);

  /** Puts the card beside the targets, on whichever side has room, never over them. */
  const place = $derived.by(() => {
    const { w: vw, h: vh } = viewport;
    const { w, h } = cardSize;
    const margin = 14;
    const gap = 22;
    const clampX = (x: number) => Math.max(margin, Math.min(x, vw - w - margin));
    const clampY = (y: number) => Math.max(margin, Math.min(y, vh - h - margin));
    if (centered || !union) return { x: (vw - w) / 2, y: (vh - h) / 2, side: 'none' as const };
    const cx = (focus ?? union).x + (focus ?? union).w / 2;
    const cy = (focus ?? union).y + (focus ?? union).h / 2;
    const options = [
      {
        side: 'right' as const,
        x: union.x + union.w + gap,
        y: clampY(cy - h / 2),
        room: vw - (union.x + union.w) - gap - w
      },
      {
        side: 'left' as const,
        x: union.x - gap - w,
        y: clampY(cy - h / 2),
        room: union.x - gap - w
      },
      {
        side: 'below' as const,
        x: clampX(cx - w / 2),
        y: union.y + union.h + gap,
        room: vh - (union.y + union.h) - gap - h
      },
      {
        side: 'above' as const,
        x: clampX(cx - w / 2),
        y: union.y - gap - h,
        room: union.y - gap - h
      }
    ];
    const wanted = step.side ? options.find((o) => o.side === step.side && o.room >= margin) : null;
    const best =
      wanted ?? options.find((o) => o.room >= margin) ?? options.sort((a, b) => b.room - a.room)[0];
    return { x: clampX(best.x), y: clampY(best.y), side: best.side };
  });

  type Piece =
    { kind: 'text' | 'bold'; text: string } | { kind: 'token'; layers: Color[]; cube: boolean };

  /** `**bold**`, and `{Brown+Green}` or `{Yellow}` or `{Grey+cube}` for little token pictures. */
  function pieces(text: string): Piece[] {
    return text
      .split(/(\*\*[^*]+\*\*|\{[^}]+\})/g)
      .filter(Boolean)
      .map((part): Piece => {
        if (part.startsWith('**')) return { kind: 'bold', text: part.slice(2, -2) };
        if (part.startsWith('{')) {
          const names = part.slice(1, -1).split('+');
          return {
            kind: 'token',
            layers: names.filter((n) => n !== 'cube') as Color[],
            cube: names.includes('cube')
          };
        }
        return { kind: 'text', text: part };
      });
  }

  function onkeydown(event: KeyboardEvent) {
    if ((event.key === 'Enter' || event.key === 'ArrowRight') && guide.canNext) {
      event.preventDefault();
      guide.next();
    }
  }
</script>

<svelte:window {onkeydown} />

<div class="coach">
  {#if !acting && !watching && !centered}
    <svg class="veil" width={viewport.w} height={viewport.h} aria-hidden="true">
      <defs>
        <mask id="coach-holes">
          <rect width="100%" height="100%" fill="#fff" />
          {#each holes as t, i (i)}
            <rect x={t.x} y={t.y} width={t.w} height={t.h} rx="18" fill="#000" />
          {/each}
        </mask>
      </defs>
      <rect width="100%" height="100%" mask="url(#coach-holes)" />
    </svg>
  {:else if centered}
    <div class="veil solid"></div>
  {/if}

  {#each targets as t, i (i)}
    <div
      class="ring"
      class:acting
      class:hex={t.hex}
      style:left="{t.x}px"
      style:top="{t.y}px"
      style:width="{t.w}px"
      style:height="{t.h}px"
    >
      {#if acting}<span class="pointer" aria-hidden="true"></span>{/if}
    </div>
  {/each}

  <section
    class="card"
    class:shaking
    class:finish={step.kind === 'finish'}
    bind:this={cardEl}
    style:left="{place.x}px"
    style:top="{place.y}px"
    aria-live="polite"
  >
    <header>
      <span class="brush">{guide.script.chapters[guide.chapterIndex]?.title}</span>
      <span class="count">{guide.index + 1} / {guide.total}</span>
    </header>
    {#if step.intro && guide.phase !== 'done'}<p class="intro">
        {step.intro}
      </p>{/if}
    <h2>
      {guide.phase === 'done' && step.doneTitle ? step.doneTitle : step.title}
    </h2>
    <p class="body">
      {#each pieces(guide.body) as piece, i (i)}
        {#if piece.kind === 'bold'}<strong>{piece.text}</strong>
        {:else if piece.kind === 'token'}<span class="tok">
            <TokenChip layers={piece.layers} cube={piece.cube} size={17} />
          </span>
        {:else}{piece.text}{/if}
      {/each}
    </p>
    {#if guide.hint}
      <p class="hint">{guide.hint}</p>
    {/if}
    <footer>
      {#if step.kind === 'finish'}
        <button class="btn ghost small" onclick={() => guide.gotoChapter(0)}>Replay</button>
        <button class="btn primary" onclick={onplay}>Play a game</button>
      {:else}
        <button class="skip" onclick={onexit}>Leave tutorial</button>
        {#if guide.canNext}
          <button class="btn primary small" onclick={() => guide.next()}>Next</button>
        {:else if guide.phase === 'playing' && step.kind === 'rival'}
          <span class="wait">Rival is playing…</span>
        {:else if acting}
          <span class="wait">Your move</span>
        {/if}
      {/if}
    </footer>
  </section>
</div>

<style>
  .coach {
    position: fixed;
    inset: 0;
    z-index: 40;
    pointer-events: none;
  }

  .veil {
    position: absolute;
    inset: 0;
    fill: rgba(47, 33, 25, 0.5);
    transition: opacity 200ms;
  }

  .veil.solid {
    background: rgba(47, 33, 25, 0.55);
    pointer-events: auto;
  }

  .ring {
    position: absolute;
    border-radius: 18px;
    box-shadow: 0 0 0 3px var(--cream);
    transition:
      left 180ms,
      top 180ms,
      width 180ms,
      height 180ms;
  }

  .ring.acting {
    box-shadow:
      0 0 0 3px var(--honey),
      0 0 0 7px rgba(243, 168, 59, 0.3);
    animation: ring 1.3s ease-in-out infinite;
  }

  .ring.hex {
    border-radius: 50%;
    box-shadow: 0 0 0 3px var(--cream);
  }

  .ring.hex.acting {
    box-shadow: none;
    animation: none;
  }

  .pointer {
    position: absolute;
    left: 50%;
    top: -26px;
    width: 22px;
    height: 22px;
    margin-left: -11px;
    background: var(--honey);
    clip-path: polygon(50% 100%, 0 30%, 30% 30%, 30% 0, 70% 0, 70% 30%, 100% 30%);
    filter: drop-shadow(0 2px 0 rgba(74, 44, 16, 0.4));
    animation: bob 0.9s ease-in-out infinite;
  }

  @keyframes ring {
    50% {
      box-shadow:
        0 0 0 3px var(--honey),
        0 0 0 12px rgba(243, 168, 59, 0);
    }
  }

  @keyframes bob {
    50% {
      translate: 0 -7px;
    }
  }

  .card {
    position: absolute;
    width: min(370px, calc(100vw - 28px));
    padding: 14px 18px 14px;
    border-radius: 18px;
    background: var(--cream);
    box-shadow:
      inset 0 0 0 2px rgba(74, 44, 16, 0.14),
      0 4px 0 rgba(74, 44, 16, 0.3),
      0 18px 40px rgba(47, 33, 25, 0.35);
    pointer-events: auto;
    transition:
      left 260ms cubic-bezier(0.3, 1.1, 0.5, 1),
      top 260ms cubic-bezier(0.3, 1.1, 0.5, 1);
  }

  .card.finish {
    width: min(460px, calc(100vw - 28px));
    text-align: center;
  }

  .card.shaking {
    animation: shake 400ms;
  }

  @keyframes shake {
    20%,
    60% {
      translate: -7px 0;
    }
    40%,
    80% {
      translate: 7px 0;
    }
  }

  header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 10px;
    margin-left: -6px;
  }

  .count {
    color: var(--ink-faint);
    font: 400 0.95rem var(--font-hand);
  }

  .intro {
    margin: 8px 0 -4px;
    color: var(--teal-deep);
    font: 400 1.05rem var(--font-hand);
  }

  h2 {
    margin: 8px 0 4px;
    font: 400 1.7rem / 1.1 var(--font-display);
    letter-spacing: 0.02em;
  }

  .finish h2 {
    font-size: 2.3rem;
  }

  .body {
    margin: 0;
    font-size: 0.97rem;
    line-height: 1.55;
    white-space: pre-line;
  }

  .body strong {
    font-weight: 700;
  }

  .tok {
    display: inline-block;
    margin: 0 1px;
    vertical-align: -3px;
  }

  .hint {
    margin: 10px 0 0;
    padding: 7px 12px;
    border-radius: 12px;
    background: var(--honey);
    color: var(--ink);
    font-size: 0.9rem;
    font-weight: 600;
  }

  footer {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    margin-top: 12px;
  }

  .finish footer {
    justify-content: center;
  }

  .skip {
    padding: 0;
    border: 0;
    background: none;
    color: var(--ink-faint);
    font-size: 0.82rem;
    text-decoration: underline;
    cursor: pointer;
  }

  .skip:hover {
    color: var(--ink);
  }

  .wait {
    color: var(--teal-deep);
    font: 400 1.05rem var(--font-hand);
  }
</style>
