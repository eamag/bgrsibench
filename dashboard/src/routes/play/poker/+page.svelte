<script lang="ts">
  import Seo from '#lib/Seo.svelte';
  import { ArrowLeft, ArrowRight } from '@lucide/svelte';
  import GameMark from '#lib/GameMark.svelte';
  import PokerGame from '#lib/games/poker/PokerGame.svelte';

  const HANDS = [
    ['Straight flush', 'five in a row, all one suit'],
    ['Four of a kind', 'four cards of one rank'],
    ['Full house', 'three of a kind and a pair'],
    ['Flush', 'five cards of one suit'],
    ['Straight', 'five in a row'],
    ['Three of a kind', 'three cards of one rank'],
    ['Two pair', 'two different pairs'],
    ['Pair', 'two cards of one rank'],
    ['High card', 'none of these']
  ];
</script>

<Seo
  title="Poker (No-Limit Hold'em) · Play · BoardGameRSIBench"
  description="Play heads-up no-limit Texas Hold'em against Claude Sonnet 5.6's bot in your browser, on the benchmark's own poker engine."
/>
<div class="wrap page">
  <div class="between topbar">
    <a class="crumb back" href="/play"><ArrowLeft size={16} />All playable games</a>
    <a class="text-link" href="/games/poker">Benchmark standings <ArrowRight size={15} /></a>
  </div>
  <div class="page-head row title">
    <GameMark id="poker" />
    <div>
      <h1>Poker</h1>
      <p>
        Heads-up no-limit Texas Hold’em against the bot Claude Sonnet 5.6 built, on the benchmark’s
        own engine.
      </p>
    </div>
  </div>
  <PokerGame />
  <section class="notes">
    <div>
      <h2>Rules</h2>
      <p>
        Each player gets two cards and shares five on the board. The best five-card hand wins the
        pot, unless someone folds first. You bet before the flop (three cards), after it, after the
        turn (one card) and after the river (one card).
      </p>
      <p>
        Both players start every hand with 200 chips. The dealer posts 1 and acts first before the
        flop. The other player posts 2 and acts first after it. The dealer changes every hand.
        Whoever has won more chips at the end takes the match. A match lasts 50 hands, as in the
        benchmark.
      </p>
    </div>
    <div>
      <h2>Hands, best first</h2>
      <ol>
        {#each HANDS as [name, text] (name)}<li><b>{name}:</b> {text}</li>{/each}
      </ol>
    </div>
  </section>
  <p class="hint credit">
    The bot’s trained strategy and Rust code are its own. Its Python part was rewritten in Rust to
    run in a browser, so it may choose different moves from the benchmark bot. It sees only its own
    cards. The engine uses
    <a
      class="text-link"
      href="https://github.com/eamag/bgrsibench/blob/main/benchmark/rust_games/poker/NOTICE"
    >
      rs_poker
    </a>
    (Apache 2.0).
  </p>
</div>

<style>
  .topbar {
    flex-wrap: wrap;
    margin-bottom: 18px;
  }
  .back {
    margin-bottom: 0;
  }
  .title {
    gap: 14px;
  }
  .title > div {
    min-width: 0;
  }
  .title h1 {
    font-size: clamp(24px, 3vw, 34px);
  }
  .title p {
    margin-top: 4px;
    font-size: 15px;
  }
  .notes {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(min(100%, 320px), 1fr));
    gap: 28px;
    margin-top: 36px;
  }
  .notes h2 {
    font-size: 20px;
    margin-bottom: 8px;
  }
  .notes p + p {
    margin-top: 10px;
  }
  .notes ol {
    padding-left: 22px;
    color: var(--text);
  }
  @media (max-width: 640px) {
    .title {
      margin-bottom: 14px;
    }
    .title p {
      display: none;
    }
  }
  .credit {
    margin-top: 28px;
    max-width: 90ch;
  }
  .credit a {
    font-size: inherit;
  }
</style>
