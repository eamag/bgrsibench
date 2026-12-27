<script lang="ts">
  import type { Bounds } from './combined.ts';
  let {
    score,
    interval,
    percent = false,
    fallback = 'Single game'
  }: {
    score: number;
    interval: Bounds | null;
    percent?: boolean;
    fallback?: string;
  } = $props();
</script>

<span class="range num" class:plain={!interval && !fallback}>
  <strong>{score.toFixed(1)}{percent ? '%' : ''}</strong>
  <span class="axis" aria-hidden="true">
    {#if interval}
      <span
        class="limits"
        style:left={interval[0] + '%'}
        style:width={interval[1] - interval[0] + '%'}
      ></span>
    {/if}
    <span class="point" style:left={score + '%'}></span>
  </span>
  {#if interval}
    <span class="bounds">
      <span class="screen-reader">95% confidence interval </span>{interval[0].toFixed(
        1
      )}–{interval[1].toFixed(1)}{percent ? '%' : ''}
    </span>
  {:else if fallback}
    <span class="bounds">{fallback}</span>
  {/if}
</span>

<style>
  .range {
    display: grid;
    grid-template-columns: 3.6em minmax(48px, 1fr) 6.7em;
    align-items: center;
    gap: 14px;
    width: 100%;
    line-height: 1.35;
  }
  .plain {
    grid-template-columns: 3.6em minmax(48px, 1fr);
  }
  strong {
    font-size: 15px;
    color: var(--ink);
  }
  .bounds {
    font-size: 13px;
    text-align: right;
    color: var(--text);
    white-space: nowrap;
  }
  .axis {
    position: relative;
    height: 4px;
    border-radius: 4px;
    background: light-dark(#efecfa, #2b2840);
  }
  .axis::before {
    content: '';
    position: absolute;
    left: 50%;
    top: -5px;
    height: 14px;
    width: 1px;
    background: light-dark(#d6cee9, #4a4468);
  }
  .limits,
  .point {
    position: absolute;
    top: 50%;
    transform: translateY(-50%);
  }
  .limits {
    height: 5px;
    border-radius: 2px;
    background: var(--lilac);
  }
  .point {
    width: 11px;
    height: 11px;
    margin-left: -5.5px;
    border-radius: 50%;
    background: var(--accent);
    box-shadow: 0 0 0 1.5px var(--surface);
  }
  @media (max-width: 925px) {
    .range {
      gap: 8px;
    }
    .bounds {
      font-size: 12px;
    }
  }
  @media (max-width: 760px) {
    .range {
      display: flex;
      flex-direction: column;
      align-items: flex-start;
      gap: 2px;
    }
    .range .axis {
      display: none;
    }
    .bounds {
      font-size: 11.5px;
    }
    strong {
      font-size: 14px;
    }
  }
</style>
