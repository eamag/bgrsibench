<script lang="ts">
  import { onMount } from 'svelte';
  import { dev } from '$app/env';
  import {
    ArrowRight,
    ArrowUpRight,
    BookOpen,
    CircleHelp,
    GraduationCap,
    Maximize2,
    Minimize2
  } from '@lucide/svelte';
  // Loopback-only dev route for the sibling checkout build. The production
  // bundle must never contain it, so it stays strictly behind `dev`.
  const localBase = dev ? '/_local/dune/app.html' : '';
  let ready = $state(false);
  let iframeSrc = $state('');
  let frameEl: HTMLIFrameElement | undefined = $state();
  let frameLoaded = $state(false);
  let pendingTutorial = $state(false);
  let expanded = $state(false);
  onMount(async () => {
    if (!dev) return;
    const tutorial = new URLSearchParams(window.location.search).get('mode') === 'tutorial';
    try {
      const res = await fetch(localBase, { method: 'HEAD', cache: 'no-store' });
      ready = res.status === 200 && res.headers.get('X-Dune-Local') === 'available';
    } catch {
      ready = false;
    }
    if (ready) iframeSrc = tutorial ? localBase + '?mode=tutorial' : localBase;
  });
  function startTutorial() {
    if (!ready || !iframeSrc) return;
    // Queue the request when the frame is still booting so the button works
    // from the lobby as well as mid-game.
    if (frameLoaded) {
      frameEl?.contentWindow?.postMessage({ type: 'ac:start-tutorial' }, window.location.origin);
    } else {
      pendingTutorial = true;
    }
  }
  function openRules() {
    if (!ready || !frameLoaded) return;
    frameEl?.contentWindow?.postMessage({ type: 'ac:open-rules' }, window.location.origin);
  }
  function handleFrameLoad() {
    frameLoaded = true;
    if (pendingTutorial) {
      pendingTutorial = false;
      frameEl?.contentWindow?.postMessage({ type: 'ac:start-tutorial' }, window.location.origin);
    }
  }
</script>

<p class="intro">
  Practice in Ashen Concord, a separate game client with its own engine and opponents. Its rules
  differ from the benchmark engine.
</p>
<div class="actions toolbar">
  {#if ready}
    <button class="primary button" type="button" onclick={startTutorial}>
      <GraduationCap size={17} />Interactive Tutorial
    </button>
    <button class="button" type="button" onclick={openRules}>
      <CircleHelp size={17} />Quick Rules
    </button>
  {/if}
  <a class="button" href="/play/dune/strategy"><BookOpen size={17} />Strategy Guide</a>
  {#if ready}
    <button
      class="button square"
      type="button"
      onclick={() => (expanded = !expanded)}
      aria-pressed={expanded}
      aria-label={expanded ? 'Compact board' : 'Expand board'}
      title={expanded ? 'Compact board' : 'Expand board'}
    >
      {#if expanded}<Minimize2 size={17} />{:else}<Maximize2 size={17} />{/if}
    </button>
  {/if}
</div>
{#if ready}
  <iframe
    bind:this={frameEl}
    src={iframeSrc}
    title="Ashen Concord: Founding — Dune Imperium"
    class="frame"
    class:expanded
    onload={handleFrameLoad}
  ></iframe>
{:else}
  <div class="panel unavailable">
    <h2>Play Ashen Concord</h2>
    <p>
      Play the hosted version of Ashen Concord in your browser or read the strategy guide first.
    </p>
    <div class="actions">
      <a class="primary button" href="https://hmate9.github.io/ashen-concord-play/">
        Play the hosted build <ArrowUpRight size={17} />
      </a>
      <a class="button" href="/play/dune/strategy"><BookOpen size={17} />Strategy Guide</a>
      <a class="button" href="/games/rs_dune_imperium">Historical WASM standings</a>
      <a class="button" href="/games/rs_dune_native">Current Rust standings</a>
    </div>
  </div>
  <section class="primer" aria-label="How Dune: Imperium plays">
    <h2>How Dune: Imperium Plays</h2>
    <ol>
      <li>
        <span class="step" aria-hidden="true">1</span>
        <div>
          <h3>Send Agents</h3>
          <p>
            Play a card to place an agent on a matching board space: harvest spice, gain solari,
            recruit troops, or climb faction tracks.
          </p>
        </div>
      </li>
      <li>
        <span class="step" aria-hidden="true">2</span>
        <div>
          <h3>Reveal &amp; Buy Cards</h3>
          <p>
            Reveal your remaining hand for persuasion, then spend it on Imperium Row cards to
            sharpen your deck for later rounds.
          </p>
        </div>
      </li>
      <li>
        <span class="step" aria-hidden="true">3</span>
        <div>
          <h3>Fight Conflicts</h3>
          <p>
            Commit troops and revealed swords to the round's conflict. Higher tiers pay more — Tier
            III first place is worth 2 VP.
          </p>
        </div>
      </li>
      <li>
        <span class="step" aria-hidden="true">4</span>
        <div>
          <h3>Race to 10 VP</h3>
          <p>
            Score from conflicts, faction influence, alliances, and key cards. First to 10 VP across
            up to 10 rounds wins.
          </p>
        </div>
      </li>
    </ol>
  </section>
{/if}

<style>
  .intro {
    max-width: 68ch;
    margin-bottom: 12px;
  }
  .toolbar {
    margin-bottom: 14px;
  }
  .frame {
    display: block;
    width: 100%;
    min-height: calc(100vh - 110px);
    border: 1px solid var(--line);
    border-radius: var(--radius);
    background: #0d151c;
    box-shadow: var(--shadow);
  }
  .frame.expanded {
    min-height: calc(100svh - 24px);
  }
  .unavailable {
    padding: clamp(22px, 3vw, 36px);
    background:
      radial-gradient(light-dark(#96690c29, #d6a74824) 1px, transparent 1px) center/16px 16px,
      linear-gradient(160deg, var(--gold-top), var(--gold-end));
    border-color: var(--gold-edge);
  }
  .unavailable h2 {
    font-size: 21px;
    margin-bottom: 10px;
  }
  .unavailable p {
    max-width: 68ch;
  }
  .actions {
    display: flex;
    flex-wrap: wrap;
    gap: 10px;
  }
  .unavailable .actions {
    margin-top: 20px;
  }
  .primer {
    margin-top: 30px;
  }
  .primer h2 {
    font-size: clamp(20px, 2vw, 24px);
    margin-bottom: 14px;
  }
  .primer ol {
    list-style: none;
    margin: 0;
    padding: 0;
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(min(100%, 215px), 1fr));
    gap: 14px;
  }
  .primer li {
    display: flex;
    gap: 12px;
    align-items: flex-start;
    border: 1px solid var(--gold-edge);
    border-radius: var(--radius);
    background: linear-gradient(165deg, var(--gold-top), var(--gold-end));
    box-shadow: var(--shadow);
    padding: 16px;
    min-width: 0;
  }
  .primer h3 {
    font-size: 16px;
    margin-bottom: 4px;
  }
  .primer p {
    font-size: 13.5px;
  }
  .step {
    display: grid;
    place-items: center;
    flex: none;
    width: 30px;
    height: 30px;
    border-radius: 50%;
    background: #96690c;
    color: #fffdf5;
    font-weight: 700;
    font-size: 15px;
  }
  @media (max-width: 760px) {
    .frame {
      min-height: calc(100vh - 190px);
    }
    .frame.expanded {
      min-height: calc(100svh - 24px);
    }
  }
</style>
