<script lang="ts">
  interface Props {
    name: string;
    color?: string;
    onstart: () => void;
  }

  let { name, color, onstart }: Props = $props();
</script>

<svelte:window
  onkeydown={(e) => {
    if (e.key === 'Enter' || e.key === ' ') {
      e.preventDefault();
      onstart();
    }
  }}
/>

<!-- Fullscreen backdrop to block clicks through to the board -->
<div class="backdrop" role="presentation"></div>

<div class="sheet" role="dialog" aria-modal="true" aria-label="Pass to {name}">
  <p class="subtitle">Turn complete</p>
  <div class="heading-row">
    {#if color}
      <span class="player-dot" style="background-color: {color}"></span>
    {/if}
    <h2>Pass to {name}</h2>
  </div>
  <p class="hint">
    Hand the device to <strong>{name}</strong> so they can take their turn.
  </p>
  <div class="actions">
    <button class="btn primary big" type="button" onclick={onstart}>
      {name}, start your turn
    </button>
  </div>
</div>

<style>
  .backdrop {
    position: fixed;
    inset: 0;
    z-index: 50;
    background: rgba(47, 33, 25, 0.65);
    backdrop-filter: blur(2px);
  }

  .sheet {
    position: fixed;
    z-index: 51;
    left: 50%;
    top: 50%;
    translate: -50% -50%;
    width: min(440px, calc(100vw - 28px));
    padding: 28px 24px 26px;
    border-radius: 22px;
    background: var(--cream);
    text-align: center;
    box-shadow:
      inset 0 0 0 2px rgba(74, 44, 16, 0.14),
      0 24px 60px rgba(47, 33, 25, 0.5);
    animation: rise 280ms cubic-bezier(0.3, 1.3, 0.5, 1) both;
  }

  @keyframes rise {
    from {
      opacity: 0;
      translate: -50% -44%;
    }
  }

  .subtitle {
    margin: 0 0 6px;
    color: var(--ink-soft);
    font: 400 1.15rem var(--font-hand);
  }

  .heading-row {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    gap: 12px;
    margin: 0 0 10px;
  }

  .player-dot {
    width: 22px;
    height: 22px;
    border-radius: 999px;
    box-shadow: 0 1px 3px rgba(0, 0, 0, 0.3);
    flex-shrink: 0;
  }

  h2 {
    margin: 0;
    color: var(--bark);
    font: 900 clamp(1.8rem, 5vw, 2.4rem) / 1.1 var(--font-display);
    letter-spacing: 0.04em;
    text-transform: uppercase;
  }

  .hint {
    margin: 0 0 24px;
    color: var(--ink-soft);
    font-size: 0.95rem;
    line-height: 1.45;
  }

  .hint strong {
    color: var(--ink);
  }

  .actions {
    display: flex;
    justify-content: center;
  }

  .btn.big {
    font-size: 1.15rem;
    padding: 12px 28px;
    border-radius: 12px;
    cursor: pointer;
  }
</style>
