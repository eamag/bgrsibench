<script lang="ts">
  import Seo from '#lib/Seo.svelte';
  import { AUTHOR, REPO, SITE, SITE_NAME, SUMMARY } from '#lib/site.ts';
  const jsonLd = [
    { '@type': 'WebSite', url: SITE + '/', name: SITE_NAME, description: SUMMARY, sameAs: [REPO] },
    {
      '@type': 'Dataset',
      name: SITE_NAME + ' results',
      description:
        'Match points, confidence intervals and head-to-head pairings of board game bots built by AI coding agents.',
      url: SITE + '/',
      creator: { '@type': 'Person', name: AUTHOR },
      license: 'https://opensource.org/licenses/MIT',
      isAccessibleForFree: true,
      distribution: ['results.csv', 'matchups.csv'].map((file) => ({
        '@type': 'DataDownload',
        encodingFormat: 'text/csv',
        contentUrl: SITE + '/data/' + file
      }))
    }
  ];
  import Leaderboard from '#lib/Leaderboard.svelte';
  import PlayArt from '#lib/PlayArt.svelte';
</script>

<Seo
  title="BoardGameRSIBench: can AI models build better board game bots?"
  description="AI coding agents build bots for board games, and the bots play each other. See the model leaderboard, results per game, and play the bots in your browser."
  {jsonLd}
/>
<div class="hero">
  <div class="wrap between">
    <div>
      <h1>Can models build <span>better game bots?</span></h1>
      <p>
        A live benchmark asking whether AI can build other models that play board games — new games
        every month, fixed budgets, and verifiable traces.
      </p>
      <p>
        <a class="text-link" href="/build/backgammon">Try your agent</a> ·
        <a class="text-link" href="/play">Play a bot</a> ·
        <a class="text-link" href="/methodology">How it works</a>
      </p>
    </div>
    <div class="boards">
      <a href="/play?game=backgammon" aria-label="Play Backgammon"><PlayArt game="backgammon" /></a>
      <a href="/play?game=harmonies" aria-label="Play Harmonies"><PlayArt game="harmonies" /></a>
    </div>
  </div>
</div>
<div class="wrap content">
  <Leaderboard />
  <section class="overview-grid" aria-label="About BoardGameRSIBench">
    <div class="panel info">
      <h2>Core features</h2>
      <ul>
        <li>
          <strong>A speedrun for every game</strong> — each game is an open track where anyone can keep
          building stronger bots under the same budget and PR them onto the leaderboard.
        </li>
        <li><strong>Never stale or leaked</strong> — new games come out every month.</li>
        <li><strong>Play on the web</strong> — play against the strongest bots in your browser.</li>
      </ul>
    </div>
    <div class="panel info">
      <h2>Research questions</h2>
      <ul>
        <li>How fast are models improving at creating bots?</li>
        <li>
          Can small models improve themselves to play better, and what’s stopping them?
          <span class="tba">TBA</span>
        </li>
      </ul>
    </div>
  </section>
</div>

<style>
  .hero {
    background: linear-gradient(105deg, light-dark(#faf9ff, #1b1928), light-dark(#efebff, #251f40));
    border-bottom: 1px solid light-dark(#e6e1f7, #322c4d);
  }
  .hero .wrap {
    padding-block: 32px;
    gap: 24px;
  }
  h1 {
    font-size: clamp(30px, 3vw, 42px);
    letter-spacing: -0.045em;
  }
  h1 span {
    color: var(--purple);
  }
  p {
    max-width: 64ch;
    margin-top: 10px;
  }
  .boards {
    display: flex;
    width: 30%;
    max-width: 330px;
    flex: none;
  }
  .boards a {
    width: 50%;
    transform: rotate(-6deg);
  }
  .boards a + a {
    transform: rotate(6deg);
  }
  .boards a:hover {
    transform: translateY(-3px);
  }
  .content {
    padding-top: 28px;
  }
  .overview-grid {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 16px;
    margin-top: 28px;
  }
  .info {
    padding: clamp(18px, 2.2vw, 24px);
  }
  .info h2 {
    font-size: 16px;
    margin-bottom: 10px;
  }
  .info ul {
    margin: 0;
    padding-left: 18px;
    display: grid;
    gap: 8px;
    color: var(--text);
    font-size: 14px;
    line-height: 1.5;
  }
  .tba {
    display: inline-block;
    margin-left: 6px;
    padding: 1px 7px;
    border-radius: 999px;
    background: var(--tint);
    color: var(--accent);
    font-size: 11px;
    font-weight: 650;
    letter-spacing: 0.02em;
    vertical-align: middle;
  }
  @media (max-width: 760px) {
    .boards {
      display: none;
    }
    .hero .wrap {
      padding-block: 22px;
    }
    .overview-grid {
      grid-template-columns: minmax(0, 1fr);
    }
  }
</style>
