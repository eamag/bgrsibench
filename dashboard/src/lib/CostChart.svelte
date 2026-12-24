<script lang="ts">
  import { ChevronDown } from '@lucide/svelte';
  import costs from './generated/costs.json';
  import { costPoints, dollars, minGames, type CostPoint, type CostRow } from './cost.ts';
  import { gameNames, records } from './data.ts';
  import { viewState } from './view.svelte.ts';

  const rows = costs as CostRow[];
  const priced = new Set(rows.map((r) => r.game_id));
  const games = gameNames(records).filter(([id]) => priced.has(id));
  const view = viewState();
  const game = $derived(games.find(([id]) => id === view.params.get('cost'))?.[0] ?? null);
  const points = $derived(costPoints(rows, game));
  const best = $derived(points.filter((p) => p.best));

  // Drawn in real pixels, so text keeps its size on a phone.
  let width = $state(960);
  const height = $derived(width < 560 ? 340 : 400);
  const pad = { left: 38, right: 14, top: 26, bottom: 46 };
  const domain = [0.005, 20];
  const ticks = [0.01, 0.1, 1, 10];
  const x = (cost: number) =>
    pad.left +
    ((width - pad.left - pad.right) * Math.log(cost / domain[0])) / Math.log(domain[1] / domain[0]);
  const y = (score: number) =>
    pad.top + (height - pad.top - pad.bottom) * (1 - Math.min(score, 100) / 100);
  const line = $derived(
    best
      .map((p, i) => (i ? `H${x(p.cost)}V${y(p.score)}` : `M${x(p.cost)} ${y(p.score)}`))
      .join('') + `H${width - pad.right}`
  );

  // Tell setups of one model apart by effort, or by tool when the effort is the same.
  function title(point: CostPoint) {
    const twins = points.filter((p) => p !== point && p.model === point.model);
    if (!twins.length) return point.model;
    const parts = point.configuration.split(' · ');
    const effort = parts.at(-1);
    const shared = twins.some((p) => p.configuration.split(' · ').at(-1) === effort);
    return point.model + ' (' + (shared ? parts[0] : effort) + ')';
  }

  // Name frontier setups first, then others where a name still fits. Labels keep clear of the
  // dots and each other, and of the frontier line where there is room.
  type Label = { point: CostPoint; text: string; left: number; top: number; width: number };
  const labels = $derived.by(() => {
    const placed: Label[] = [];
    const crosses = (left: number, top: number, w: number) =>
      best.some((p, i) => {
        const [x1, y1] = [x(p.cost), y(p.score)];
        const next = best[i + 1];
        const x2 = next ? x(next.cost) : width - pad.right;
        const flat = left < x2 && left + w > x1 && top - 2 < y1 && top + 17 > y1;
        const rise =
          next && left - 2 < x2 && left + w + 2 > x2 && top < y1 && top + 15 > y(next.score);
        return flat || rise;
      });
    for (const point of [...best, ...points.filter((p) => !p.best)]) {
      const text = title(point);
      const w = text.length * (point.best ? 6.6 : 6.5);
      const [px, py] = [x(point.cost), y(point.score)];
      const spots = [
        [px - w / 2, py - 25],
        [px - w * 0.3, py - 25],
        [px - w / 2, py + 11],
        [px + 11, py - 8],
        [px - w - 11, py - 8],
        [px - 6, py - 25],
        [px - w + 6, py - 25],
        [px - 6, py + 11],
        [px - w + 6, py + 11]
      ].filter(
        ([left, top]) =>
          left >= pad.left &&
          left + w <= width - 2 &&
          top >= 0 &&
          top + 15 <= y(0) &&
          placed.every(
            (l) =>
              left > l.left + l.width + 6 || left + w + 6 < l.left || Math.abs(top - l.top) > 15
          ) &&
          points.every((p) => {
            if (p === point) return true;
            const [qx, qy] = [x(p.cost), y(p.score)];
            return qx + 7 < left || qx - 7 > left + w || qy + 7 < top || qy - 7 > top + 15;
          })
      );
      const spot = spots.find(([left, top]) => !crosses(left, top, w)) ?? spots[0];
      if (spot) placed.push({ point, text, left: spot[0], top: spot[1], width: w });
    }
    return placed;
  });

  let activeKey = $state<string | null>(null);
  const active = $derived(points.find((p) => p.key === activeKey) ?? null);
  const count = (n: number, noun: string) => n + ' ' + noun + (n === 1 ? '' : 's');
</script>

<section aria-labelledby="cost-title" id="cost" class="section">
  <div class="section-title">
    <div>
      <h2 id="cost-title">Price and strength</h2>
      <p>What each setup's model usage costs per bot, against how well its bots score.</p>
    </div>
    <label>
      <span class="screen-reader">Game</span>
      <select
        value={game ?? ''}
        onchange={(e) => view.update({ cost: e.currentTarget.value || null }, 'cost')}
      >
        <option value="">All games</option>
        {#each games as [id, name] (id)}<option value={id}>{name}</option>{/each}
      </select>
      <ChevronDown size={16} />
    </label>
  </div>
  <div class="panel">
    <div class="key">
      <span><i class="best"></i>Pareto frontier: no other setup is both cheaper and stronger</span>
      <span><i></i>Other setups</span>
    </div>
    <!-- svelte-ignore a11y_no_static_element_interactions -->
    <div class="plot" bind:clientWidth={width} onpointerleave={() => (activeKey = null)}>
      <svg
        {width}
        {height}
        viewBox="0 0 {width} {height}"
        role="group"
        aria-labelledby="cost-title"
      >
        {#each [0, 25, 50, 75, 100] as tick (tick)}
          <line class="grid" x1={pad.left} x2={width - pad.right} y1={y(tick)} y2={y(tick)} />
          <text class="tick" x={pad.left - 8} y={y(tick) + 4} text-anchor="end">{tick}</text>
        {/each}
        {#each ticks as tick (tick)}
          <line class="grid" x1={x(tick)} x2={x(tick)} y1={pad.top} y2={y(0)} />
          <text class="tick" x={x(tick)} y={y(0) + 18} text-anchor="middle">
            {tick < 1 ? dollars(tick) : '$' + tick}
          </text>
        {/each}
        <text class="tick" x={pad.left - 30} y="12">Peer score, %</text>
        <text
          class="tick"
          x={(pad.left + width - pad.right) / 2}
          y={height - 6}
          text-anchor="middle"
        >
          API list price per bot (log scale)
        </text>
        <path class="frontier" d={line} />
        {#each labels as l (l.point.key)}
          <text class="name" class:best={l.point.best} x={l.left + l.width / 2} y={l.top + 12}>
            {l.text}
          </text>
        {/each}
        {#each points as p (p.key)}
          <a
            href={p.href}
            aria-label="{p.model}, {p.configuration}: {dollars(p.cost)} per bot, {p.score.toFixed(
              1
            )}% peer score{p.best ? ', on the frontier' : ''}"
            onpointerenter={() => (activeKey = p.key)}
            onfocus={() => (activeKey = p.key)}
            onblur={() => (activeKey = null)}
          >
            <circle class="hit" cx={x(p.cost)} cy={y(p.score)} r="14" />
            <circle
              class="dot"
              class:best={p.best}
              cx={x(p.cost)}
              cy={y(p.score)}
              r={p.key === activeKey ? 7.5 : 6}
            />
          </a>
        {/each}
      </svg>
      {#if active}
        <div
          class="tip"
          aria-hidden="true"
          style:left={Math.max(8, Math.min(x(active.cost) - 110, width - 228)) + 'px'}
          style:top={(active.score > 60 ? y(active.score) + 16 : y(active.score) - 98) + 'px'}
        >
          <b>{active.model}</b>
          <span>{active.configuration}</span>
          <span><b>{dollars(active.cost)}</b> per bot · <b>{active.score.toFixed(1)}%</b></span>
          <span>
            {count(active.builds, 'bot')}{game ? '' : ' in ' + count(active.games, 'game')}
          </span>
        </div>
      {/if}
    </div>
    <details>
      <summary>Show as a table</summary>
      <div class="scroll">
        <table aria-label="Price and strength">
          <thead>
            <tr>
              <th scope="col">Setup</th>
              <th scope="col">Price per bot</th>
              <th scope="col">Peer score</th>
              <th scope="col">Bots</th>
              {#if !game}<th scope="col">Games</th>{/if}
              <th scope="col">Frontier</th>
            </tr>
          </thead>
          <tbody>
            {#each points as p (p.key)}
              <tr>
                <td>{p.model} <small class="muted">{p.configuration}</small></td>
                <td>{dollars(p.cost)}</td>
                <td>{p.score.toFixed(1)}%</td>
                <td>{p.builds}</td>
                {#if !game}<td>{p.games}</td>{/if}
                <td>{p.best ? 'Yes' : 'No'}</td>
              </tr>
            {/each}
          </tbody>
        </table>
      </div>
    </details>
    <p class="explain">
      {#if game}
        Many setups have only one to three bots here, so close points could swap places.
      {:else}
        Setups with priced bots in at least {minGames} of {games.length} games. They did not all play
        the same games, so pick one game for a closer comparison.
      {/if}
      Time and price limits also differed between setups.
      <a class="text-link" href="/methodology#cost">How prices are worked out</a>
    </p>
  </div>
</section>

<style>
  label {
    position: relative;
  }
  label :global(svg) {
    position: absolute;
    right: 11px;
    top: 12px;
    pointer-events: none;
  }
  select {
    appearance: none;
    min-height: 39px;
    max-width: 230px;
    padding: 0 34px 0 12px;
    border: 1px solid #dcdce7;
    border-radius: 9px;
    background: #fff;
    font-size: 14px;
  }
  .key {
    display: flex;
    flex-wrap: wrap;
    gap: 6px 22px;
    padding: 16px 20px 8px;
    font-size: 13px;
  }
  .key span {
    display: flex;
    align-items: center;
    gap: 8px;
  }
  .key i {
    flex: none;
    width: 10px;
    height: 10px;
    border-radius: 50%;
    background: #8f92a3;
  }
  .key i.best {
    background: var(--purple);
  }
  .plot {
    position: relative;
    margin: 0 12px 12px;
  }
  svg {
    display: block;
    max-width: 100%;
  }
  .grid {
    stroke: var(--row);
  }
  .tick {
    fill: var(--subtle);
    font-size: 12px;
  }
  .frontier {
    fill: none;
    stroke: #ac96f4;
    stroke-width: 2;
  }
  .name {
    fill: var(--subtle);
    font-size: 12.5px;
    text-anchor: middle;
    paint-order: stroke;
    stroke: #fff;
    stroke-width: 4px;
  }
  .name.best {
    fill: var(--ink);
    font-weight: 600;
  }
  .hit {
    fill: transparent;
  }
  .dot {
    fill: #8f92a3;
    stroke: #fff;
    stroke-width: 2;
  }
  .dot.best {
    fill: var(--purple);
  }
  a:focus-visible .dot {
    stroke: var(--ink);
  }
  .tip {
    position: absolute;
    display: grid;
    width: 220px;
    padding: 9px 12px;
    border: 1px solid var(--line);
    border-radius: 9px;
    background: #fff;
    box-shadow: 0 4px 14px #1712301f;
    font-size: 12.5px;
    line-height: 1.45;
    pointer-events: none;
  }
  details {
    border-top: 1px solid var(--line);
    padding: 12px 20px;
    font-size: 13px;
  }
  summary {
    cursor: pointer;
    color: var(--accent);
    font-weight: 570;
  }
  .scroll {
    overflow-x: auto;
    margin-top: 8px;
  }
  th,
  td {
    padding: 7px 10px;
    text-align: right;
    white-space: nowrap;
  }
  th:first-child,
  td:first-child {
    text-align: left;
  }
  .explain {
    border-top: 1px solid var(--line);
    padding: 14px 20px;
    font-size: 13px;
  }
  .explain a {
    font-size: 13px;
  }
  @media (max-width: 620px) {
    .section-title {
      flex-wrap: wrap;
    }
    .plot {
      margin: 0 4px 12px;
    }
    .key,
    details,
    .explain {
      padding-inline: 14px;
    }
  }
</style>
