<script lang="ts">
  // The habitat pattern printed at the bottom of an animal card: token stacks on hexes, with
  // the animal cube on the space where it will be placed.
  import type { PatternHex } from '../engine';
  import { axialToXY, boardLayout, hexPoints } from '../game/hexgrid';
  import StackArt from './StackArt.svelte';

  // Draw the footprint on the same grid as the edition's board.
  const pointy = boardLayout(0).pointy;

  interface Props {
    pattern: PatternHex[];
    /** Show the cube on its space (false: just mark the space). */
    cube?: boolean;
  }

  let { pattern, cube = true }: Props = $props();

  const R = 30;
  const TOKEN_R = R * 0.76;
  const THICK = TOKEN_R * 0.34;

  const rotate = (q: number, r: number, steps: number) => {
    for (let i = 0; i < steps; i++) [q, r] = [-r, q + r];
    return { q, r };
  };

  // Habitats may be built in any orientation, so print the flattest one, cube to the right.
  const placed = $derived.by(() => {
    let best: {
      cells: { x: number; y: number; hex: PatternHex }[];
      score: number;
    } | null = null;
    for (let steps = 0; steps < 6; steps++) {
      const cells = pattern.map((hex) => {
        const { q, r } = rotate(hex.offset.q, hex.offset.r, steps);
        const { x, y } = axialToXY(q, r, pointy);
        return { x: x * R, y: y * R, hex };
      });
      const ys = cells.map((c) => c.y);
      const xs = cells.map((c) => c.x);
      const dest = cells.find((c) => c.hex.is_cube_dest) ?? cells[0];
      const score =
        (Math.max(...ys) - Math.min(...ys)) * 10 - (dest.x - Math.min(...xs)) - dest.y * 0.5;
      if (!best || score < best.score - 0.001) best = { cells, score };
    }
    return best!.cells.sort((a, b) => a.y - b.y || a.x - b.x);
  });

  const box = $derived.by(() => {
    const xs = placed.map((c) => c.x);
    const ys = placed.map((c) => c.y);
    const tallest = Math.max(...placed.map((c) => c.hex.height));
    const xPad = pointy ? R * 0.88 : R * 0.96;
    const x0 = Math.min(...xs) - xPad;
    const x1 = Math.max(...xs) + xPad;
    const yTopPad = tallest * THICK + (cube ? TOKEN_R * 0.75 : 0) + TOKEN_R * 0.82;
    const yBottomPad = pointy ? R * 0.98 : R * 0.84;
    const y0 = Math.min(...ys) - yTopPad;
    const y1 = Math.max(...ys) + yBottomPad;
    return `${x0.toFixed(1)} ${y0.toFixed(1)} ${(x1 - x0).toFixed(1)} ${(y1 - y0).toFixed(1)}`;
  });

  /** A pattern only fixes the top colour and the height; draw the usual stack for it. */
  function layersFor(hex: PatternHex) {
    const base = hex.color === 'Green' ? 'Brown' : hex.color === 'Red' ? 'Grey' : hex.color;
    return [...Array(hex.height - 1).fill(base), hex.color];
  }
</script>

<svg class="habitat" viewBox={box} aria-hidden="true">
  {#each placed as cell (cell.hex.offset.q + ':' + cell.hex.offset.r)}
    <polygon
      class="hex"
      class:dest={cell.hex.is_cube_dest}
      points={hexPoints(cell.x, cell.y, R * 0.94, pointy)}
    />
  {/each}
  {#each placed as cell (cell.hex.offset.q + ':' + cell.hex.offset.r)}
    <StackArt
      layers={layersFor(cell.hex)}
      cube={cube && cell.hex.is_cube_dest}
      x={cell.x}
      y={cell.y}
      r={TOKEN_R}
      showHeight
    />
  {/each}
</svg>

<style>
  .habitat {
    display: block;
    width: 100%;
    height: 100%;
    overflow: visible;
  }

  .hex {
    fill: #f6e4b9;
    stroke: #d9bd80;
    stroke-width: 1.5;
    transition: stroke 140ms;
  }

  .hex.dest {
    fill: #fff5dc;
    stroke: var(--cube, #e2762c);
    stroke-width: 2.2;
    filter: drop-shadow(0 0 2px rgba(226, 118, 44, 0.4));
  }
</style>
