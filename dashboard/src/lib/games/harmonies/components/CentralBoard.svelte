<script lang="ts">
  // The central board: five spaces of three tokens around the pouch.
  import type { Color } from '../engine';

  import StackArt from './StackArt.svelte';

  interface Props {
    depots: (Color | null)[][];
    pouch: number;
    /** Which spaces the player may take right now. */
    enabled?: boolean[];
    /** Space just emptied, shown as a faint ring until it is refilled. */
    taken?: number | null;
    ontake?: (slot: number) => void;
  }

  let { depots, pouch, enabled = [], taken = null, ontake }: Props = $props();

  const C = 170;
  const wells = [0, 1, 2, 3, 4].map((i) => {
    const angle = ((-90 + i * 72) * Math.PI) / 180;
    return { x: C + 108 * Math.cos(angle), y: C + 108 * Math.sin(angle) };
  });
  // Three tokens in a little triangle inside a well.
  const spots = [
    { x: -17, y: -13 },
    { x: 19, y: -5 },
    { x: -5, y: 19 }
  ];
</script>

<svg class="central" viewBox="0 0 340 340" role="group" aria-label={'Central board'}>
  <g class="plate">
    <g transform="translate(0 6)" fill="#1c130d" opacity="0.4">
      <circle cx={C} cy={C} r="104" />
      {#each wells as w, i (i)}<circle cx={w.x} cy={w.y} r="58" />{/each}
    </g>
    <g fill={'#2f2119'}>
      <circle cx={C} cy={C} r="104" />
      {#each wells as w, i (i)}<circle cx={w.x} cy={w.y} r="58" />{/each}
    </g>
    <!-- Speckles of gold leaf, as on the printed board. -->
    <g fill="#8a6f43" opacity="0.7">
      {#each [[120, 96, 2], [205, 118, 1.6], [186, 212, 2.2], [112, 196, 1.6], [160, 86, 1.4], [228, 176, 1.8], [96, 150, 1.5], [150, 228, 1.4], [70, 118, 1.6], [252, 110, 1.4], [240, 236, 1.6], [84, 234, 1.5]] as [x, y, r], i (i)}
        <circle cx={x} cy={y} {r} />
      {/each}
    </g>
  </g>

  {#each wells as w, i (i)}
    {@const tokens = depots[i] ?? []}
    {@const filled = tokens.some(Boolean)}
    {@const active = !!enabled[i] && filled}
    <!-- svelte-ignore a11y_no_noninteractive_tabindex -->
    <g
      class="well"
      class:active
      class:taken={taken === i && !filled}
      data-coach="depot-{i}"
      role={active ? 'button' : undefined}
      tabindex={active ? 0 : undefined}
      aria-label={active
        ? `Take ${tokens.flatMap((color) => (color ? [color] : [])).join(', ')}`
        : undefined}
      onclick={() => active && ontake?.(i)}
      onkeydown={(e) => {
        if (active && (e.key === 'Enter' || e.key === ' ')) {
          e.preventDefault();
          ontake?.(i);
        }
      }}
    >
      <circle class="floor" cx={w.x} cy={w.y} r="47" />
      <circle class="ring" cx={w.x} cy={w.y} r="51" />
      <g class="tokens">
        {#each tokens as color, t (t)}
          {#if color}
            <StackArt layers={[color]} x={w.x + spots[t].x} y={w.y + spots[t].y} r={21} />
          {/if}
        {/each}
      </g>
    </g>
  {/each}

  <g class="pouch" transform="translate({C} {C})" data-coach="pouch">
    <path d="M-30,-8 q-10,34 4,44 q26,12 52,0 q14,-10 4,-44 z" fill="#efe2c4" />
    <path d="M-30,-8 q30,12 60,0 l-8,-16 q-22,8 -44,0 z" fill="#d8c69f" />
    <path
      d="M-24,-18 q24,9 48,0"
      fill="none"
      stroke="#8a6a3c"
      stroke-width="2.5"
      stroke-linecap="round"
    />
    <text y="22">{pouch}</text>
  </g>
</svg>

<style>
  .central {
    display: block;
    width: 100%;
    height: 100%;
    overflow: visible;
    user-select: none;
    filter: drop-shadow(0 8px 12px rgba(74, 44, 16, 0.3));
  }

  .floor {
    fill: #806646;
  }

  .ring {
    fill: none;
    stroke: transparent;
    stroke-width: 4;
  }

  .well {
    outline: none;
  }

  .well .tokens {
    transition: translate 140ms;
  }

  .well.active {
    cursor: pointer;
  }

  .well.active .ring {
    stroke: #f6d27a;
    stroke-dasharray: 9 7;
    animation: turn 14s linear infinite;
    transform-box: fill-box;
    transform-origin: center;
  }

  .well.active:hover .floor,
  .well.active:focus-visible .floor {
    fill: #a48758;
  }

  .well.active:hover .tokens,
  .well.active:focus-visible .tokens {
    translate: 0 -4px;
  }

  .well.active:hover .ring,
  .well.active:focus-visible .ring {
    stroke: #fff6dc;
    stroke-dasharray: none;
  }

  .well.taken .floor {
    fill: #5d4630;
  }

  @keyframes turn {
    to {
      rotate: 360deg;
    }
  }

  .pouch text {
    fill: #5d4630;
    font: 400 22px var(--font-display);
    text-anchor: middle;
  }
</style>
