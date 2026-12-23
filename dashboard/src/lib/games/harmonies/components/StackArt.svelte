<svelte:options namespace="svg" />

<script lang="ts">
  // A stack of wooden tokens (and maybe an animal cube) drawn inside an <svg>.
  // (x, y) is the centre of the space the stack stands on; `r` is the token radius.
  import type { Color } from '../engine';

  import { CUBE, TOKENS } from '../game/theme';

  interface Props {
    layers: Color[];
    cube?: boolean;
    x?: number;
    y?: number;
    r?: number;
    /** Translucent preview of a token that is not placed yet. */
    ghost?: boolean;
    /** Animate the top token (and cube) dropping in; change the value to replay. */
    drop?: number | null;
    dropCube?: boolean;
    shadow?: boolean;
    showHeight?: boolean;
  }

  let {
    layers,
    cube = false,
    x = 0,
    y = 0,
    r = 30,
    ghost = false,
    drop = null,
    dropCube = false,
    shadow = true,
    showHeight = false
  }: Props = $props();

  // Tokens are seen from slightly above: round tops become ellipses.
  const TILT = 0.8;
  const thickness = $derived(r * 0.34);
  const ry = $derived(r * TILT);
  /** Centre of the top face of the token at `level` (0 = lowest). */
  const topY = (level: number) => y + thickness / 2 - (level + 1) * thickness;
  const cubeSize = $derived(r * 0.56);
</script>

<g class:ghost>
  {#if shadow && layers.length > 0}
    <ellipse
      cx={x + r * 0.06}
      cy={y + thickness * 0.72}
      rx={r * 1.04}
      ry={ry * 1.02}
      fill="rgba(74, 44, 16, 0.28)"
    />
  {/if}
  {#each layers as color, level (level)}
    {@const skin = TOKENS[color]}
    {@const cy = topY(level)}
    {@const isTop = level === layers.length - 1}
    {#key isTop && !dropCube ? drop : null}
      <g class:drop={isTop && drop !== null && !dropCube}>
        <path
          d="M{x - r},{cy} v{thickness} a{r},{ry} 0 0 0 {2 * r},0 v{-thickness} z"
          fill={skin.side}
        />
        <path
          d="M{x - r},{cy + thickness} a{r},{ry} 0 0 0 {2 * r},0"
          fill="none"
          stroke={skin.edge}
          stroke-width={r * 0.05}
        />
        <ellipse cx={x} {cy} rx={r} {ry} fill={skin.top} />
        <ellipse
          cx={x}
          {cy}
          rx={r * 0.97}
          ry={ry * 0.97}
          fill="none"
          stroke="rgba(255,255,255,0.22)"
          stroke-width={r * 0.05}
        />
        <g transform="translate({x} {cy}) scale({r} {ry})" fill={skin.mark} stroke={skin.mark}>
          {#if color === 'Blue'}
            <g fill="none" stroke-width="0.1" stroke-linecap="round">
              <path d="M-0.62,-0.3 q0.15,-0.16 0.31,0 t0.31,0 t0.31,0 t0.31,0" />
              <path d="M-0.7,0.02 q0.17,-0.16 0.35,0 t0.35,0 t0.35,0 t0.35,0" />
              <path d="M-0.5,0.34 q0.13,-0.16 0.25,0 t0.25,0 t0.25,0 t0.25,0" />
            </g>
          {:else if color === 'Grey'}
            <g stroke="none">
              <path d="M-0.5,0.22 l0.16,-0.5 l0.34,-0.1 l0.2,0.36 l-0.22,0.34 z" />
              <path d="M0.3,-0.36 l0.26,0.06 l0.02,0.24 l-0.24,0.04 z" opacity="0.8" />
              <path d="M0.2,0.2 l0.3,-0.04 l0.04,0.26 l-0.26,0.08 z" opacity="0.65" />
            </g>
          {:else if color === 'Green'}
            <g stroke="none">
              <path
                d="M0,0 q0.3,-0.36 0.62,0 q-0.3,0.36 -0.62,0 z"
                transform="rotate(-38) translate(0.02 0)"
              />
              <path
                d="M0,0 q0.3,-0.36 0.62,0 q-0.3,0.36 -0.62,0 z"
                transform="rotate(92) translate(0.06 0)"
              />
              <path
                d="M0,0 q0.3,-0.36 0.62,0 q-0.3,0.36 -0.62,0 z"
                transform="rotate(205) translate(0.06 0)"
              />
            </g>
          {:else if color === 'Yellow'}
            <g stroke="none">
              <ellipse cx="0" cy="-0.3" rx="0.2" ry="0.24" />
              <ellipse cx="0" cy="0.3" rx="0.2" ry="0.24" />
              <ellipse cx="-0.3" cy="0" rx="0.24" ry="0.2" />
              <ellipse cx="0.3" cy="0" rx="0.24" ry="0.2" />
              <circle cx="0" cy="0" r="0.1" fill={skin.top} />
            </g>
          {:else if color === 'Red'}
            <g stroke="none">
              <rect x="-0.5" y="-0.36" width="0.44" height="0.26" rx="0.05" />
              <rect x="0.04" y="-0.36" width="0.36" height="0.26" rx="0.05" opacity="0.75" />
              <rect x="-0.34" y="0.02" width="0.36" height="0.26" rx="0.05" opacity="0.75" />
              <rect x="0.12" y="0.02" width="0.42" height="0.26" rx="0.05" />
            </g>
          {:else}
            <g fill="none" stroke-width="0.07" stroke-linecap="round" opacity="0.9">
              <path d="M-0.5,-0.08 q0.5,-0.42 1,0" />
              <path d="M-0.32,0.24 q0.32,-0.26 0.64,0" />
            </g>
          {/if}
        </g>
      </g>
    {/key}
  {/each}
  {#if cube}
    {@const cy = topY(layers.length - 1)}
    {@const s = cubeSize}
    {#key drop}
      <g class:drop={drop !== null && dropCube} transform="translate({x} {cy - s * 0.35})">
        <ellipse cx={s * 0.08} cy={s * 0.62} rx={s * 1.05} ry={s * 0.5} fill="rgba(0,0,0,0.22)" />
        <path
          d="M0,{-s * 0.55} l{s},{s * 0.45} l{-s},{s * 0.45} l{-s},{-s * 0.45} z"
          fill={CUBE.top}
        />
        <path
          d="M{-s},{-s * 0.1} l{s},{s * 0.45} v{s * 0.72} l{-s},{-s * 0.45} z"
          fill={CUBE.left}
        />
        <path
          d="M{s},{-s * 0.1} l{-s},{s * 0.45} v{s * 0.72} l{s},{-s * 0.45} z"
          fill={CUBE.right}
        />
        <g
          fill={CUBE.mark}
          opacity="0.75"
          transform="translate(0 {-s * 0.1}) scale({s * 0.9} {s * 0.42})"
        >
          <ellipse cx="0" cy="0.16" rx="0.3" ry="0.26" />
          <circle cx="-0.34" cy="-0.2" r="0.12" />
          <circle cx="0" cy="-0.36" r="0.12" />
          <circle cx="0.34" cy="-0.2" r="0.12" />
        </g>
      </g>
    {/key}
  {/if}
  {#if showHeight && layers.length > 0 && !ghost}
    {@const cy = topY(layers.length - 1)}
    {@const bx = x + r * 0.72}
    {@const by = cy - ry * 0.28}
    {@const br = r * 0.3}
    <g class="height-badge" transform="translate({bx} {by})">
      <circle r={br} class="height-bg" stroke-width={Math.max(1.2, r * 0.06)} />
      <text class="height-num" style:font-size="{r * 0.42}px">{layers.length}</text>
    </g>
  {/if}
</g>

<style>
  .height-badge {
    pointer-events: none;
    user-select: none;
  }

  .height-bg {
    fill: #2a1c14;
    stroke: #f6e4b9;
    filter: drop-shadow(0 1px 2px rgba(42, 28, 20, 0.45));
  }

  .height-num {
    fill: #fff6dc;
    font-family: var(--font-body, 'Montserrat', sans-serif);
    font-weight: 800;
    text-anchor: middle;
    dominant-baseline: central;
  }

  .ghost {
    opacity: 0.55;
    pointer-events: none;
  }

  .drop {
    animation: drop 420ms cubic-bezier(0.3, 1.45, 0.5, 1) both;
  }

  @keyframes drop {
    from {
      opacity: 0;
      translate: 0 -26px;
    }
    55% {
      opacity: 1;
    }
    to {
      translate: 0 0;
    }
  }

  @media (prefers-reduced-motion: reduce) {
    .drop {
      animation: none;
    }
  }
</style>
