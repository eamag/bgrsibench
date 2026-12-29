<script lang="ts">
  import Guide from '#lib/Guide.svelte';
  import Seo from '#lib/Seo.svelte';
  import { hy41, muse11, type DirectedModel } from '#lib/directions.ts';
  const toc = [
    ['what', 'What are directions?'],
    ['example', 'Example'],
    [muse11.id, muse11.model],
    [hy41.id, hy41.model]
  ];
</script>

{#snippet table(m: DirectedModel, before: string)}
  <div class="scroll">
    <table aria-label={m.model + ' results with directions'}>
      <thead>
        <tr>
          <th scope="col">Game</th>
          <th scope="col">Directions from</th>
          <th scope="col" class="right">With</th>
          <th scope="col" class="right">{before}</th>
        </tr>
      </thead>
      <tbody>
        {#each m.results as r (r.id)}
          <tr>
            <td><a href={'/games/' + r.id}>{r.name}</a></td>
            <td>{r.source}</td>
            <td class="right">{r.score.toFixed(1)}%</td>
            <td class="right">{r.before === null ? '—' : r.before.toFixed(1) + '%'}</td>
          </tr>
        {/each}
      </tbody>
    </table>
  </div>
{/snippet}

<Seo
  title="What are directions? · BoardGameRSIBench"
  description="Models build a bot after reading a short description of a strong bot. See how they score."
/>
<Guide
  {toc}
  title="Building with directions"
  status="Experiment"
  intro="Can a model build a better bot if we tell it how a strong bot plays?"
>
  <section id="what">
    <h2>What are directions?</h2>
    <p>
      Directions are a description, at most 200 words long, of the strategy one strong bot uses. We
      wrote each one from that bot's code and build notes. The model gets it at the end of its usual
      build prompt, without the name of the model behind it, and can use it, change it or ignore it.
      It does not get the bot's code.
    </p>
    <p>
      These bots are not ranked, because the other models built theirs without this help. Scores are
      shares of match points against other models' bots, with one build per game. Builds of the same
      setup often differ by about 17 points.
    </p>
  </section>
  <section id="example">
    <h2>Example</h2>
    <p>Part of the directions for Monopoly Deal, from a bot by GPT-6.1 Terra:</p>
    <div class="callout">
      <p>
        Score each legal action with fixed rules, looking into its follow-up choices, and play the
        best. Completing a third set beats everything.
      </p>
      <p><b>Banking.</b> Bank cards you would not miss, and less once the bank reaches 8.</p>
      <p><b>Just Say No.</b> Always play it when offered.</p>
    </div>
  </section>
  <section id={muse11.id}>
    <h2>{muse11.model}</h2>
    <p>
      With directions it scored {muse11.gain.toFixed(0)} points higher on average across the
      {muse11.comparedGames} games we can compare. Only the gain in Duel for Middle-earth is clearly larger
      than the usual difference between builds.
    </p>
    {@render table(muse11, 'Without')}
    <p class="note">
      “Without” averages its earlier builds: three per game, one in Dune. Its earlier Can’t Stop
      bots do not work on the current game engine.
    </p>
  </section>
  <section id={hy41.id}>
    <h2>{hy41.model}</h2>
    <p>
      It scored higher than our older Hy4 Flash bots in two games and lower in three. We have no
      Hy4.1 bots built without directions, so this does not show what the directions changed.
    </p>
    {@render table(hy41, 'Older Hy4 Flash')}
    <p class="note">
      OpenCode's free usage limit interrupted four builds: Dune, Havannah, Amazons and Can’t Stop.
      The Can’t Stop bot was unfinished and lost most games on time. The older Dune bot does not
      work on the current game engine. The opponents differ slightly from Muse Ember's.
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
