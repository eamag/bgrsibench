<script lang="ts">
  // One token (or a small stack) as an inline picture, for text, trays and legends.
  import type { Color } from '../engine';
  import StackArt from './StackArt.svelte';

  interface Props {
    layers: Color[];
    cube?: boolean;
    /** Height in em-independent pixels of a single token; stacks grow upwards. */
    size?: number;
  }

  let { layers, cube = false, size = 28 }: Props = $props();
  const r = 20;
  const thick = r * 0.34;
  const top = $derived(r * 0.8 + (layers.length - 1) * thick + (cube ? r * 0.75 : 0) + 2);
  const bottom = r * 0.8 + thick + 4;
</script>

<svg
  class="chip"
  viewBox="{-r - 3} {-top} {2 * r + 6} {top + bottom}"
  style:height="{(size * (top + bottom)) / (r * 1.6 + thick + 6)}px"
  aria-hidden="true"
>
  <StackArt {layers} {cube} x={0} y={0} {r} />
</svg>

<style>
  .chip {
    display: inline-block;
    width: auto;
    vertical-align: middle;
    overflow: visible;
  }
</style>
