<script lang="ts">
  import '../app.css';
  import { tick } from 'svelte';
  import { page } from '$app/state';
  import { afterNavigate } from '$app/navigation';
  import { CodeXml, Gamepad2, Menu, X } from '@lucide/svelte';
  let { children } = $props();
  const buildHref = '/build/backgammon';
  const links = [
    ['/', 'Leaderboard'],
    ['/games', 'Results'],
    ['/methodology', 'Methodology']
  ];
  let open = $state(false);
  let toggle: HTMLButtonElement;
  let navigation: HTMLElement;
  afterNavigate(() => (open = false));
  async function toggleMenu(event: MouseEvent) {
    open = !open;
    if (open && event.detail === 0) {
      await tick();
      navigation.querySelector('a')?.focus();
    }
  }
  function closeOutside(event: Event) {
    const el = event.target;
    if (open && el instanceof Node && !navigation.contains(el) && !toggle.contains(el))
      open = false;
  }
  function active(path: string) {
    const current = page.url.pathname;
    if (path === '/') return current === '/' || current.startsWith('/models/');
    return current.startsWith(path);
  }
  function escape(event: KeyboardEvent) {
    if (event.key === 'Escape' && open) {
      open = false;
      toggle.focus();
    }
  }
</script>

<svelte:window onkeydown={escape} onpointerdown={closeOutside} onfocusin={closeOutside} />
<a href="#main" class="skip">Skip to content</a>
<header>
  <div class="wrap bar">
    <a class="logo" href="/">
      <img src="/mark.svg" alt="" width="36" height="34" />BoardGameRSIBench
    </a>
    <nav aria-label="Main" id="nav" class:open bind:this={navigation}>
      {#each links as [path, title]}
        <a aria-current={active(path) ? 'page' : undefined} href={path}>{title}</a>
      {/each}
      <a class="mobile-build" href={buildHref} aria-current={active('/build') ? 'page' : undefined}>
        Build a bot
      </a>
    </nav>
    <div class="actions row">
      <a href={buildHref} class="button build"><CodeXml size={17} />Build a bot</a>
      <a href="/play" class="button primary"><Gamepad2 size={19} />Play a bot</a>
      <button
        class="menu"
        bind:this={toggle}
        onclick={toggleMenu}
        aria-label={open ? 'Close navigation' : 'Open navigation'}
        aria-controls="nav"
        aria-expanded={open}
      >
        {#if open}<X size={23} />{:else}<Menu size={23} />{/if}
      </button>
    </div>
  </div>
</header>
<main id="main">{@render children()}</main>
<footer>
  <div class="wrap between">
    <div class="logo"><img src="/mark.svg" alt="" width="25" height="24" />BoardGameRSIBench</div>
    <div class="footlinks">
      <a href="/methodology">Methodology</a>
      <a href="/games">Results by game</a>
      <a href={buildHref}>Build a bot</a>
    </div>
  </div>
</footer>

<style>
  .skip {
    position: absolute;
    inset: 6px auto auto 8px;
    z-index: 30;
    background: var(--surface);
    padding: 10px;
    transform: translateY(-150%);
  }
  .skip:focus-visible {
    transform: none;
  }
  header {
    position: relative;
    z-index: 5;
    border-bottom: 1px solid var(--line);
    background: var(--surface);
  }
  .bar,
  .logo,
  nav,
  nav a,
  .footlinks {
    display: flex;
    align-items: center;
  }
  .bar {
    height: 72px;
    gap: clamp(32px, 4.2vw, 70px);
  }
  .logo {
    gap: 10px;
    color: var(--ink);
    font-size: 20px;
    font-weight: 740;
    letter-spacing: -0.044em;
    white-space: nowrap;
  }
  nav {
    height: 100%;
    gap: clamp(22px, 2.35vw, 38px);
  }
  nav a {
    position: relative;
    height: 100%;
    color: var(--text);
    font-size: 14px;
    letter-spacing: -0.012em;
    font-weight: 520;
  }
  nav a[aria-current] {
    color: var(--accent);
    font-weight: 620;
  }
  nav a[aria-current]::after {
    content: '';
    position: absolute;
    inset: auto 0 -1px;
    height: 3px;
    border-radius: 3px 3px 0 0;
    background: var(--purple);
  }
  nav a:hover,
  .footlinks a:hover {
    color: var(--accent);
  }
  .actions {
    margin-left: auto;
  }
  .menu,
  .mobile-build {
    display: none;
  }
  footer {
    margin-top: 66px;
    padding: 26px 0 32px;
    border-top: 1px solid var(--line);
  }
  footer .logo {
    font-size: 16px;
    gap: 8px;
  }
  .footlinks {
    gap: 26px;
    color: var(--subtle);
    font-size: 13px;
    font-weight: 500;
  }
  @media (max-width: 1060px) {
    .bar {
      gap: 25px;
    }
    .logo {
      font-size: 18px;
      gap: 7px;
    }
    nav {
      gap: 18px;
    }
    .actions a {
      padding-inline: 11px;
    }
  }
  @media (max-width: 1000px) {
    .bar {
      gap: 8px;
      height: 64px;
    }
    .actions {
      gap: 8px;
    }
    .menu {
      display: grid;
      place-items: center;
      width: 36px;
      height: 40px;
      margin-right: -6px;
    }
    nav {
      display: none;
      position: absolute;
      inset: 100% 0 auto;
      padding: 10px var(--gutters) 16px;
      height: auto;
      background: var(--surface);
      box-shadow: 0 14px 24px light-dark(#15102e16, #0008);
      border-top: 1px solid var(--line);
    }
    nav.open {
      display: block;
    }
    nav a,
    .mobile-build {
      display: flex;
      padding: 12px;
      border-radius: 8px;
    }
    nav a[aria-current] {
      background: var(--tint);
    }
    nav a[aria-current]::after {
      display: none;
    }
    footer .between {
      flex-wrap: wrap;
    }
  }
  @media (max-width: 640px) {
    .build {
      display: none;
    }
    .logo {
      font-size: 17px;
    }
    .logo img {
      width: 30px;
    }
    .actions .primary {
      padding-inline: 10px;
      gap: 5px;
    }
    .footlinks {
      flex-wrap: wrap;
      gap: 14px 20px;
    }
    footer {
      margin-top: 44px;
    }
  }
  @media (max-width: 400px) {
    .logo {
      font-size: 14px;
      gap: 5px;
    }
    .logo img {
      width: 27px;
    }
    .actions {
      gap: 3px;
    }
    .actions .primary {
      font-size: 12px;
      padding-inline: 7px;
    }
  }
</style>
