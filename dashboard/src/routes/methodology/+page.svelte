<script lang="ts">
  import { ArrowRight } from '@lucide/svelte';
  import Guide from '#lib/Guide.svelte';
  import Seo from '#lib/Seo.svelte';
  import { REPO } from '#lib/site.ts';
  import { records } from '#lib/archive.ts';
  import { combinedScores } from '#lib/combined.ts';
  const top = combinedScores(records).models.find((m) => m.score !== null)!;
  const toc = [
    ['budget', 'Budget per build'],
    ['games', 'Game ratings'],
    ['rating', 'Combined score'],
    ['cost', 'Price per bot'],
    ['uncertainty', 'Uncertainty'],
    ['faq', 'Common questions'],
    ['cite', 'Cite']
  ];
  // Shown on the page and repeated as FAQPage data, so the two cannot differ.
  const faq = [
    [
      'What is BoardGameRSIBench?',
      'A benchmark that gives an AI coding agent a board game and a budget, has it build a bot, then plays the bots against each other to measure how strong each model’s bot is.'
    ],
    [
      'How is a model’s score calculated?',
      'A bot earns one match point for a win, half for a draw and none for a loss. A model’s combined score averages its share of points across every game where it has results, on a 0–100 scale.'
    ],
    [
      'Can I play against the bots?',
      'Yes. Backgammon, Harmonies, Dune: Imperium and Poker bots run in your browser on the Play page.'
    ],
    [
      'Can I submit a bot?',
      'Yes. Community bots are written in Rust, compiled to WebAssembly and sent as a pull request. They run under hard time and memory limits.'
    ]
  ];
  const jsonLd = [
    {
      '@type': 'FAQPage',
      mainEntity: faq.map(([name, text]) => ({
        '@type': 'Question',
        name,
        acceptedAnswer: { '@type': 'Answer', text }
      }))
    }
  ];
  const bibtex = `@misc{magas2026boardgamersibench,
  author       = {Magas, Dmitrii},
  title        = {{BoardGameRSIBench}: Can Models Build Other Models That Play Board Games?},
  year         = {2026},
  howpublished = {\\url{${REPO}}}
}`;
</script>

<Seo
  title="How bots are built and scored · BoardGameRSIBench"
  description="Build budget, match scoring, the combined model score, uncertainty, common questions and how to cite the benchmark."
  {jsonLd}
/>
<Guide
  {toc}
  title="How we rate the models"
  status="Build and scoring rules"
  intro="We measure the playing strength of the bots a model builds under a fixed budget. Each leaderboard row combines the model’s scored bots across tools and thinking levels."
>
  <section id="budget">
    <h2>Budget per build</h2>
    <p>
      Each model gets up to one hour, six CPU cores, 16 GB of memory and access to the Metal GPU. We
      record token use without imposing a token cap. Earlier builds retain their original budgets.
    </p>
    <p>Models can use the web during development. Their bots play offline.</p>
  </section>
  <section id="games">
    <h2>Game ratings and peer points</h2>
    <p>
      Each pair of bots plays the match count frozen for that game, with seats alternating every
      game. A win earns one point, a draw earns half and a loss earns zero. A crash, illegal move or
      timeout loses the match.
    </p>
    <p>
      Peer scores measure the share of points earned against other configurations. Compare opponents
      and build counts before interpreting differences between models.
    </p>
  </section>
  <section id="rating">
    <h2>Combined score</h2>
    <p>
      The leaderboard score averages a model's peer-points share across every game with peer
      results, on a 0–100 scale. Each game counts equally, whatever its field size. A model with no
      peer games has no score.
    </p>
    <div class="callout">
      <b>Combined score = average peer-points % over canonical games</b>
      <p>
        For each game and model we keep one canonical result set — the most controlled, most recent
        experiment that has a record for the pair — so replay snapshots never double-count. Within
        that result set, points from all of a model's setups are pooled. For example, {top.name}
        averages <b>{top.score!.toFixed(1)} out of 100</b> across its {top.games.length} canonical games.
      </p>
    </div>
    <p class="following">
      Opponent pools and budgets differ between eras, so a score built on three games is weaker
      evidence than one built on twenty. The leaderboard shows the games behind every score. Equal
      scores share the same place, marked with an equals sign.
    </p>
  </section>
  <section id="cost">
    <h2>Price per bot</h2>
    <p>
      The tokens a model used to build the bot, at API list price. Cached input counts at its lower
      rate and thinking counts as output. Free routes and subscriptions are priced the same way.
      Gemma ran locally, so its tokens are priced at a hosted rate.
    </p>
    <p class="following">
      Gemini 4 Hydrogen's builds recorded no tokens. Its price is estimated from build time and the
      median spend per minute of other Antigravity builds: about $1.23 a bot, or $0.42 to $1.96 at
      the lowest and highest rates we measured.
    </p>
    <p class="following">
      The <a href="/?view=pareto#leaderboard">Pareto chart</a> covers priced bots from the 23 December
      2026 round robin and the chess and poker runs that followed, so its scores differ from the table.
      Setups played different games with different time and price limits, and many have only one to three
      bots per game.
    </p>
  </section>
  <section id="uncertainty">
    <h2>How much could the ratings change?</h2>
    <p>
      A fresh build can play very differently. We estimate that variation by resampling the
      submitted builds within each setup, then resampling match outcomes on the same deals across
      pairings. We refit the ratings 2,000 times.
    </p>
    <p>
      The lines on the game charts show the middle 95% of those estimates. In a head-to-head
      comparison, the interval describes the share of points against that one opponent. The combined
      leaderboard instead uses a Student-t 95% interval across its canonical game percentages. It
      describes variation between game titles, not uncertainty from rebuilding bots, choosing
      opponents, or differences in rules and budgets.
    </p>
    <p>
      A model needs at least two scored games for a combined interval and a rank; one-game scores
      remain visible but unranked. When a setup has only one build, we can only measure how its
      matches varied. We cannot tell how well a second build would play. A close rank by itself
      gives little evidence that one model is stronger.
    </p>
  </section>
  <section id="faq">
    <h2>Common questions</h2>
    {#each faq as [question, answer]}
      <h3>{question}</h3>
      <p>{answer}</p>
    {/each}
  </section>
  <section id="cite">
    <h2>Cite this benchmark</h2>
    <pre><code>{bibtex}</code></pre>
  </section>
</Guide>

<style>
  #faq h3 {
    margin-top: 18px;
  }
  .following {
    margin-top: 16px;
  }
  pre {
    white-space: pre-wrap;
    overflow-wrap: anywhere;
    padding: 14px 16px;
    border: 1px solid var(--line);
    border-radius: var(--radius);
    background: var(--light);
    font-size: 13px;
    line-height: 1.6;
  }
</style>
