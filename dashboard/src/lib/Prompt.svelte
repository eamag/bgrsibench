<script lang="ts">
  import type { Snippet } from 'svelte';
  import { Check, Copy, Terminal } from '@lucide/svelte';

  // A prompt to paste into a coding agent. `children` adds links beside the button.
  let {
    title = 'Agent prompt',
    prompt,
    children
  }: { title?: string; prompt: string; children?: Snippet } = $props();
  let promptText: HTMLElement;
  let copied = $state('');
  let manual = $state('');

  async function copy() {
    const text = promptText.textContent!.trim();
    copied = manual = '';
    try {
      await navigator.clipboard.writeText(text);
      copied = text;
    } catch {
      window.getSelection()?.selectAllChildren(promptText);
      manual = text;
    }
  }
</script>

<section class="panel handoff">
  <h2><Terminal size={20} />{title}</h2>
  <p class="prompt" bind:this={promptText}>{prompt}</p>
  <div class="row">
    <button class="button primary" onclick={copy}>
      {#if copied === prompt}<Check size={16} />Copied{:else}<Copy size={16} />Copy prompt{/if}
    </button>
    {@render children?.()}
  </div>
  {#if manual === prompt}
    <p role="status">Prompt selected. Use your device’s copy command.</p>
  {/if}
</section>

<style>
  .handoff {
    padding: clamp(18px, 2.4vw, 28px);
    background: light-dark(#f7f5ff, #211e33);
    border-color: light-dark(#ded6fc, #40386a);
  }
  h2 {
    display: flex;
    align-items: center;
    gap: 8px;
    font-size: 15px;
    color: var(--accent);
    letter-spacing: -0.02em;
  }
  .prompt {
    font-size: clamp(17px, 1.55vw, 20px);
    line-height: 1.55;
    color: var(--ink);
    letter-spacing: -0.019em;
    overflow-wrap: anywhere;
    margin: 14px 0 22px;
  }
  .row {
    flex-wrap: wrap;
    gap: 15px 22px;
  }
  [role='status'] {
    margin-top: 9px;
  }
  @media (max-width: 480px) {
    .row {
      gap: 14px;
    }
  }
</style>
