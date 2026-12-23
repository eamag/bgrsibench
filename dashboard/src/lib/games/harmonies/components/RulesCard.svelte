<script lang="ts">
  // The reminder card: stacking rules and what scores, on one page.
  import TokenChip from './TokenChip.svelte';

  interface Props {
    onclose: () => void;
  }

  let { onclose }: Props = $props();
  import { GAME as game, TOKENS as tokens } from '../game/theme';
</script>

<svelte:window onkeydown={(e) => e.key === 'Escape' && onclose()} />

<div class="backdrop" role="presentation" onclick={onclose}></div>
<div class="sheet" role="dialog" aria-modal="true" aria-label="Rules reminder">
  <header>
    <h2>Rules reminder</h2>
    <button class="btn small ghost" onclick={onclose}>Close</button>
  </header>

  <div class="columns">
    <section>
      <span class="brush">Your turn, in any order</span>
      <ul class="turn">
        <li>
          <strong>Always:</strong> take the 3 tokens from one central space and place them all.
        </li>
        <li>
          <strong>Once, if you want:</strong> take 1 {game.card} (4 unfinished cards at most).
        </li>
        <li>
          <strong>As often as you can:</strong>
          place an animal cube on a finished habitat.
        </li>
      </ul>

      <span class="brush">Stacking</span>
      <div class="rows">
        <div class="row">
          <span class="pic"><TokenChip layers={['Brown', 'Brown', 'Green']} size={22} /></span>
          <p>
            <strong>{tokens.Green.landscape}:</strong>
            a tree top on 0, 1 or 2 trunks.
          </p>
        </div>
        <div class="row">
          <span class="pic"><TokenChip layers={['Grey', 'Grey', 'Grey']} size={22} /></span>
          <p>
            <strong>{tokens.Grey.landscape}:</strong>
            1 to 3 rocks.
          </p>
        </div>
        <div class="row">
          <span class="pic">
            <TokenChip layers={['Grey', 'Red']} size={22} /><TokenChip
              layers={['Brown', 'Red']}
              size={22}
            /><TokenChip layers={['Red', 'Red']} size={22} />
          </span>
          <p>
            <strong>{tokens.Red.landscape}:</strong>
            a red token on a rock, a trunk or another red.
          </p>
        </div>
        <div class="row">
          <span class="pic">
            <TokenChip layers={['Blue']} size={22} /><TokenChip layers={['Yellow']} size={22} />
          </span>
          <p>
            <strong>Water and fields</strong> lie flat: nothing under, nothing on top.
          </p>
        </div>
        <div class="row">
          <span class="pic"><TokenChip layers={['Yellow']} cube size={22} /></span>
          <p>
            Nothing is ever added to a space with an
            <strong>{game.cube}</strong>.
          </p>
        </div>
      </div>
    </section>

    <section>
      <span class="brush">Points</span>
      <div class="rows">
        <div class="row">
          <span class="pic"><TokenChip layers={['Green']} size={22} /></span>
          <p>
            <strong>{tokens.Green.landscape}:</strong> 1, 3 or 7 points for height 1, 2 or 3. Bare trunks
            score 0.
          </p>
        </div>
        <div class="row">
          <span class="pic"><TokenChip layers={['Grey']} size={22} /></span>
          <p>
            <strong>{tokens.Grey.landscape}:</strong> 1, 3 or 7 points by height, only if touching another
            mountain.
          </p>
        </div>
        <div class="row">
          <span class="pic"><TokenChip layers={['Yellow']} size={22} /></span>
          <p>
            <strong>{tokens.Yellow.landscape}:</strong> 5 points per separate group of 2 or more.
          </p>
        </div>
        <div class="row">
          <span class="pic"><TokenChip layers={['Grey', 'Red']} size={22} /></span>
          <p>
            <strong>{tokens.Red.landscape}:</strong> 5 points when a two-high stack borders at least 3
            different token colours.
          </p>
        </div>
        <div class="row">
          <span class="pic"><TokenChip layers={['Blue']} size={22} /></span>
          <p>
            <strong>River:</strong> your longest river only.
          </p>
        </div>
      </div>
      <table class="river">
        <tbody>
          <tr>
            <th>Tokens</th><td>1</td><td>2</td><td>3</td><td>4</td><td>5</td><td>6</td><td>7+</td>
          </tr>
          <tr>
            <th>Points</th><td>0</td><td>2</td><td>5</td><td>8</td><td>11</td><td>15</td><td>
              +4 each
            </td>
          </tr>
        </tbody>
      </table>
      <div class="rows">
        <div class="row">
          <span class="pic"><TokenChip layers={['Yellow']} cube size={22} /></span>
          <p>
            <strong>Animals:</strong> each card scores its highest uncovered number.
          </p>
        </div>
      </div>
      <p class="end">
        <strong>The game ends</strong> after the round in which a player has 2 or fewer empty spaces,
        or the pouch is empty. Ties go to the most animal cubes placed.
      </p>
      <div class="strategy-callout">
        <span>Want to win consistently?</span>
        <a href="/play/harmonies/strategy" class="link" target="_blank" rel="noopener">
          Read the Tips & Strategy Guide →
        </a>
      </div>
    </section>
  </div>
</div>

<style>
  .backdrop {
    position: fixed;
    inset: 0;
    z-index: 50;
    background: rgba(47, 33, 25, 0.55);
  }

  .sheet {
    position: fixed;
    z-index: 51;
    left: 50%;
    top: 50%;
    translate: -50% -50%;
    width: min(880px, calc(100vw - 24px));
    max-height: calc(100dvh - 24px);
    overflow: auto;
    padding: 20px 24px 24px;
    border-radius: 20px;
    background: var(--cream);
    box-shadow:
      inset 0 0 0 2px rgba(74, 44, 16, 0.14),
      0 24px 60px rgba(47, 33, 25, 0.45);
  }

  header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    margin-bottom: 10px;
  }

  h2 {
    margin: 0;
    font: 400 2rem / 1 var(--font-display);
    letter-spacing: 0.04em;
    text-transform: uppercase;
  }

  .columns {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(260px, 1fr));
    gap: 10px 34px;
  }

  .turn {
    margin: 8px 0 16px;
    padding-left: 1.1em;
  }

  .turn li {
    margin: 4px 0;
  }

  .rows {
    display: grid;
    gap: 6px;
    margin: 10px 0 12px;
  }

  .row {
    display: grid;
    grid-template-columns: 96px 1fr;
    align-items: center;
    gap: 10px;
  }

  .pic {
    display: flex;
    align-items: flex-end;
    justify-content: center;
    gap: 2px;
  }

  p {
    margin: 0;
  }

  .river {
    width: 100%;
    margin: 0 0 12px;
    border-collapse: collapse;
    font-variant-numeric: tabular-nums;
  }

  .river th,
  .river td {
    padding: 3px 6px;
    border: 1.5px solid rgba(74, 44, 16, 0.18);
    text-align: center;
  }

  .river th {
    background: var(--teal-soft);
    font-weight: 600;
    text-align: left;
  }

  .end {
    padding: 10px 14px;
    border-radius: 12px;
    background: var(--honey-soft);
  }

  .strategy-callout {
    margin-top: 10px;
    padding: 10px 14px;
    border-radius: 12px;
    background: var(--teal-soft);
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
    font-size: 0.9rem;
    font-weight: 600;
  }

  .strategy-callout .link {
    color: var(--teal-deep);
    text-decoration: underline;
    text-underline-offset: 3px;
  }

  .strategy-callout .link:hover {
    color: var(--ink);
  }

  @media (max-width: 480px) {
    .sheet {
      padding: 16px 14px 20px;
      border-radius: 16px;
    }

    .row {
      grid-template-columns: 80px 1fr;
      gap: 8px;
    }
  }
</style>
