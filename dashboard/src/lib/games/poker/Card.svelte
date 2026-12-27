<script lang="ts">
  import { cardFace } from './engine';
  /** No card: face down, or an empty place on the board. */
  let {
    card,
    empty = false,
    order = 0
  }: { card?: string; empty?: boolean; order?: number } = $props();
  const face = $derived(card ? cardFace(card) : null);
</script>

{#if face}
  <span class="card" class:red={face.red} role="img" aria-label={face.label} style:--order={order}>
    <b>{face.rank}</b><i>{face.symbol}</i>
  </span>
{:else}
  <span
    class="card {empty ? 'empty' : 'back'}"
    role={empty ? undefined : 'img'}
    aria-label={empty ? undefined : 'Hidden card'}
  ></span>
{/if}

<style>
  .card {
    width: var(--card, 58px);
    aspect-ratio: 5 / 7;
    border-radius: 8px;
    display: grid;
    place-content: center;
    justify-items: center;
    line-height: 1;
    background: #fff;
    color: #1b1b2f;
    border: 1px solid #0000002e;
    box-shadow: 0 2px 4px #0000002e;
    animation: deal 0.22s ease-out backwards;
    animation-delay: calc(var(--order) * 90ms);
  }
  .red {
    color: #c01f35;
  }
  b {
    font-size: calc(var(--card, 58px) * 0.44);
    letter-spacing: -0.05em;
  }
  i {
    font-style: normal;
    font-size: calc(var(--card, 58px) * 0.42);
  }
  .back {
    background: repeating-linear-gradient(45deg, #6441e7 0 5px, #5333cf 5px 10px);
    border: 3px solid #fff;
  }
  .empty {
    background: #ffffff12;
    border: 1px dashed #ffffff52;
    box-shadow: none;
  }
  @keyframes deal {
    from {
      opacity: 0;
      transform: translateY(-10px);
    }
  }
  @media (prefers-reduced-motion: reduce) {
    .card {
      animation: none;
    }
  }
</style>
