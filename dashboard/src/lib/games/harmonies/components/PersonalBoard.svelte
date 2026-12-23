<script lang="ts" module>
  import type { BoardSide } from '../skins/edition';
  import { boardLayout } from '../game/hexgrid';

  export interface Badge {
    hex: number;
    text: string;
    tone: 'good' | 'none';
  }

  const R = 50;
  const PAD = { x: 34, top: 44, bottom: 46 };

  /** Width / height of the drawn board, for sizing its container. */
  export function boardAspect(side: BoardSide): number {
    const layout = boardLayout(side);
    return (layout.width * R + 2 * PAD.x + 12) / (layout.height * R + PAD.top + PAD.bottom + 20);
  }
</script>

<script lang="ts">
  // A personal board: the printed board, the token stacks on it, and (for the player's own
  // board) the spaces that can be clicked right now.
  import type { Color, Stack } from '../engine';
  import { hexPoints } from '../game/hexgrid';
  import StackArt from './StackArt.svelte';

  interface Props {
    side: BoardSide;
    stacks: Stack[];
    /** Spaces that accept the held token. */
    placeable?: number[];
    /** Spaces that accept a cube of the chosen card. */
    cubeTargets?: number[];
    /** Colour of the held token, previewed on the hovered space. */
    ghost?: Color | null;
    /** Spaces to outline (a habitat, a scoring group, a tutorial pointer). */
    outlined?: number[];
    /** Line through spaces (the river). */
    path?: number[];
    badges?: Badge[];
    /** Space of the last token or cube placed, with a key that changes on every placement. */
    dropHex?: number | null;
    dropKey?: number | null;
    dropIsCube?: boolean;
    interactive?: boolean;
    compact?: boolean;
    label?: string;
    onhex?: (hex: number) => void;
    onhover?: (hex: number | null) => void;
  }

  let {
    side,
    stacks,
    placeable = [],
    cubeTargets = [],
    ghost = null,
    outlined = [],
    path = [],
    badges = [],
    dropHex = null,
    dropKey = null,
    dropIsCube = false,
    interactive = false,
    compact = false,
    label = 'Personal board',
    onhex,
    onhover
  }: Props = $props();

  const TOKEN_R = R * 0.66;
  const THICK = TOKEN_R * 0.34;
  const layout = $derived(boardLayout(side));
  const w = $derived(layout.width * R);
  const h = $derived(layout.height * R);
  // Spaces further down are drawn later so their stacks overlap the ones behind.
  const cells = $derived(
    layout.cells
      .map((c) => ({ ...c, px: c.x * R, py: c.y * R }))
      .sort((a, b) => a.py - b.py || a.px - b.px)
  );
  const byIndex = $derived(new Map(cells.map((c) => [c.index, c])));
  let hovered = $state<number | null>(null);

  const placeSet = $derived(new Set(placeable));
  const cubeSet = $derived(new Set(cubeTargets));
  const outlineSet = $derived(new Set(outlined));
  const pathD = $derived(
    path
      .map((hex) => byIndex.get(hex))
      .filter((c) => c !== undefined)
      .map((c, i) => `${i ? 'L' : 'M'}${c.px},${c.py - THICK * 0.5}`)
      .join(' ')
  );

  function hover(hex: number | null) {
    hovered = hex;
    onhover?.(hex);
  }

  // The board itself: straight top edge, sides sweeping into a rounded bottom.
  const outline = $derived.by(() => {
    const x0 = -PAD.x;
    const x1 = w + PAD.x;
    const y0 = -PAD.top;
    const y1 = h + PAD.bottom;
    const c = 26;
    const drop = h * 0.56;
    return `M${x0 + c},${y0} H${x1 - c} Q${x1},${y0} ${x1},${y0 + c} V${y0 + drop}
			C${x1},${y1 - 60} ${x1 - w * 0.08},${y1} ${w / 2 + w * 0.3},${y1} H${w / 2 - w * 0.3}
			C${x0 + w * 0.08},${y1} ${x0},${y1 - 60} ${x0},${y0 + drop} V${y0 + c} Q${x0},${y0} ${x0 + c},${y0} Z`;
  });
</script>

<svg
  class="board"
  class:compact
  viewBox="{-PAD.x - 6} {-PAD.top - 8} {w + 2 * PAD.x + 12} {h + PAD.top + PAD.bottom + 20}"
  role="group"
  aria-label={label}
>
  <defs>
    <clipPath id="board-clip-{side}{compact ? 'c' : ''}">
      <path d={outline} />
    </clipPath>
  </defs>

  <path d={outline} fill="#8a6a3c" transform="translate(0 7)" opacity="0.55" />
  <path d={outline} fill="#c9a468" />
  <g clip-path="url(#board-clip-{side}{compact ? 'c' : ''})" class="print">
    <!-- Printed scenery: soft patches of land, two ponds and trails, as on the real board. -->
    <path
      d="M{-PAD.x},{h * 0.1} Q{w * 0.15},{h * 0.18} {w * 0.1},{h * 0.42} T{-PAD.x},{h * 0.8} Z"
      fill="#bd9658"
    />
    <path
      d="M{w + PAD.x},{-PAD.top} L{w * 0.62},{-PAD.top} Q{w * 0.7},{h * 0.12} {w * 0.95},{h *
        0.2} T{w + PAD.x},{h * 0.45} Z"
      fill="#d3b074"
    />
    <path
      d="M{w * 0.2},{h + PAD.bottom} Q{w * 0.4},{h * 0.86} {w * 0.7},{h * 0.94} T{w + PAD.x},{h *
        0.72} V{h + PAD.bottom} Z"
      fill="#b98f52"
    />
    <path
      d="M{-PAD.x + 10},{h * 0.52} q14,-16 34,-8 q10,14 -6,24 q-22,6 -28,-16 z"
      fill="#4fa7a0"
      stroke="#3c8a86"
      stroke-width="2"
    />
    <path
      d="M{w + PAD.x - 44},{h * 0.64} q20,-14 38,-2 q4,16 -14,20 q-22,2 -24,-18 z"
      fill="#4fa7a0"
      stroke="#3c8a86"
      stroke-width="2"
    />
    <g
      fill="none"
      stroke="#e7cf9c"
      stroke-width="2"
      stroke-dasharray="1 7"
      stroke-linecap="round"
      opacity="0.9"
    >
      <path d="M{-PAD.x},{h * 0.3} Q{w * 0.1},{h * 0.2} {w * 0.05},{-PAD.top}" />
      <path d="M{w * 0.75},{-PAD.top} Q{w * 0.85},{h * 0.05} {w + PAD.x},{h * 0.08}" />
      <path d="M{w * 0.1},{h + PAD.bottom} Q{w * 0.2},{h * 0.95} {-PAD.x},{h * 0.88}" />
      <path d="M{w * 0.8},{h + PAD.bottom} Q{w * 0.86},{h * 0.92} {w + PAD.x},{h * 0.86}" />
    </g>
  </g>
  <path d={outline} fill="none" stroke="#a88349" stroke-width="2.5" />

  {#each cells as cell (cell.index)}
    {@const stack = stacks[cell.index] ?? { layers: [], cube: false }}
    {@const canPlace = placeSet.has(cell.index)}
    {@const canCube = cubeSet.has(cell.index)}
    {@const active = interactive && (canPlace || canCube)}
    {@const topY = cell.py + THICK / 2 - stack.layers.length * THICK}
    <!-- svelte-ignore a11y_no_noninteractive_tabindex -->
    <g
      class="cell"
      class:active
      class:empty={stack.layers.length === 0}
      data-hex={cell.index}
      role={active ? 'button' : undefined}
      tabindex={active ? 0 : undefined}
      aria-label={active ? `Space ${cell.index + 1}` : undefined}
      onclick={() => interactive && onhex?.(cell.index)}
      onkeydown={(e) => {
        if (active && (e.key === 'Enter' || e.key === ' ')) {
          e.preventDefault();
          onhex?.(cell.index);
        }
      }}
      onpointerenter={() => hover(cell.index)}
      onpointerleave={() => hover(null)}
      onfocus={() => hover(cell.index)}
      onblur={() => hover(null)}
    >
      <polygon class="hex" points={hexPoints(cell.px, cell.py, R * 0.93, layout.pointy)} />
      {#if outlineSet.has(cell.index)}
        <polygon class="mark" points={hexPoints(cell.px, cell.py, R * 0.9, layout.pointy)} />
      {/if}
      <StackArt
        layers={stack.layers}
        cube={stack.cube}
        x={cell.px}
        y={cell.py}
        r={TOKEN_R}
        drop={dropHex === cell.index ? dropKey : null}
        dropCube={dropIsCube}
        showHeight
      />
      {#if active}
        {#if canPlace && ghost && hovered === cell.index}
          <StackArt
            layers={[...stack.layers, ghost]}
            x={cell.px}
            y={cell.py}
            r={TOKEN_R}
            ghost
            shadow={false}
          />
        {/if}
        {#if stack.layers.length > 0}
          <ellipse
            class="aim"
            class:cube={canCube}
            cx={cell.px}
            cy={topY}
            rx={TOKEN_R * 1.12}
            ry={TOKEN_R * 0.8 * 1.12}
          />
        {/if}
      {/if}
    </g>
  {/each}

  {#if pathD}
    <path class="river" d={pathD} />
  {/if}

  {#each badges as badge (badge.hex)}
    {@const cell = byIndex.get(badge.hex)}
    {#if cell}
      {@const levels = stacks[badge.hex]?.layers.length ?? 0}
      <g class="badge {badge.tone}" transform="translate({cell.px} {cell.py - levels * THICK - 4})">
        <rect x="-19" y="-15" width="38" height="30" rx="11" />
        <text y="7">{badge.text}</text>
      </g>
    {/if}
  {/each}
</svg>

<style>
  .board {
    display: block;
    width: 100%;
    height: 100%;
    overflow: visible;
    filter: drop-shadow(0 10px 14px rgba(74, 44, 16, 0.28));
    user-select: none;
  }

  .hex {
    fill: #f6e4b9;
    stroke: #e3c88d;
    stroke-width: 1.5;
    transition: fill 120ms;
  }

  .cell {
    outline: none;
  }

  .cell.active {
    cursor: pointer;
  }

  .cell.active.empty .hex {
    fill: #fff8e0;
    stroke: #8cc6c9;
    stroke-width: 2;
  }

  .cell.active:hover .hex,
  .cell.active:focus-visible .hex {
    fill: #dff3f1;
    stroke: #1c93ad;
    stroke-width: 3;
  }

  .mark {
    fill: rgba(28, 147, 173, 0.16);
    stroke: #1c93ad;
    stroke-width: 4;
    stroke-linejoin: round;
    pointer-events: none;
  }

  .aim {
    fill: rgba(28, 147, 173, 0.18);
    stroke: #1c93ad;
    stroke-width: 3;
    stroke-dasharray: 7 6;
    pointer-events: none;
    animation: aim 1.6s ease-in-out infinite;
  }

  .aim.cube {
    fill: rgba(226, 118, 44, 0.24);
    stroke: #e2762c;
  }

  .cell.active:hover .aim {
    opacity: 0;
    animation: none;
  }

  @keyframes aim {
    50% {
      opacity: 0.45;
    }
  }

  .river {
    fill: none;
    stroke: #e8fbff;
    stroke-width: 5;
    stroke-linecap: round;
    stroke-linejoin: round;
    stroke-dasharray: 2 10;
    pointer-events: none;
  }

  .badge {
    pointer-events: none;
    transform-box: fill-box;
    transform-origin: center;
    animation: badge 260ms cubic-bezier(0.3, 1.5, 0.5, 1) both;
  }

  .badge rect {
    fill: #2e2018;
    stroke: #fff6dc;
    stroke-width: 2.5;
  }

  .badge.good rect {
    fill: #1c93ad;
  }

  .badge text {
    fill: #fff6dc;
    font: 700 21px var(--font-display);
    text-anchor: middle;
  }

  @keyframes badge {
    from {
      opacity: 0;
      scale: 0.6;
    }
  }

  .compact {
    filter: drop-shadow(0 4px 6px rgba(74, 44, 16, 0.25));
  }

  @media (prefers-reduced-motion: reduce) {
    .aim,
    .badge {
      animation: none;
    }
  }
</style>
