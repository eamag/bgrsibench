<script lang="ts">
  import Seo from '#lib/Seo.svelte';
  import {
    ArrowLeft,
    ArrowRight,
    Bot,
    Coins,
    Crown,
    Droplets,
    GraduationCap,
    Layers,
    Play,
    Shield,
    Sparkles,
    Swords,
    Trophy,
    Users,
    Zap
  } from '@lucide/svelte';
  import GameMark from '#lib/GameMark.svelte';

  interface Leader {
    name: string;
    passive: string;
    signet: string;
    opener: string;
  }

  const LEADERS: Leader[] = [
    {
      name: 'Paul Atreides',
      passive: 'You may always look at the top card of your deck.',
      signet: 'Draw a card.',
      opener:
        'Perfect-information leader. Peek before every shuffle-sensitive choice, trash aggressively with Selective Breeding, and convert the free card flow into an early High Council seat.'
    },
    {
      name: 'Duke Leto Atreides',
      passive: 'Sending an agent to a Landsraad space costs you 1 Solari less.',
      signet: 'Pay 1 Spice to gain 1 Influence with a faction where an opponent leads you.',
      opener:
        'Rush the Landsraad: a discounted 4-Solari High Council or 7-Solari Swordmaster comes a full round early. Bank the signet to snipe a 2-Influence VP on a contested track.'
    },
    {
      name: 'Baron Vladimir Harkonnen',
      passive:
        'During setup, secretly choose two factions. The first time you deploy 4+ troops in a single turn, gain 1 Influence with each.',
      signet: 'Pay 1 Solari to draw an Intrigue card.',
      opener:
        'Build a troop stockpile (Rally Troops, Hardy Warriors), then detonate with one 4+ deploy — Heighliner and Hardy Warriors both qualify. Cycle the signet for combat Intrigue.'
    },
    {
      name: 'Glossu “The Beast” Rabban',
      passive: 'Begin the game with 1 extra Spice and 1 extra Solari.',
      signet: 'Recruit 1 troop, or 2 troops if you hold an Alliance.',
      opener:
        'The fastest start in the box: the bonus resources fund an early buy or a turn-1 economy spike. Keep troops flowing and contest every Tier I conflict while rivals are still building.'
    },
    {
      name: 'Countess Ariana Thorvald',
      passive: 'Whenever you harvest Spice, gain 1 less and draw a card.',
      signet: 'Gain 1 Water.',
      opener:
        'Card-velocity engine. The signet Water feeds Hagga Basin and the Great Flat every round, and each harvest replaces itself — prioritize card quality and Reveal-turn buys.'
    },
    {
      name: 'Earl Memnon Thorvald',
      passive: 'When you take your seat on the High Council, gain 1 Influence with any faction.',
      signet: 'Gain 1 Spice.',
      opener:
        'Hard-rush High Council: the free Influence is a head start toward a 2-Influence VP or an Alliance steal. The signet Spice trickles toward Sell Melange and Conspire turns.'
    },
    {
      name: 'Count Ilban Richese',
      passive: 'When you send an agent to a space that costs Solari, draw a card.',
      signet: 'Gain 1 Solari.',
      opener:
        'Every Solari space cantrips — Swordmaster, High Council, Mentat, and Rally Troops all replace themselves. Chain discounted-feeling buys and let the signet drip-fund the 8 for Swordmaster.'
    },
    {
      name: 'Helena Richese',
      passive: 'Enemy agents do not block your agents at Landsraad or City spaces.',
      signet:
        'Remove and replace a card in the Imperium Row. During your Reveal this round, you may acquire the removed card for 1 less.',
      opener:
        'Take contested seats with impunity — Swordmaster and High Council are never blocked for you. Use the signet to set up discounted bombs and deny rivals their key row cards.'
    }
  ];
</script>

<Seo
  title="Dune: Imperium Strategy Guide · Play · BoardGameRSIBench"
  description="Master Dune: Imperium (Ashen Concord: Founding): the 10 VP race, Swordmaster vs High Council openings, spice economy, faction alliances, deck trashing, combat tempo, all 8 leaders, and beating the AI."
/>

<div class="wrap page">
  <div class="topbar between">
    <nav class="crumbs" aria-label="Breadcrumb">
      <a class="crumb back" href="/play/dune"><ArrowLeft size={16} />Play Dune</a>
      <a class="crumb back" href="/play"><ArrowLeft size={16} />All games</a>
    </nav>
    <a class="text-link standings" href="/games/rs_dune_imperium">
      Historical WASM standings <ArrowRight size={15} />
    </a>
  </div>

  <header class="panel hero">
    <div class="row hero-top">
      <GameMark id="dune" />
      <div class="hero-text">
        <p class="kicker">Ashen Concord: Founding · Base game</p>
        <h1>Dune: Imperium Strategy Guide</h1>
      </div>
    </div>
    <p class="lede">
      Ten rounds, four rivals, one desert planet. This guide turns the base-game systems — agents,
      persuasion, spice, influence, and steel — into a repeatable plan for reaching 10 Victory
      Points before anyone else at the table.
    </p>
    <div class="cta-row">
      <a class="primary button" href="/play/dune?mode=tutorial">
        <GraduationCap size={17} />Interactive Tutorial
      </a>
      <a class="button" href="/play/dune"><Play size={17} />Play Dune</a>
    </div>
    <dl class="quick-stats">
      <div>
        <dt>Race target</dt>
        <dd>10 VP</dd>
      </div>
      <div>
        <dt>Rounds, max</dt>
        <dd>10</dd>
      </div>
      <div>
        <dt>Players</dt>
        <dd>4</dd>
      </div>
      <div>
        <dt>Leaders</dt>
        <dd>8</dd>
      </div>
    </dl>
    <p class="hint translate">
      Name key for the Ashen Concord client: Solari → Crowns, Spice → Emberstone, Water →
      Condensate, Persuasion → Authority, Intrigue → Scheme, VP → Renown, Swordmaster → Field
      Commander, Mentat → Analyst, Imperium Row → Concord Row.
    </p>
  </header>

  <nav class="toc" aria-label="Guide sections">
    <a href="#the-race"><Trophy size={15} />1. The 10 VP Race</a>
    <a href="#opening-fork"><Zap size={15} />2. Swordmaster vs High Council</a>
    <a href="#economy"><Coins size={15} />3. Resource Economy</a>
    <a href="#factions"><Users size={15} />4. Factions &amp; Alliances</a>
    <a href="#deck"><Layers size={15} />5. Deck-Building</a>
    <a href="#combat"><Swords size={15} />6. Combat &amp; Intrigue</a>
    <a href="#leaders"><Crown size={15} />7. Leader Guide</a>
    <a href="#vs-ai"><Bot size={15} />8. Beating the AI</a>
  </nav>

  <div class="guide">
    <section id="the-race" class="panel guide-card" aria-labelledby="the-race-title">
      <p class="section-badge">Chapter 1</p>
      <h2 id="the-race-title">How a Game Is Won (The 10 VP Race)</h2>
      <p>
        Four leaders start at 1 VP with 2 agents and 3 troops in the garrison. The game runs up to
        10 rounds, and it ends as soon as someone reaches 10 VP at the end of a round — or after
        round 10, when the highest score wins. Final ties break on most Spice, then most Solari, so
        a stocked treasury doubles as a tiebreak weapon.
      </p>
      <h3>The five phases of every round</h3>
      <ol class="phases">
        <li>
          <strong>Round Start</strong> — Reveal the round's conflict and refresh the board. Tier I fights
          in round 1, Tier II spans rounds 2–6, and Tier III closes rounds 7–10.
        </li>
        <li>
          <strong>Agent Turns</strong> — In turn order, each player either sends one agent (play a card
          with a matching icon, pay the space cost, resolve it) or Reveals.
        </li>
        <li>
          <strong>Reveal Turns</strong> — Once you Reveal, your agent phase is over: total the Persuasion
          and Swords on your remaining hand, then spend Persuasion on Imperium Row cards and reserves.
        </li>
        <li>
          <strong>Combat</strong> — Players commit Intrigue, then strength is compared: every troop in
          the conflict is worth 2, every revealed Sword is worth 1.
        </li>
        <li>
          <strong>Makers &amp; Recall</strong> — Collect conflict rewards, recall agents, draw back up
          to 5 cards, and pass first player.
        </li>
      </ol>
      <h3>Where Victory Points come from</h3>
      <!-- svelte-ignore a11y_no_noninteractive_tabindex -->
      <div class="table-scroll" tabindex="0">
        <table>
          <thead>
            <tr>
              <th scope="col">Source</th>
              <th scope="col">VP</th>
              <th scope="col">Notes</th>
            </tr>
          </thead>
          <tbody>
            <tr>
              <td>Conflicts, Tier I first place</td>
              <td class="num">0–1</td>
              <td>Two of the four Skirmishes pay 1 VP; the other two pay resources + Influence.</td>
            </tr>
            <tr>
              <td>Conflicts, Tier II first place</td>
              <td class="num">0–1</td>
              <td>
                Five of ten mid-game conflicts pay 1 VP; the rest pay Solari, Spice, or Influence.
              </td>
            </tr>
            <tr>
              <td>Conflicts, Tier III first place</td>
              <td class="num">0–2</td>
              <td>All three Battles pay 2 VP. Grand Vision is the exception: Influence, not VP.</td>
            </tr>
            <tr>
              <td>Faction 2-Influence</td>
              <td class="num">+1 each</td>
              <td>Permanent once earned. Four tracks means up to 4 safe, unstealable VP.</td>
            </tr>
            <tr>
              <td>Faction 4-Influence Alliance</td>
              <td class="num">+1 each</td>
              <td>Stealable: whoever most recently reached 4 Influence holds it and its VP.</td>
            </tr>
            <tr>
              <td><em>The Spice Must Flow</em></td>
              <td class="num">+1 each</td>
              <td>
                Costs 9 Persuasion from the reserves. There are 10 copies — a whole VP engine.
              </td>
            </tr>
            <tr>
              <td>Intrigue cards</td>
              <td class="num">Varies</td>
              <td>
                Endgame plots such as <em>Corner the Market</em> (1 VP per 10 Solari) and
                <em>Plans Within Plans</em> (1 VP per pair of Intrigue held).
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <p class="takeaway">
        <strong>The winning formula:</strong> bank the safe points first (2-Influence marks and
        mid-tier conflicts), then sprint with Tier III Battles and <em>The Spice Must Flow</em>
        buys in the final rounds.
      </p>
    </section>

    <section id="opening-fork" class="panel guide-card" aria-labelledby="opening-fork-title">
      <p class="section-badge">Chapter 2</p>
      <h2 id="opening-fork-title">The Opening Fork: Swordmaster vs. High Council</h2>
      <p>
        The single biggest decision of the early game is which permanent seat to buy with your first
        pile of Solari. Both live on Landsraad-icon spaces, so keep a <em>Dagger</em> or your
        <em>Signet Ring</em> in hand on the turn you commit.
      </p>
      <!-- svelte-ignore a11y_no_noninteractive_tabindex -->
      <div class="table-scroll" tabindex="0">
        <table>
          <thead>
            <tr>
              <th scope="col">Seat</th>
              <th scope="col">Cost</th>
              <th scope="col">Effect</th>
              <th scope="col">Take it when…</th>
            </tr>
          </thead>
          <tbody>
            <tr>
              <td><strong>Swordmaster</strong></td>
              <td class="num">8 Solari</td>
              <td>Permanent 3rd agent every round.</td>
              <td>
                You have reliable Solari (Secure Contract, Wealth, Sell Melange, Emperor spaces) by
                rounds 3–4. It compounds over 6+ remaining rounds — the strongest long game.
              </td>
            </tr>
            <tr>
              <td><strong>High Council</strong></td>
              <td class="num">5 Solari</td>
              <td>Permanent +2 Persuasion on every Reveal.</td>
              <td>
                You want power now. Reachable round 2–3, it turns average hands into 6–9 Persuasion
                reveals that buy <em>The Spice Must Flow</em> and the row's best cards.
              </td>
            </tr>
            <tr>
              <td><strong>Mentat</strong></td>
              <td class="num">2 Solari</td>
              <td>Rents a 3rd agent for one round and draws 1 card.</td>
              <td>
                You need one more action before committing — a tempo bridge to either seat, or a
                cheap extra deploy on a key conflict round.
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <h3>Tempo guide</h3>
      <ul class="tips">
        <li>
          <strong>Round 1–2 is about Solari.</strong> Secure Contract pays 3 Solari for one agent with
          no cost — the cleanest opener in the game. Wealth pays 2 plus Emperor Influence.
        </li>
        <li>
          <strong>High Council first is the default.</strong> Five Solari is one Secure Contract plus
          a little help, and +2 Persuasion immediately upgrades every Reveal for the rest of the game.
        </li>
        <li>
          <strong>Swordmaster first is the greedy line.</strong> Saving to 8 delays your power spike,
          but a round-3 Swordmaster means 7+ rounds of triple actions. Only take this line with a clear
          Solari plan — stalling at 6–7 Solari with no seat is how games are lost.
        </li>
        <li>
          <strong>Buy both by mid-game.</strong> The fork is about order, not exclusivity. A round-2 High
          Council into a round-4 Swordmaster is one of the strongest curves available.
        </li>
      </ul>
    </section>

    <section id="economy" class="panel guide-card" aria-labelledby="economy-title">
      <p class="section-badge">Chapter 3</p>
      <h2 id="economy-title">Resource Economy &amp; Conversion Chain</h2>
      <p>
        Spice is the headline resource, but <strong>Water is the tightest bottleneck</strong>: every
        serious harvest and muster turn runs through it. Track where Water is spent and where it is
        minted, and you will never stall a big round for want of a drop.
      </p>
      <div class="split-panels">
        <div>
          <h3><Droplets size={16} /> Water spent</h3>
          <ul class="tips">
            <li><strong>Hagga Basin</strong> — 1 Water → 2 Spice (plus combat deploy).</li>
            <li><strong>Great Flat</strong> — 2 Water → 3 Spice (plus combat deploy).</li>
            <li><strong>Research Station</strong> — 2 Water → draw 3 cards.</li>
            <li><strong>Hardy Warriors</strong> — 1 Water → 2 troops + Fremen Influence.</li>
          </ul>
        </div>
        <div>
          <h3><Sparkles size={16} /> Water minted</h3>
          <ul class="tips">
            <li><strong>Stillsuits</strong> — +1 Water + Fremen Influence, free.</li>
            <li>
              <strong>Sietch Tabr</strong> — +1 Water, +1 troop, combat deploy (needs Fremen 2).
            </li>
            <li><strong>Heighliner</strong> — +2 Water alongside 5 troops.</li>
            <li>
              <strong>Conflicts &amp; signets</strong> — Desert Power, Skirmish III, and the Countess
              signet.
            </li>
          </ul>
        </div>
      </div>
      <h3>Sell Melange: the Spice → Solari ladder</h3>
      <p>
        Whenever you visit Sell Melange you may convert 2–5 Spice into Solari in one visit. The
        payout curve rewards small, frequent sales:
      </p>
      <!-- svelte-ignore a11y_no_noninteractive_tabindex -->
      <div class="table-scroll" tabindex="0">
        <table>
          <thead>
            <tr>
              <th scope="col">Spice sold</th>
              <th scope="col">Solari gained</th>
              <th scope="col">Solari per Spice</th>
            </tr>
          </thead>
          <tbody>
            <tr>
              <td class="num">2</td>
              <td class="num">6</td>
              <td class="num"><strong>3.00 — best rate</strong></td>
            </tr>
            <tr>
              <td class="num">3</td>
              <td class="num">8</td>
              <td class="num">2.67</td>
            </tr>
            <tr>
              <td class="num">4</td>
              <td class="num">10</td>
              <td class="num">2.50</td>
            </tr>
            <tr>
              <td class="num">5</td>
              <td class="num">12</td>
              <td class="num">2.40</td>
            </tr>
          </tbody>
        </table>
      </div>
      <ul class="tips">
        <li>
          <strong>Two Spice for six Solari is the most efficient conversion in the game.</strong>
          Selling in pairs across two visits beats one 5-Spice sale (12 Solari for 4 Spice vs. 12 for
          5) — when you can spare the agent turns.
        </li>
        <li>
          <strong>Bulk sales buy tempo, not value.</strong> A 5-for-12 funds a Swordmaster in a single
          visit. Take the worse rate when the seat or swing turn cannot wait a round.
        </li>
        <li>
          <strong>Spend 6 Spice on Heighliner for swing turns.</strong> Five troops plus 2 Water (and
          Spacing Guild Influence, with combat deploy) can flip a Tier III Battle on its own — the premier
          late-game use of a spice stockpile.
        </li>
      </ul>
    </section>

    <section id="factions" class="panel guide-card" aria-labelledby="factions-title">
      <p class="section-badge">Chapter 4</p>
      <h2 id="factions-title">Faction Tracks &amp; Alliance Tactics</h2>
      <p>
        Every visit to a faction space grants 1 Influence with that faction, and Influence also
        flows from conflicts, Intrigue, card effects, and leader abilities. Each of the four tracks
        pays out twice:
      </p>
      <!-- svelte-ignore a11y_no_noninteractive_tabindex -->
      <div class="table-scroll" tabindex="0">
        <table>
          <thead>
            <tr>
              <th scope="col">Faction</th>
              <th scope="col">Climb via</th>
              <th scope="col">2 Influence</th>
              <th scope="col">4 Influence</th>
            </tr>
          </thead>
          <tbody>
            <tr>
              <td><strong>Emperor</strong></td>
              <td>Wealth (2 Solari), Conspire (pay 4 Spice: 5 Solari + 2 troops)</td>
              <td class="num">+1 VP</td>
              <td>Alliance +1 VP</td>
            </tr>
            <tr>
              <td><strong>Spacing Guild</strong></td>
              <td>Foldspace, Heighliner (pay 6 Spice: 5 troops + 2 Water)</td>
              <td class="num">+1 VP</td>
              <td>Alliance +1 VP</td>
            </tr>
            <tr>
              <td><strong>Bene Gesserit</strong></td>
              <td>Secrets (draw Intrigue), Selective Breeding (pay 2 Spice: trash + draw 2)</td>
              <td class="num">+1 VP</td>
              <td>Alliance +1 VP</td>
            </tr>
            <tr>
              <td><strong>Fremen</strong></td>
              <td>Stillsuits (+1 Water), Hardy Warriors (pay 1 Water: 2 troops)</td>
              <td class="num">+1 VP</td>
              <td>Alliance +1 VP</td>
            </tr>
          </tbody>
        </table>
      </div>
      <ul class="tips">
        <li>
          <strong>Spread to 2 across multiple tracks first.</strong> Four unstealable VP from four second
          pips is the safest foundation in the game — chase it before committing to any single Alliance.
        </li>
        <li>
          <strong>Alliances are rented, not owned.</strong> The first player to 4 Influence takes
          the Alliance token and its VP, but anyone else reaching 4 steals both. Time your climb for
          late rounds, and keep an Influence Intrigue (<em>Favored Subject</em>,
          <em>Guild Authorization</em>, <em>Know Their Ways</em>, <em>Secret of the Sisterhood</em>)
          to steal back.
        </li>
        <li>
          <strong>Alliances unlock cards, not just VP.</strong> <em>Allied Armada</em> needs an Alliance
          to fire in combat, and Rabban's signet recruits 2 troops instead of 1 while allied — value your
          fourth pip accordingly.
        </li>
        <li>
          <strong>Fremen 2 unlocks Sietch Tabr.</strong> One of the best spaces in the game: +1 Water,
          +1 troop, and a combat deploy for free. Prioritize the Fremen track early for access alone.
        </li>
      </ul>
    </section>

    <section id="deck" class="panel guide-card" aria-labelledby="deck-title">
      <p class="section-badge">Chapter 5</p>
      <h2 id="deck-title">Deck-Building &amp; Trashing Discipline</h2>
      <p>
        You open with the same 10 cards every game. The deck totals just 9 Persuasion and 2 Swords,
        so an average 5-card Reveal is worth about 4–5 Persuasion — every trash and every upgrade
        moves that number fast.
      </p>
      <!-- svelte-ignore a11y_no_noninteractive_tabindex -->
      <div class="table-scroll" tabindex="0">
        <table>
          <thead>
            <tr>
              <th scope="col">Card</th>
              <th scope="col">Copies</th>
              <th scope="col">Agent icons</th>
              <th scope="col">Reveal</th>
            </tr>
          </thead>
          <tbody>
            <tr>
              <td><em>Dune, the Desert Planet</em></td>
              <td class="num">2</td>
              <td>Spice Trade</td>
              <td class="num">1 Persuasion</td>
            </tr>
            <tr>
              <td><em>Dagger</em></td>
              <td class="num">2</td>
              <td>Landsraad</td>
              <td class="num">1 Sword</td>
            </tr>
            <tr>
              <td><em>Convincing Argument</em></td>
              <td class="num">2</td>
              <td>None — pure Reveal card</td>
              <td class="num">2 Persuasion</td>
            </tr>
            <tr>
              <td><em>Diplomacy</em></td>
              <td class="num">1</td>
              <td>All 4 factions</td>
              <td class="num">1 Persuasion</td>
            </tr>
            <tr>
              <td><em>Reconnaissance</em></td>
              <td class="num">1</td>
              <td>Cities</td>
              <td class="num">1 Persuasion</td>
            </tr>
            <tr>
              <td><em>Seek Allies</em></td>
              <td class="num">1</td>
              <td>All 4 factions</td>
              <td class="num">—</td>
            </tr>
            <tr>
              <td><em>Signet Ring</em></td>
              <td class="num">1</td>
              <td>Landsraad, Cities, Spice Trade</td>
              <td class="num">1 Persuasion + signet power</td>
            </tr>
          </tbody>
        </table>
      </div>
      <ul class="tips">
        <li>
          <strong>Trash early, trash often.</strong> Selective Breeding (Bene Gesserit icon, pay 2
          Spice) trashes a card from hand and draws 2 — removing a <em>Dagger</em> (0 Persuasion) or
          a <em>Dune, the Desert Planet</em> lifts every future Reveal. Terrible Purpose's first-place
          reward trashes for free alongside its VP.
        </li>
        <li>
          <strong>Keep <em>Convincing Argument</em>.</strong> With no agent icon and 2 Persuasion, it
          is your best early Reveal card — it never costs you an agent turn and always pays.
        </li>
        <li>
          <strong>Don't strand your agents.</strong> Balance Reveal muscle against board access:
          keep faction access (<em>Diplomacy</em>, <em>Seek Allies</em>) and a Landsraad icon (<em>
            Dagger
          </em>, <em>Signet Ring</em>) until row cards replace them, or your shiny new deck will
          watch full hands sit out agent turns.
        </li>
        <li>
          <strong>Buy for the next two rounds, not round 10.</strong> Cheap 1–3 Persuasion cards that
          fix your weakest icon or add draw outscore speculative bombs that arrive too late to cycle.
        </li>
      </ul>
    </section>

    <section id="combat" class="panel guide-card" aria-labelledby="combat-title">
      <p class="section-badge">Chapter 6</p>
      <h2 id="combat-title">Combat Tempo, Ties &amp; Intrigue</h2>
      <p>
        Strength is simple arithmetic — <strong>
          each troop in the conflict is 2, each revealed Sword is 1
        </strong> — but the tactics run deep. When you visit a combat space you may move up to 2 troops
        from your garrison into the fight, plus any troops that space recruits, up to its cap:
      </p>
      <!-- svelte-ignore a11y_no_noninteractive_tabindex -->
      <div class="table-scroll" tabindex="0">
        <table>
          <thead>
            <tr>
              <th scope="col">Combat space</th>
              <th scope="col">Max deploy</th>
              <th scope="col">Notes</th>
            </tr>
          </thead>
          <tbody>
            <tr>
              <td>Heighliner</td>
              <td class="num">5</td>
              <td>Recruits 5 — the full swing fits in one visit.</td>
            </tr>
            <tr>
              <td>Hardy Warriors</td>
              <td class="num">4</td>
              <td>Recruits 2, plus 2 from the garrison. Triggers the Baron's passive solo.</td>
            </tr>
            <tr>
              <td>Arrakeen, Carthag, Sietch Tabr</td>
              <td class="num">3</td>
              <td>Recruit 1, plus 2 from the garrison.</td>
            </tr>
            <tr>
              <td>Hagga Basin, Great Flat, Imperial Basin, Research Station, Stillsuits</td>
              <td class="num">2</td>
              <td>Garrison troops only — harvest and fight in the same turn.</td>
            </tr>
          </tbody>
        </table>
      </div>
      <h3>Pace yourself by tier</h3>
      <!-- svelte-ignore a11y_no_noninteractive_tabindex -->
      <div class="table-scroll" tabindex="0">
        <table>
          <thead>
            <tr>
              <th scope="col">Tier</th>
              <th scope="col">Rounds</th>
              <th scope="col">First place</th>
              <th scope="col">Posture</th>
            </tr>
          </thead>
          <tbody>
            <tr>
              <td><strong>I</strong> — Skirmishes</td>
              <td class="num">1</td>
              <td>1 VP (two cards) or resources + Influence (two cards)</td>
              <td>Contest cheaply; never burn a Heighliner turn for a Skirmish.</td>
            </tr>
            <tr>
              <td><strong>II</strong> — Sieges &amp; Raids</td>
              <td class="num">2–6</td>
              <td>1 VP on five of ten cards</td>
              <td>
                Fight the VP cards, treat the rest as economy. Note Terrible Purpose: VP + free
                trash.
              </td>
            </tr>
            <tr>
              <td><strong>III</strong> — Battles</td>
              <td class="num">7–10</td>
              <td>2 VP on all three Battles; Grand Vision pays Influence instead</td>
              <td>All-in season. Stockpile troops from round 5 so you peak here.</td>
            </tr>
          </tbody>
        </table>
      </div>
      <ul class="tips">
        <li>
          <strong>Ties punish everyone tied.</strong> Tied players each drop to the next lower reward
          — a two-way tie for first pays both players second place. When you commit, commit to win outright,
          or stay out and let rivals split the spoils.
        </li>
        <li>
          <strong>Hide your Combat Intrigue.</strong> <em>Ambush</em>, <em>Private Army</em>, and
          <em>Master Tactician</em> all fire in the combat window before strength is compared. Showing
          them early just lets the table play around them — and remember, only players with troops committed
          score at all.
        </li>
        <li>
          <strong>Mind the finish line.</strong> Endgame plots fire after the final combat:
          <em>Corner the Market</em> mints VP from your Solari stockpile and <em>Tiebreaker</em>
          swings the final tiebreak, so a “lost” last battle can still win the game.
        </li>
      </ul>
    </section>

    <section id="leaders" class="panel guide-card" aria-labelledby="leaders-title">
      <p class="section-badge">Chapter 7</p>
      <h2 id="leaders-title">Leader Guide (All 8 Base Leaders)</h2>
      <p>
        Your leader's passive shapes the whole game; their signet fires whenever you play your
        <em>Signet Ring</em> as an agent. Four of the eight are dealt each game.
      </p>
      <div class="leader-grid">
        {#each LEADERS as leader}
          <article class="leader-card">
            <h3>{leader.name}</h3>
            <p><strong>Passive:</strong> {leader.passive}</p>
            <p><strong>Signet:</strong> {leader.signet}</p>
            <p class="opener"><strong>Opening:</strong> {leader.opener}</p>
          </article>
        {/each}
      </div>
    </section>

    <section id="vs-ai" class="panel guide-card" aria-labelledby="vs-ai-title">
      <p class="section-badge">Chapter 8</p>
      <h2 id="vs-ai-title">Playing Against AI (Ashen Concord PPO &amp; Benchmark Bots)</h2>
      <p>
        The browser build runs a trained PPO policy, and the benchmark pits submitted bots against
        each other over full games. Strong bots share a few habits — exploit the gaps between them:
      </p>
      <ul class="tips">
        <li>
          <strong>Guard your Alliances.</strong> Bots calculate exact Alliance steals and pounce the moment
          a fourth pip is reachable. Hold an Influence Intrigue in hand when you sit at 4, or delay your
          own climb until the steal window is too short to answer.
        </li>
        <li>
          <strong>Match their conversion discipline.</strong> Bots run Sell Melange ratios cleanly and
          rarely waste agents on low-expected-value Tier I brawls. Mirror that: sell in pairs, skip Skirmishes
          that don't pay VP, and save your troops for Tier II VP cards and Tier III Battles.
        </li>
        <li>
          <strong>Punish predictability with hidden information.</strong> Combat Intrigue and
          endgame plots are where humans claw back equity — a held <em>Ambush</em> or a fat
          <em>Corner the Market</em> breaks lines no policy can see coming.
        </li>
        <li>
          <strong>Study with AI Hints.</strong> Toggle <strong>AI Hints</strong> in the in-game Settings
          to compare your plan against the PPO policy move by move — the fastest way to find the leaks
          in your openings and conversions.
        </li>
      </ul>
      <div class="cta-row">
        <a class="button" href="/games/rs_dune_imperium">
          <Shield size={17} />Historical WASM standings
        </a>
        <a class="button" href="/games/rs_dune_native">
          <Shield size={17} />Current Rust standings
        </a>
        <a class="primary button" href="/play/dune"><Play size={17} />Play Dune</a>
      </div>
    </section>
  </div>

  <footer class="guide-foot">
    <a class="crumb back" href="/play/dune"><ArrowLeft size={16} />Play Dune</a>
    <a class="crumb back" href="/play"><ArrowLeft size={16} />All playable games</a>
  </footer>
</div>

<style>
  .topbar {
    flex-wrap: wrap;
    margin-bottom: 18px;
  }
  .crumbs {
    display: flex;
    flex-wrap: wrap;
    gap: 4px 20px;
  }
  .back {
    margin-bottom: 0;
  }
  .hero {
    padding: clamp(22px, 3vw, 36px);
    background:
      radial-gradient(light-dark(#96690c29, #d6a74824) 1px, transparent 1px) center/16px 16px,
      linear-gradient(160deg, var(--gold-top), var(--gold-end));
    border-color: var(--gold-edge);
  }
  .hero-top {
    gap: 14px;
    align-items: center;
  }
  .kicker {
    font-size: 13px;
    font-weight: 650;
    letter-spacing: 0.04em;
    text-transform: uppercase;
    color: var(--gold-ink);
  }
  .hero h1 {
    font-size: clamp(26px, 3.4vw, 40px);
    margin-top: 4px;
  }
  .lede {
    margin-top: 12px;
    max-width: 72ch;
    font-size: 16px;
  }
  .cta-row {
    display: flex;
    flex-wrap: wrap;
    gap: 10px;
    margin-top: 18px;
  }
  .quick-stats {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(min(100%, 130px), 1fr));
    gap: 10px;
    margin: 20px 0 0;
  }
  .quick-stats div {
    border: 1px solid var(--gold-edge);
    border-radius: 10px;
    background: light-dark(#fffdf5cc, #2c271dcc);
    padding: 10px 14px;
    min-width: 0;
  }
  .quick-stats dt {
    font-size: 12px;
    font-weight: 600;
    color: var(--subtle);
    text-transform: uppercase;
    letter-spacing: 0.05em;
  }
  .quick-stats dd {
    margin: 2px 0 0;
    font-size: 22px;
    font-weight: 750;
    letter-spacing: -0.02em;
    color: var(--ink);
    font-variant-numeric: tabular-nums;
  }
  .translate {
    margin-top: 14px;
    max-width: 90ch;
  }
  .toc {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
    margin: 20px 0 4px;
  }
  .toc a {
    display: inline-flex;
    align-items: center;
    gap: 7px;
    font-size: 13.5px;
    font-weight: 600;
    color: var(--text);
    border: 1px solid var(--line);
    background: var(--surface);
    border-radius: 999px;
    padding: 7px 13px;
    box-shadow: var(--shadow);
    white-space: nowrap;
  }
  .toc a:hover {
    color: var(--accent);
    border-color: var(--accent-edge);
  }
  .guide {
    display: grid;
    gap: 20px;
    margin-top: 20px;
  }
  .guide-card {
    padding: clamp(20px, 2.8vw, 34px);
    scroll-margin-top: 20px;
  }
  .guide-card > h2 {
    margin-bottom: 10px;
  }
  .guide-card > h3 {
    margin: 22px 0 8px;
    font-size: 17px;
    display: flex;
    align-items: center;
    gap: 8px;
  }
  .guide-card p {
    max-width: 78ch;
  }
  .guide-card p + p {
    margin-top: 10px;
  }
  .section-badge {
    display: inline-block;
    font-size: 12px;
    font-weight: 700;
    letter-spacing: 0.06em;
    text-transform: uppercase;
    color: var(--gold-ink);
    background: light-dark(#f6ecd2, #342b18);
    border: 1px solid var(--gold-edge);
    border-radius: 6px;
    padding: 3px 9px;
    margin-bottom: 10px;
  }
  .phases {
    margin: 10px 0 0;
    padding-left: 22px;
    display: grid;
    gap: 8px;
    color: var(--text);
    line-height: 1.6;
    max-width: 78ch;
  }
  .tips {
    margin: 10px 0 0;
    padding-left: 20px;
    display: grid;
    gap: 8px;
    color: var(--text);
    line-height: 1.6;
    max-width: 78ch;
  }
  .tips li::marker {
    color: var(--gold);
  }
  .table-scroll {
    margin-top: 12px;
    border: 1px solid var(--line);
    border-radius: var(--radius);
  }
  .takeaway {
    margin-top: 16px;
    border-left: 3px solid var(--gold);
    background: light-dark(#faf4e2, #28231a);
    border-radius: 0 10px 10px 0;
    padding: 12px 16px;
  }
  .split-panels {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(min(100%, 260px), 1fr));
    gap: 14px;
    margin-top: 12px;
  }
  .split-panels > div {
    border: 1px solid var(--line);
    border-radius: var(--radius);
    background: var(--light);
    padding: 16px 18px;
    min-width: 0;
  }
  .split-panels h3 {
    font-size: 15px;
    display: flex;
    align-items: center;
    gap: 8px;
    margin-bottom: 6px;
  }
  .split-panels .tips {
    padding-left: 18px;
    font-size: 14px;
  }
  .leader-grid {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(min(100%, 255px), 1fr));
    gap: 14px;
    margin-top: 16px;
  }
  .leader-card {
    border: 1px solid var(--gold-edge);
    border-radius: var(--radius);
    background: linear-gradient(170deg, var(--gold-top), var(--gold-end));
    box-shadow: var(--shadow);
    padding: 16px 18px;
    min-width: 0;
  }
  .leader-card h3 {
    font-size: 16px;
    margin-bottom: 8px;
    color: light-dark(#6b4d0b, #e8c67c);
  }
  .leader-card p {
    font-size: 13.5px;
    margin-top: 6px;
  }
  .leader-card .opener {
    border-top: 1px dashed light-dark(#e2d3a8, #50432a);
    padding-top: 8px;
  }
  .guide-foot {
    display: flex;
    flex-wrap: wrap;
    gap: 4px 24px;
    margin-top: 28px;
  }
  @media (max-width: 760px) {
    .lede {
      font-size: 15px;
    }
    .toc a {
      font-size: 13px;
      padding: 6px 11px;
    }
  }
</style>
