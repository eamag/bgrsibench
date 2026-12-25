<script lang="ts">
  import Guide from '#lib/Guide.svelte';
  import Seo from '#lib/Seo.svelte';
  import { base, comparedGames, gain, name, results } from '#lib/directions.ts';
  const toc = [
    ['what', 'What are directions?'],
    ['example', 'Example'],
    ['results', 'Results']
  ];
</script>

<Seo
  title="What are directions? · BoardGameRSIBench"
  description="One model builds a bot after reading a short description of a strong bot. See how much it helps."
/>
<Guide
  {toc}
  title={name}
  status="Experiment"
  intro="Can a model build a better bot if we tell it how a strong bot plays?"
>
  <section id="what">
    <h2>What are directions?</h2>
    <p>
      Directions are a description, at most 200 words long, of the strategy one strong bot uses. We
      wrote each one from that bot's code and build notes. {base} got one for each game at the end of
      its usual build prompt, without the name of the model behind it, and could use it, change it or
      ignore it. It did not get the bot's code.
    </p>
    <p>These bots are not ranked, because the other models built theirs without this help.</p>
  </section>
  <section id="example">
    <h2>Example</h2>
    <p>Part of the directions for Monopoly Deal, from a bot by GPT-6.1 Terra:</p>
    <div class="callout">
      <p>
        Score each legal action with fixed rules, looking into its follow-up choices, and play the
        best. Completing a third set beats everything.
      </p>
      <p>
        <b>Banking.</b> Bank cards you would not miss, and less once the bank reaches 8.
      </p>
      <p><b>Just Say No.</b> Always play it when offered.</p>
    </div>
  </section>
  <section id="results">
    <h2>Results</h2>
    <p>
      {base} scored {gain.toFixed(0)} points higher on average with directions, across the {comparedGames}
      games we can compare. Each game has only one build with directions, and builds of the same setup
      often differ by about 17 points. Only the gain in Duel for Middle-earth is clearly larger than that.
    </p>
    <div class="scroll">
      <table aria-label="Results with and without directions">
        <thead>
          <tr>
            <th scope="col">Game</th>
            <th scope="col">Directions from</th>
            <th scope="col" class="right">With</th>
            <th scope="col" class="right">Without</th>
          </tr>
        </thead>
        <tbody>
          {#each results as r (r.id)}
            <tr>
              <td><a href={'/games/' + r.id}>{r.name}</a></td>
              <td>{r.source}</td>
              <td class="right">{r.score.toFixed(1)}%</td>
              <td class="right">
                {#if r.baseline !== null}
                  {r.baseline.toFixed(1)}%
                {:else}—{/if}
              </td>
            </tr>
          {/each}
        </tbody>
      </table>
    </div>
    <p class="note">
      Share of match points against the other models' bots. “Without” averages {base}'s earlier
      builds: three per game, one in Dune. Its earlier Can’t Stop bots do not work on the current
      game engine. These scores differ from the game pages, which also count matches between {base} bots.
    </p>
  </section>
</Guide>

<style>
  .scroll {
    overflow-x: auto;
    margin-top: 18px;
  }
  table {
    width: 100%;
    font-size: 14px;
  }
  th,
  td {
    text-align: left;
    padding: 10px 8px;
  }
  th {
    font-size: 12px;
    color: var(--subtle);
    font-weight: 560;
  }
  tbody tr {
    border-top: 1px solid var(--row);
  }
  .right {
    text-align: right;
    white-space: nowrap;
  }
  .note {
    font-size: 14px;
    margin-top: 14px;
  }
</style>
