<script lang="ts">
  import { ArrowLeft } from '@lucide/svelte';
  import type { Snippet } from 'svelte';
  let {
    title,
    intro,
    status,
    toc,
    children
  }: { title: string; intro: string; status: string; toc: string[][]; children: Snippet } =
    $props();
</script>

<div class="wrap page">
  <a class="crumb" href="/"><ArrowLeft size={16} />Leaderboard</a>
  <div class="guide">
    <article class="prose">
      <span class="badge">{status}</span>
      <h1>{title}</h1>
      <p class="intro">{intro}</p>
      {@render children()}
    </article>
    <aside>
      <nav aria-label="On this page">
        <b>On this page</b>
        {#each toc as [id, name]}<a href={'#' + id}>{name}</a>{/each}
      </nav>
    </aside>
  </div>
</div>

<style>
  .guide {
    display: grid;
    grid-template-columns: minmax(0, 770px) minmax(210px, 1fr);
    gap: clamp(44px, 8vw, 118px);
  }
  .badge {
    margin-bottom: 13px;
  }
  .prose p.intro {
    font-size: 18px;
    margin-top: 14px;
    color: var(--text);
    letter-spacing: -0.01em;
  }
  .prose :global(section) {
    margin-top: 32px;
    padding-top: 29px;
    border-top: 1px solid var(--line);
  }
  .prose :global(h2) {
    font-size: 24px;
    margin-bottom: 12px;
  }
  .prose :global(p) {
    color: var(--text);
    font-size: 16px;
    line-height: 1.68;
  }
  .prose :global(p + p) {
    margin-top: 12px;
  }
  .prose :global(b) {
    color: var(--ink);
  }
  .prose :global(a:not(.button)) {
    color: var(--accent);
    font-weight: 560;
  }
  .prose :global(a:not(.button):hover) {
    text-decoration: underline;
    text-underline-offset: 3px;
  }
  .prose :global(.callout) {
    padding: 20px 22px;
    border-radius: 12px;
    background: light-dark(#f6f4ff, #211e33);
    margin-top: 18px;
  }
  .prose :global(.callout p) {
    font-size: 15px;
    margin-top: 7px;
  }
  .prose :global(.cta) {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 13px;
    margin-top: 20px;
  }
  .prose :global(ol) {
    counter-reset: steps;
    list-style: none;
    padding: 0;
    display: grid;
    gap: 20px;
    margin-top: 20px;
  }
  .prose :global(li) {
    counter-increment: steps;
    position: relative;
    padding-left: 47px;
  }
  .prose :global(li::before) {
    content: counter(steps);
    display: grid;
    place-items: center;
    width: 31px;
    height: 31px;
    position: absolute;
    left: 0;
    top: 0;
    border-radius: 9px;
    color: var(--accent);
    background: var(--tint);
    font-weight: 620;
  }
  .prose :global(li p) {
    margin-top: 5px;
    font-size: 15px;
  }
  .prose :global(h3) {
    font-size: 17px;
  }
  nav {
    position: sticky;
    top: 40px;
    display: grid;
    gap: 14px;
    border-left: 1px solid var(--line);
    padding-left: 24px;
    font-size: 14px;
    margin-top: 42px;
  }
  nav a {
    color: var(--text);
  }
  nav a:hover {
    color: var(--accent);
  }
  @media (max-width: 820px) {
    .guide {
      display: block;
    }
    aside {
      display: none;
    }
    .prose p.intro {
      font-size: 16px;
    }
    .prose :global(p) {
      font-size: 15px;
    }
    .prose :global(h2) {
      font-size: 21px;
    }
    .prose :global(.callout) {
      padding: 17px;
    }
  }
</style>
