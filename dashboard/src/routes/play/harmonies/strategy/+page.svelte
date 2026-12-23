<script lang="ts">
  import TokenChip from '#lib/games/harmonies/components/TokenChip.svelte';
  import { GAME } from '#lib/games/harmonies/game/theme.js';

  interface AnimalTierCard {
    name: string;
    emoji: string;
    cubes: number;
    pts: number;
    habitat: string;
    notes: string;
  }

  interface TierGroup {
    tier: 'S' | 'A' | 'B' | 'C';
    title: string;
    description: string;
    cards: AnimalTierCard[];
  }

  const TIERS: TierGroup[] = [
    {
      tier: 'S',
      title: 'Fast Sprinters & Top Synergy',
      description:
        'Rapid turnarounds (2 cubes) or premier anchors with huge point payouts (up to 18 pts) that fit naturally into core scoring layouts without clogging hand slots.',
      cards: [
        {
          name: 'Raccoon',
          emoji: '🦝',
          cubes: 2,
          pts: 12,
          habitat: 'Yellow h1 [cube] + 3 Blue h1 (arc)',
          notes:
            'Blazing 6 pts/cube cycle; effortlessly snaps onto river loops without tying down your hand.'
        },
        {
          name: 'Llama',
          emoji: '🦙',
          cubes: 2,
          pts: 12,
          habitat: 'Yellow h1 [cube] + Yellow h1 + Grey h2 (line)',
          notes:
            'Rapid 2-cube turnaround; sits naturally where open pastures meet expanding mountain ridges.'
        },
        {
          name: 'Macaque',
          emoji: '🐒',
          cubes: 2,
          pts: 11,
          habitat: 'Grey h2 [cube] + 2 Blue h1 (triangle)',
          notes:
            'Quick 11 pts placed directly on high-value 2-high mountains bordering river waterways.'
        },
        {
          name: 'Vulture (Bateleur)',
          emoji: '🦅',
          cubes: 2,
          pts: 11,
          habitat: 'Grey h3 [cube] + Yellow h1',
          notes:
            'Drops directly onto 3-high mountain peaks (worth 7 landscape pts); 2 cubes cycle out immediately.'
        },
        {
          name: 'Otter',
          emoji: '🦦',
          cubes: 3,
          pts: 16,
          habitat: 'Blue h1 [cube] + 2 Green h1',
          notes:
            'Premier river card. High 16-pt ceiling with zero conflict against long river development.'
        },
        {
          name: 'Rabbit',
          emoji: '🐇',
          cubes: 3,
          pts: 17,
          habitat: 'Green h1 [cube] + Green h1 + Red h2',
          notes:
            'Huge 17-pt payout; harmonizes perfectly with low greenery framing your central building cluster.'
        },
        {
          name: 'Kookaburra',
          emoji: '🐦',
          cubes: 3,
          pts: 18,
          habitat: 'Green h3 [cube] + 2 Blue h1 (wide angle)',
          notes:
            'Highest scoring card in the game (18 pts). The cube sits on a 3-high tree (7 pts) along water.'
        },
        {
          name: 'Wolf',
          emoji: '🐺',
          cubes: 3,
          pts: 16,
          habitat: 'Green h3 [cube] + 2 Yellow h1 (triangle)',
          notes:
            '16 pts. Sits on a 3-high tree flanked by yellow fields; zero lockout penalty on your tree score.'
        }
      ]
    },
    {
      tier: 'A',
      title: 'Core Engine Anchors',
      description:
        'Consistent high scorers (9–17 pts) that harmonize naturally with standard core layouts (2-high tree clusters, mountain chains, or town centers) with manageable 2–3 cube requirements.',
      cards: [
        {
          name: 'Crow',
          emoji: '🐦',
          cubes: 2,
          pts: 9,
          habitat: 'Yellow h1 [cube] + 2 Red h2 (wide angle)',
          notes:
            'Fast 2-cube cycle; easily fulfilled whenever two 2-high buildings border an open field.'
        },
        {
          name: 'Panther',
          emoji: '🐆',
          cubes: 2,
          pts: 11,
          habitat: 'Yellow h1 [cube] + 2 Green h2 (line)',
          notes:
            'Clean 2-cube cycle; pairs seamlessly with twin 2-high trees in standard grove layouts.'
        },
        {
          name: 'Hedgehog',
          emoji: '🦔',
          cubes: 2,
          pts: 12,
          habitat: 'Red h2 [cube] + 2 Green h2',
          notes:
            '6 pts/cube; perfect companion when placing 2-high buildings next to established tree groves.'
        },
        {
          name: 'Squirrel',
          emoji: '🐿️',
          cubes: 3,
          pts: 15,
          habitat: 'Red h2 [cube] + Green h3',
          notes:
            'Classic town-and-canopy combo; drops cleanly into building slots adjacent to 3-high trees.'
        },
        {
          name: 'Arctic Fox',
          emoji: '🦊',
          cubes: 3,
          pts: 17,
          habitat: 'Yellow h1 [cube] + 2 Green h2 (wide angle)',
          notes:
            '17 pts; clean angular fit around double 2-high trees without disturbing river or mountain lanes.'
        },
        {
          name: 'Peacock',
          emoji: '🦚',
          cubes: 3,
          pts: 17,
          habitat: 'Red h2 [cube] + 2 Blue h1',
          notes:
            '17 pts; ideal when expanding waterfront settlements where buildings touch river bends.'
        },
        {
          name: 'Mouse (Shrew)',
          emoji: '🐭',
          cubes: 3,
          pts: 17,
          habitat: 'Red h2 [cube] + 2 Yellow h1',
          notes:
            '17 pts; excels when placing 2-high buildings on the borders of your primary agricultural fields.'
        },
        {
          name: 'Gecko',
          emoji: '🦎',
          cubes: 3,
          pts: 16,
          habitat: 'Red h2 [cube] + 2 Yellow h1 (triangle)',
          notes:
            '16 pts; tight cluster variant of the field-building engine with consistent mid-game placement.'
        },
        {
          name: 'Fennec Fox',
          emoji: '🦊',
          cubes: 3,
          pts: 16,
          habitat: 'Grey h1 [cube] + Grey h1 + Yellow h1 (line)',
          notes:
            '16 pts; naturally traces along the outer base of your mountain chain where stone meets fields.'
        },
        {
          name: 'Penguin',
          emoji: '🐧',
          cubes: 3,
          pts: 16,
          habitat: 'Grey h1 [cube] + 2 Blue h1 (wide angle)',
          notes:
            '16 pts; bridges rivers and coastal rock chains cleanly with three manageable cube placements.'
        }
      ]
    },
    {
      tier: 'B',
      title: 'Situational & Heavy Finishers',
      description:
        'High reward or specific terrain requirements (red buildings, 3-high mountains, or 3 fields), plus 4-cube cards that demand open hand slots. Best drafted mid-to-late game when your board is prepared.',
      cards: [
        {
          name: 'Bee',
          emoji: '🐝',
          cubes: 2,
          pts: 18,
          habitat: 'Green h2 [cube] + 3 Yellow h1',
          notes:
            'Astronomical 9 pts/cube payoff (18 pts total), but demanding: requires a tree surrounded by 3 fields.'
        },
        {
          name: 'Bear',
          emoji: '🐻',
          cubes: 2,
          pts: 11,
          habitat: 'Green h1 [cube] + 2 Grey h2',
          notes:
            '2 cubes, but strictly requires twin 2-high mountains flanking a low tree. Great if topology matches.'
        },
        {
          name: 'Macaw',
          emoji: '🦜',
          cubes: 3,
          pts: 14,
          habitat: 'Green h2 [cube] + 2 Blue h1',
          notes:
            'Reliable river-tree overlap, though slightly lower points ceiling (14 pts) than Otter or Kookaburra.'
        },
        {
          name: 'Warthog',
          emoji: '🐗',
          cubes: 3,
          pts: 13,
          habitat: 'Green h2 [cube] + Red h2',
          notes:
            'Modest 13-pt ceiling for requiring both 2-high trees and 2-high buildings in adjacent hexes.'
        },
        {
          name: 'Stingray',
          emoji: '🐠',
          cubes: 3,
          pts: 16,
          habitat: 'Blue h1 [cube] + 2 Grey h1',
          notes:
            '16 pts, but requires water flanked by two low mountains. Strong if building a mountain-lake border.'
        },
        {
          name: 'Fish',
          emoji: '🐟',
          cubes: 4,
          pts: 16,
          habitat: 'Blue h1 [cube] + Grey h3',
          notes:
            'High 16-pt ceiling along tall mountains, but 4 cubes slow hand cycling. Better drafted mid-game.'
        },
        {
          name: 'Duck',
          emoji: '🦆',
          cubes: 4,
          pts: 13,
          habitat: 'Blue h1 [cube] + Red h2',
          notes:
            '4 cubes with only 13 max pts; ties up a hand slot for too long unless town-water edges already exist.'
        },
        {
          name: 'Koala',
          emoji: '🐨',
          cubes: 4,
          pts: 15,
          habitat: 'Green h2 [cube] + Green h1',
          notes:
            'Straightforward tree grove synergy, but requires 4 cubes to clear your hand; draft with an open hand.'
        },
        {
          name: 'Bat',
          emoji: '🦇',
          cubes: 4,
          pts: 15,
          habitat: 'Grey h1 [cube] + Green h3',
          notes:
            '4 cubes placed on height-1 mountains permanently locks them at 1 pt. Draft late when 3-high trees exist.'
        }
      ]
    },
    {
      tier: 'C',
      title: 'Hand-Lock & Board-Lock Traps',
      description:
        'High risk of hand paralysis or board constraints. Cards with 5 cubes take too many rounds to finish, while rigid multi-hex patterns lock key spaces before their terrain potential is realized.',
      cards: [
        {
          name: 'Frog',
          emoji: '🐸',
          cubes: 5,
          pts: 15,
          habitat: 'Blue h1 [cube] + Green h1',
          notes:
            '5 cubes is the heaviest in the game! Low 3 pts/cube efficiency clogs a hand slot for 5+ rounds.'
        },
        {
          name: 'Ladybug',
          emoji: '🐞',
          cubes: 5,
          pts: 17,
          habitat: 'Yellow h1 [cube] + Green h1',
          notes:
            '5 cubes severely chokes hand flexibility. Viable only as a round-1 opening anchor with full dedication.'
        },
        {
          name: 'Meerkat',
          emoji: '🦡',
          cubes: 4,
          pts: 14,
          habitat: 'Grey h1 [cube] + Yellow h1',
          notes:
            '4 cubes on height-1 mountains caps up to 4 mountain hexes at only 1 pt each, destroying landscape value.'
        },
        {
          name: 'Alligator',
          emoji: '🐊',
          cubes: 3,
          pts: 15,
          habitat: 'Blue h1 [cube] + Blue h1 + Green h3',
          notes:
            'Rigid river-and-tall-tree configuration; risks freezing key river hexes before branches are fully planned.'
        },
        {
          name: 'Flamingo',
          emoji: '🦩',
          cubes: 3,
          pts: 16,
          habitat: 'Blue h1 [cube] + 2 Yellow h1',
          notes:
            'Placing cubes on water hexes flanked by twin fields often limits river snake routing flexibility.'
        }
      ]
    }
  ];
</script>

<div class="strategy-page">
  <header class="top-nav">
    <div class="nav-content">
      <a href="/play/harmonies" class="back-link">
        <span class="arrow">←</span>
        <span>Back to Game</span>
      </a>
      <div class="brand">
        <span class="title">{GAME.title}</span>
        <span class="subtitle">Strategy & Winning Guide</span>
      </div>
      <a href="/play/harmonies" class="play-btn btn small">Play Now</a>
    </div>
  </header>

  <main class="content">
    <!-- Hero Banner -->
    <header class="hero">
      <div class="hero-chips" aria-hidden="true">
        <TokenChip layers={['Brown', 'Brown', 'Green']} size={38} />
        <TokenChip layers={['Grey', 'Grey', 'Grey']} cube size={38} />
        <TokenChip layers={['Grey', 'Red']} size={38} />
        <TokenChip layers={['Blue']} size={38} />
        <TokenChip layers={['Yellow']} cube size={38} />
      </div>
      <h1 class="hero-title">How to Win at Harmonies</h1>
      <p class="hero-sub">
        The definitive guide to scoring 80–95+ points: token drafting meta, spatial double-dipping,
        animal card tiering, and lessons from the heuristic Planner AI.
      </p>
      <div class="quick-stats">
        <div class="stat-pill">
          <span class="stat-num">85–95</span>
          <span class="stat-label">Target Winning Score</span>
        </div>
        <div class="stat-pill">
          <span class="stat-num">50 / 50</span>
          <span class="stat-label">Landscape vs Animal Split</span>
        </div>
        <div class="stat-pill">
          <span class="stat-num">2.33</span>
          <span class="stat-label">Pts/Token for 3-High Trees</span>
        </div>
        <div class="stat-pill">
          <span class="stat-num">4 Cards</span>
          <span class="stat-label">Max Hand Capacity</span>
        </div>
      </div>
    </header>

    <!-- Table of Contents / Quick Jump -->
    <nav class="toc" aria-label="Table of Contents">
      <span class="toc-title brush">Strategy Index</span>
      <div class="toc-links">
        <a href="#core-equation">1. The 50/50 Points Equation</a>
        <a href="#drafting-rule">2. The Golden Drafting Rule</a>
        <a href="#terrain-math">3. Terrain Math & Stacking Efficiency</a>
        <a href="#double-dipping">4. The Master Skill: Double-Dipping</a>
        <a href="#animal-meta">5. Animal Card Tiers & Hand Tempo</a>
        <a href="#fatal-traps">6. Five Fatal Traps to Avoid</a>
        <a href="#ai-secrets">7. Secrets of the 90+ Pt Planner AI</a>
        <a href="#endgame-mastery">8. Endgame Pacing & Tiebreakers</a>
      </div>
    </nav>

    <!-- Section 1: The 50/50 Points Equation -->
    <section id="core-equation" class="guide-card">
      <div class="section-badge brush">Principle 1</div>
      <h2>The Core Equation: The 50/50 Rule</h2>
      <p>
        In casual games, players often score between 45 and 65 points by focusing either on making
        nice-looking landscapes or chasing animal cards one by one. In competitive play (and against
        our <strong>Planner Bot</strong>), the winning threshold consistently lands between
        <strong>80 and 95 points</strong>.
      </p>
      <div class="split-comparison">
        <div class="split-col landscape">
          <h3>Landscape Board (~40–48 pts)</h3>
          <ul>
            <li>
              <strong>Trees:</strong> 10–14 pts (aim for multiple 3-high trees)
            </li>
            <li>
              <strong>Buildings:</strong> 10–15 pts (2–3 well-placed houses)
            </li>
            <li>
              <strong>Rivers/Islands:</strong> 11–15 pts (unbroken 5–6 step stream)
            </li>
            <li>
              <strong>Mountains:</strong> 6–10 pts (connected high peaks)
            </li>
            <li>
              <strong>Fields:</strong> 5–10 pts (1–2 clean pairs of yellow)
            </li>
          </ul>
        </div>
        <div class="split-col animals">
          <h3>Animal Cards (~42–50 pts)</h3>
          <ul>
            <li><strong>Completed Cards:</strong> 4 to 6 animal cards</li>
            <li>
              <strong>Cube Density:</strong> 8 to 12 total animal cubes placed
            </li>
            <li>
              <strong>Synergy Factor:</strong> Animals placed on terrain you already built for landscape
              points
            </li>
            <li>
              <strong>Endgame Value:</strong> Animals typically represent
              <strong>over 50%</strong> of the final score
            </li>
          </ul>
        </div>
      </div>
      <div class="callout tip">
        <strong>The Golden Takeaway:</strong> You cannot win on landscape alone (the physical board caps
        out around 50 points), nor can you win on animal cards if you neglect terrain scoring. Every turn
        must contribute simultaneously to both halves of your scoresheet.
      </div>
    </section>

    <!-- Section 2: The Golden Drafting Rule -->
    <section id="drafting-rule" class="guide-card">
      <div class="section-badge brush">Principle 2</div>
      <h2>The Golden Drafting Rule: Value the Trio, Not the Solo</h2>
      <p>
        On your turn, you must draft all 3 tokens from one central depot space. The single most
        common losing habit is drafting a depot because you urgently want <em>one</em> specific token
        (like a blue water tile), while having no productive plan for the other two.
      </p>
      <div class="rules-grid">
        <div class="rule-box bad">
          <span class="icon">✕</span>
          <h4>The "Solo Pick" Mistake</h4>
          <p>
            You need 1 blue tile. You take a depot containing <code>[Blue, Yellow, Grey]</code>. You
            place the blue tile in your river, then haphazardly dump the yellow and grey tokens onto
            empty spaces. They sit isolated for the rest of the game, scoring 0 points and blocking
            2 valuable board hexes.
          </p>
        </div>
        <div class="rule-box good">
          <span class="icon">✓</span>
          <h4>The "Trio Evaluation" Method</h4>
          <p>
            Before touching a central space, mentally place all 3 tokens. Each token must either:
          </p>
          <ol>
            <li>Complete an existing scoring structure (e.g. cap a tree top).</li>
            <li>Advance an active animal card in your hand.</li>
            <li>
              Serve as a foundation for a card currently visible in the market that you can draft
              next.
            </li>
          </ol>
        </div>
      </div>
      <p class="subtext">
        If a depot leaves you with a "dead" token that cannot score or assist an animal, look for
        another depot that advances multiple structures even if it is not your first choice. Real
        estate on your 23-hex board is far too scarce to waste on filler.
      </p>
    </section>

    <!-- Section 3: Terrain Math & Stacking Efficiency -->
    <section id="terrain-math" class="guide-card">
      <div class="section-badge brush">Principle 3</div>
      <h2>Terrain Math & Stacking Efficiency</h2>
      <p>
        Not all terrain tokens yield points equally. Understanding points-per-token density is the
        secret to building high-scoring boards:
      </p>

      <div class="table-wrap">
        <table class="strategy-table">
          <thead>
            <tr>
              <th>Terrain Type</th>
              <th>Tokens Used</th>
              <th>Points Yielded</th>
              <th>Points / Token</th>
              <th>Strategic Verdict</th>
            </tr>
          </thead>
          <tbody>
            <tr>
              <td>
                <div class="cell-stack">
                  <TokenChip layers={['Green']} size={20} />
                  <span>Tree (Height 1)</span>
                </div>
              </td>
              <td>1 token</td>
              <td><strong>1 pt</strong></td>
              <td>1.00</td>
              <td>
                <span class="tag low">Low efficiency</span> — only use for animal requirements
              </td>
            </tr>
            <tr>
              <td>
                <div class="cell-stack">
                  <TokenChip layers={['Brown', 'Green']} size={20} />
                  <span>Tree (Height 2)</span>
                </div>
              </td>
              <td>2 tokens</td>
              <td><strong>3 pts</strong></td>
              <td>1.50</td>
              <td><span class="tag mid">Decent</span> — easy to complete</td>
            </tr>
            <tr>
              <td>
                <div class="cell-stack">
                  <TokenChip layers={['Brown', 'Brown', 'Green']} size={20} />
                  <span>Tree (Height 3)</span>
                </div>
              </td>
              <td>3 tokens</td>
              <td><strong>7 pts</strong></td>
              <td><strong>2.33</strong></td>
              <td>
                <span class="tag top">Gold standard!</span> Highest point density on the board
              </td>
            </tr>
            <tr>
              <td>
                <div class="cell-stack">
                  <TokenChip layers={['Grey', 'Grey', 'Grey']} size={20} />
                  <span>Mountain (Height 3)</span>
                </div>
              </td>
              <td>3 tokens</td>
              <td><strong>7 pts</strong></td>
              <td>2.33*</td>
              <td>
                <span class="tag high">High yield</span> (*must touch another mountain, else 0 pts)
              </td>
            </tr>
            <tr>
              <td>
                <div class="cell-stack">
                  <TokenChip layers={['Grey', 'Red']} size={20} />
                  <span>Building (House)</span>
                </div>
              </td>
              <td>2 tokens (base + red)</td>
              <td><strong>5 pts</strong></td>
              <td><strong>2.50</strong></td>
              <td>
                <span class="tag top">Huge value</span> — requires 3 distinct surrounding colors
              </td>
            </tr>
            <tr>
              <td>
                <div class="cell-stack">
                  <TokenChip layers={['Yellow', 'Yellow']} size={20} />
                  <span>Field Pair (2 tokens)</span>
                </div>
              </td>
              <td>2 tokens</td>
              <td><strong>5 pts</strong></td>
              <td><strong>2.50</strong></td>
              <td><span class="tag top">Maximum field value</span> — clean 2-hex group</td>
            </tr>
            <tr>
              <td>
                <div class="cell-stack">
                  <TokenChip layers={['Yellow', 'Yellow', 'Yellow', 'Yellow']} size={20} />
                  <span>Field Bloat (4+ tokens)</span>
                </div>
              </td>
              <td>4 tokens</td>
              <td><strong>5 pts</strong></td>
              <td>1.25</td>
              <td>
                <span class="tag warn">Inefficient trap</span> — extra yellow tokens give 0 pts!
              </td>
            </tr>
            <tr>
              <td>
                <div class="cell-stack">
                  <TokenChip layers={['Blue']} size={20} />
                  <span>River (Length 5–6)</span>
                </div>
              </td>
              <td>5–6 tokens</td>
              <td><strong>11–15 pts</strong></td>
              <td>2.20–2.50</td>
              <td>
                <span class="tag top">Unbroken ribbon</span> — scales up to +4 pts for each extra step
              </td>
            </tr>
          </tbody>
        </table>
      </div>

      <div class="terrain-cards-grid">
        <div class="terrain-card">
          <h4>🌲 Trees: The 3-High Priority</h4>
          <p>
            A 3-high tree yields <strong>7 points for 3 tokens</strong>. Never leave bare brown
            trunks at game end: unfinished trunks score
            <strong>0 points</strong>. If you are 2 turns from the end and cannot top a brown trunk
            with green, do not place the trunk!
          </p>
        </div>
        <div class="terrain-card">
          <h4>⛰️ Mountains: The Touch Rule</h4>
          <p>
            An isolated mountain stack scores <strong>0 points</strong>, regardless of height.
            Always build mountains in pairs or triplets. A height-3 mountain touching a height-2
            mountain yields
            <strong>10 points</strong> for 5 tokens.
          </p>
        </div>
        <div class="terrain-card">
          <h4>🌾 Fields: Never Bloat Yellow!</h4>
          <p>
            A pair of 2 yellow tokens scores 5 points. A giant cluster of 8 yellow tokens <em>
              also
            </em>
            scores 5 points! Divide your yellow tokens into two separate disconnected pairs (using rivers
            or trees as walls) to score <strong>10 points</strong> instead of 5.
          </p>
        </div>
        <div class="terrain-card">
          <h4>🏠 Buildings: Build at Crossroads</h4>
          <p>
            A building gives 5 points if its neighbors include at least <strong>
              3 different colors
            </strong>. Place houses at natural intersections where a mountain, river, and tree meet.
          </p>
        </div>
        <div class="terrain-card">
          <h4>🌊 River (Side A): Zero Branches</h4>
          <p>
            Only your <strong>single longest river</strong> scores. Any side branch or fork counts as
            0 points. Build one continuous, winding snake across your board.
          </p>
        </div>
        <div class="terrain-card">
          <h4>🏝️ Islands (Side B): Carve the Land</h4>
          <p>
            On Side B, water scores 5 points per island. Run water lines from the board edges toward
            the center to divide land into 3 or 4 distinct disconnected landmasses for 15–20 points.
          </p>
        </div>
      </div>
    </section>

    <!-- Section 4: The Art of the "Double-Dip" -->
    <section id="double-dipping" class="guide-card">
      <div class="section-badge brush">Principle 4</div>
      <h2>The Master Skill: Double-Dipping</h2>
      <p>
        "Double-dipping" means placing tokens so that a single physical structure fulfills <strong>
          both
        </strong> board scoring and animal card requirements simultaneously.
      </p>

      <div class="scenario-box">
        <div class="scenario-header">
          <span class="brush bark">Example: The 32-Point Hub</span>
        </div>
        <p>
          Consider a 3-high tree <code>[Brown, Brown, Green]</code> placed in a central hex:
        </p>
        <div class="combo-steps">
          <div class="combo-step">
            <span class="step-badge">1</span>
            <div>
              <strong>7 pts</strong> from the 3-high tree itself.
            </div>
          </div>
          <div class="combo-step">
            <span class="step-badge">2</span>
            <div>
              <strong>+5 pts</strong> by serving as the green color requirement for a neighboring red
              building.
            </div>
          </div>
          <div class="combo-step">
            <span class="step-badge">3</span>
            <div>
              <strong>+10 pts</strong> by satisfying an Owl or Falcon card requiring a 3-high canopy cube.
            </div>
          </div>
          <div class="combo-step">
            <span class="step-badge">4</span>
            <div>
              <strong>+10 pts</strong> acting as a natural barrier dividing two yellow fields (5 pts each
              = 10 pts).
            </div>
          </div>
        </div>
        <div class="combo-total">
          Total yield from that tree cluster: <strong>32 points</strong> using just a handful of shared
          tokens!
        </div>
      </div>
    </section>

    <!-- Section 5: Animal Card Tiers & Hand Tempo -->
    <section id="animal-meta" class="guide-card">
      <div class="section-badge brush">Principle 5</div>
      <h2>Animal Card Tiers & Hand Tempo (All 32 Cards)</h2>
      <p>
        In Harmonies, you can hold at most <strong>4 unfinished animal cards</strong> in your hand at
        any time. Because turns are strictly limited (typically 6–8 rounds, or 18–24 tokens), managing
        hand tempo is the dividing line between average play and 90+ point scores:
      </p>

      <div class="tempo-principles">
        <div class="tempo-item">
          <span class="tempo-bullet">⚡</span>
          <div>
            <strong>Hand Slot Velocity:</strong> 2-cube cards (e.g. Raccoon, Llama, Vulture) cycle out
            in 1–2 turns, liberating hand slots so you can draft opportunistically as new high-synergy
            market cards appear.
          </div>
        </div>
        <div class="tempo-item">
          <span class="tempo-bullet">⏳</span>
          <div>
            <strong>The Cube-Count Drag:</strong> Cards requiring 4 or 5 cubes (e.g. Fish, Bat,
            Koala, Frog, Ladybug) occupy 25% of your hand capacity for many rounds. Holding two or
            more heavy cards early triggers <em>Hand Paralysis</em>.
          </div>
        </div>
        <div class="tempo-item">
          <span class="tempo-bullet">🔒</span>
          <div>
            <strong>The Premature Lockout Penalty:</strong> Dropping a cube onto a hex permanently caps
            its token stack. Cards placing cubes on height-1 mountains (Bat, Meerkat) freeze potential
            7-pt peaks at only 1 pt unless placed on peripheral filler spaces.
          </div>
        </div>
      </div>

      <div class="tier-list">
        {#each TIERS as group (group.tier)}
          <div class="tier-row {group.tier.toLowerCase()}-tier">
            <div class="tier-label">{group.tier}-Tier</div>
            <div class="tier-content">
              <div class="tier-header-info">
                <h4>
                  {group.title}
                  <span class="card-count">{group.cards.length} cards</span>
                </h4>
                <p class="tier-desc">{group.description}</p>
              </div>

              <div class="tier-cards-grid">
                {#each group.cards as card (card.name)}
                  <div class="animal-mini-card">
                    <div class="card-top">
                      <span class="card-emoji" aria-hidden="true">{card.emoji}</span>
                      <strong class="card-title">{card.name}</strong>
                      <span class="pill-cubes">
                        {card.cubes}
                        {card.cubes === 1 ? 'cube' : 'cubes'}
                      </span>
                      <span class="pill-pts">{card.pts} pts</span>
                    </div>
                    <div class="card-habitat">
                      <span class="habitat-label">Req:</span>
                      {card.habitat}
                    </div>
                    <p class="card-verdict">{card.notes}</p>
                  </div>
                {/each}
              </div>
            </div>
          </div>
        {/each}
      </div>

      <div class="callout note">
        <strong>The Free-Order Drafting Trick:</strong> Remember that turns in Harmonies are
        free-order! You do not have to draft a card first. You can place your 3 depot tokens, see
        that you just completed a habitat pattern matching a market card,
        <strong>draft that card afterward</strong>, and drop an animal cube on it in the exact same
        turn!
      </div>
    </section>

    <!-- Section 6: Five Fatal Traps to Avoid -->
    <section id="fatal-traps" class="guide-card">
      <div class="section-badge brush">Principle 6</div>
      <h2>Five Fatal Traps to Avoid</h2>
      <div class="traps-list">
        <div class="trap-item">
          <div class="trap-num">1</div>
          <div class="trap-body">
            <h4>The Premature Cube Lockout</h4>
            <p>
              Once an animal cube is placed on a hex, <strong>
                no more tokens can ever be stacked on that space
              </strong>. If you place a cube on a height-1 tree trunk, it is permanently locked at
              height 1 (worth 1 point instead of 7). Always build a structure to its final intended
              height before dropping a cube on it.
            </p>
          </div>
        </div>

        <div class="trap-item">
          <div class="trap-num">2</div>
          <div class="trap-body">
            <h4>Destination Hex Collision</h4>
            <p>
              Multiple animal cards can share neighboring background tokens, but <strong>
                only one animal cube can ever sit on a given hex
              </strong>. Never draft two animal cards whose patterns require placing cubes onto the
              exact same space.
            </p>
          </div>
        </div>

        <div class="trap-item">
          <div class="trap-num">3</div>
          <div class="trap-body">
            <h4>Hand Paralysis (Holding 4 Heavy Cards)</h4>
            <p>
              Drafting four 3-cube cards early fills your hand to capacity. When a high-synergy card
              appears in the market, you cannot take it. Keep at least 1–2 hand slots open or filled
              with easily completed animals.
            </p>
          </div>
        </div>

        <div class="trap-item">
          <div class="trap-num">4</div>
          <div class="trap-body">
            <h4>River Forking (Side A)</h4>
            <p>
              Creating a "Y" fork in your river adds tokens that score 0 points, because only the
              single longest shortest path is counted. Keep your river as an unbranched snake.
            </p>
          </div>
        </div>

        <div class="trap-item">
          <div class="trap-num">5</div>
          <div class="trap-body">
            <h4>Endgame Blindness</h4>
            <p>
              The game ends after the round where any player has <strong>
                2 or fewer empty spaces
              </strong> or the token pouch runs out. If your rival is filling their board rapidly, pivot
              immediately: abandon unfinished long-term projects and place every animal cube you can before
              the game closes.
            </p>
          </div>
        </div>
      </div>
    </section>

    <!-- Section 7: Secrets of the 90+ Pt Planner AI -->
    <section id="ai-secrets" class="guide-card">
      <div class="section-badge brush">Principle 7</div>
      <h2>Secrets of the 90+ Pt Planner AI</h2>
      <p>
        The game's built-in <strong>Planner Bot</strong> averages ~90.4 points per game with a 99.5% win
        rate over the Greedy bot. Here is what the engine's search algorithm does differently:
      </p>

      <div class="ai-features">
        <div class="ai-box">
          <h4>1. Depth-3 Search with Stacking Priorities</h4>
          <p>
            Instead of evaluating tokens individually, the Planner simulates placing all 3 depot
            tokens in optimal permutations, testing stacking priorities (<code>
              Brown ≤ Grey ≤ Red ≤ Green ≤ Blue ≤ Yellow
            </code>) to find the globally highest-scoring board state.
          </p>
        </div>
        <div class="ai-box">
          <h4>2. Strict 6-Orientation Habitat Math</h4>
          <p>
            The planner checks all 6 hexagonal rotations (0°, 60°, 120°, 180°, 240°, 300°) without
            illegal mirroring. It pre-filters hexes by destination height and color, pruning 85% of
            dead checks and locking in habitats fast.
          </p>
        </div>
        <div class="ai-box">
          <h4>3. Endgame Urgency Decay</h4>
          <p>
            When fewer than 4 turns remain, the AI scales down landscape foundation bonuses. It
            stops placing bare trunks or starting new rivers, shifting 100% of its resources into
            scoring cubes and capping existing stacks.
          </p>
        </div>
        <div class="ai-box">
          <h4>4. Field Size Penalty</h4>
          <p>
            The AI penalizes adding yellow tokens to any field that already has 2 or more tokens. By
            strictly limiting yellow groups to pairs, it preserves board space for trees and water.
          </p>
        </div>
      </div>
    </section>

    <!-- Section 8: Endgame Mastery & Tiebreakers -->
    <section id="endgame-mastery" class="guide-card">
      <div class="section-badge brush">Principle 8</div>
      <h2>Endgame Pacing & Tiebreaker Mastery</h2>
      <p>How to close out tight matches and secure the win:</p>
      <div class="endgame-grid">
        <div class="end-card">
          <h4>Pacing the Clock</h4>
          <p>
            Watch your opponent's empty spaces closely. If you are ahead in points and notice your
            rival has 3 incomplete animal cards, take full 3-token depots that fill your board to
            trigger the endgame before they can cash in their cards.
          </p>
        </div>
        <div class="end-card">
          <h4>The Golden Tiebreaker</h4>
          <p>
            If total points are tied, <strong>
              the player who placed the most animal cubes wins the game
            </strong>. In the final round, if a move yields the same points between a terrain
            upgrade and placing a cube, always place the animal cube to win the tiebreaker!
          </p>
        </div>
        <div class="end-card">
          <h4>Clean Up Bare Trunks</h4>
          <p>
            In the final 2 turns, check your board for uncapped brown trunks. A brown trunk scores 0
            points, but placing a single green foliage on top turns it into 3 or 7 points. That is a
            massive 3-to-7 point swing for a single token!
          </p>
        </div>
      </div>

      <div class="cta-banner">
        <h3>Ready to test your new strategy?</h3>
        <p>Challenge the Planner Bot and see if you can break the 90-point ceiling.</p>
        <a href="/play/harmonies" class="btn brush bark">Play Harmonies Now</a>
      </div>
    </section>
  </main>
</div>

<style>
  .strategy-page {
    min-height: 100dvh;
    padding-bottom: 60px;
    color: var(--ink);
  }

  .top-nav {
    position: sticky;
    top: 0;
    z-index: 50;
    background: rgba(242, 228, 194, 0.95);
    backdrop-filter: blur(8px);
    border-bottom: 2px solid rgba(74, 44, 16, 0.15);
    box-shadow: 0 2px 8px rgba(74, 44, 16, 0.08);
  }

  .nav-content {
    display: flex;
    align-items: center;
    justify-content: space-between;
    max-width: 980px;
    margin: 0 auto;
    padding: 10px 20px;
  }

  .back-link {
    display: flex;
    align-items: center;
    gap: 6px;
    color: var(--teal-deep);
    font-weight: 700;
    font-size: 0.95rem;
    text-decoration: none;
    transition: translate 120ms;
  }

  .back-link:hover {
    translate: -2px 0;
    color: var(--ink);
  }

  .back-link .arrow {
    font-size: 1.2rem;
  }

  .brand {
    display: flex;
    flex-direction: column;
    align-items: center;
  }

  .brand .title {
    font-family: var(--font-display);
    font-size: 1.5rem;
    font-weight: 900;
    line-height: 1;
    letter-spacing: 0.08em;
    color: var(--bark);
  }

  .brand .subtitle {
    font-family: var(--font-hand);
    font-size: 0.9rem;
    color: var(--ink-soft);
  }

  .play-btn {
    text-decoration: none;
    display: inline-flex;
    align-items: center;
  }

  .content {
    max-width: 940px;
    margin: 0 auto;
    padding: 24px 20px 40px;
    display: flex;
    flex-direction: column;
    gap: 28px;
  }

  /* Hero */
  .hero {
    text-align: center;
    padding: 24px 16px 12px;
  }

  .hero-chips {
    display: flex;
    justify-content: center;
    align-items: flex-end;
    gap: 12px;
    margin-bottom: 14px;
  }

  .hero-title {
    margin: 0 0 10px;
    font-family: var(--font-display);
    font-size: clamp(2.5rem, 6vw, 4.2rem);
    font-weight: 900;
    color: var(--bark);
    line-height: 1.05;
    letter-spacing: 0.04em;
  }

  .hero-sub {
    max-width: 680px;
    margin: 0 auto 24px;
    color: var(--ink-soft);
    font-size: 1.15rem;
    line-height: 1.5;
  }

  .quick-stats {
    display: flex;
    flex-wrap: wrap;
    justify-content: center;
    gap: 12px;
  }

  .stat-pill {
    display: flex;
    flex-direction: column;
    align-items: center;
    padding: 10px 18px;
    background: var(--cream);
    border-radius: 14px;
    box-shadow:
      inset 0 0 0 2px rgba(74, 44, 16, 0.12),
      0 2px 4px rgba(74, 44, 16, 0.08);
  }

  .stat-num {
    font-family: var(--font-display);
    font-size: 1.6rem;
    font-weight: 900;
    color: var(--teal-deep);
    line-height: 1.1;
  }

  .stat-label {
    font-size: 0.78rem;
    font-weight: 600;
    color: var(--ink-soft);
    text-transform: uppercase;
    letter-spacing: 0.04em;
  }

  /* TOC */
  .toc {
    background: var(--cream);
    border-radius: 16px;
    padding: 18px 22px;
    box-shadow:
      inset 0 0 0 2px rgba(74, 44, 16, 0.12),
      0 3px 0 rgba(74, 44, 16, 0.15);
  }

  .toc-title {
    margin-bottom: 12px;
    font-size: 1.05rem;
  }

  .toc-links {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(240px, 1fr));
    gap: 8px 16px;
  }

  .toc-links a {
    color: var(--ink);
    text-decoration: none;
    font-size: 0.92rem;
    font-weight: 600;
    padding: 4px 8px;
    border-radius: 8px;
    transition:
      background 120ms,
      color 120ms;
  }

  .toc-links a:hover {
    background: rgba(28, 147, 173, 0.12);
    color: var(--teal-deep);
  }

  /* Guide Cards */
  .guide-card {
    position: relative;
    background: var(--cream);
    border-radius: 20px;
    padding: 28px 26px;
    box-shadow:
      inset 0 0 0 2px rgba(74, 44, 16, 0.14),
      0 4px 0 rgba(74, 44, 16, 0.18);
  }

  .section-badge {
    position: absolute;
    top: -12px;
    left: 24px;
    font-size: 0.95rem;
  }

  .guide-card h2 {
    margin: 8px 0 16px;
    font-family: var(--font-display);
    font-size: 2rem;
    font-weight: 900;
    color: var(--bark);
    line-height: 1.15;
  }

  .guide-card p {
    font-size: 1rem;
    line-height: 1.6;
    margin: 0 0 14px;
    color: var(--ink);
  }

  .subtext {
    font-size: 0.9rem;
    color: var(--ink-soft);
    margin-top: 10px;
  }

  /* Split Comparison */
  .split-comparison {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(280px, 1fr));
    gap: 16px;
    margin: 20px 0;
  }

  .split-col {
    padding: 18px 20px;
    border-radius: 14px;
    background: #fff;
    box-shadow: inset 0 0 0 1.5px rgba(74, 44, 16, 0.1);
  }

  .split-col.landscape {
    border-top: 4px solid var(--leaf);
  }

  .split-col.animals {
    border-top: 4px solid var(--honey);
  }

  .split-col h3 {
    margin: 0 0 12px;
    font-family: var(--font-display);
    font-size: 1.35rem;
    color: var(--bark);
  }

  .split-col ul {
    margin: 0;
    padding-left: 18px;
    display: flex;
    flex-direction: column;
    gap: 8px;
    font-size: 0.92rem;
  }

  /* Callouts */
  .callout {
    padding: 14px 18px;
    border-radius: 12px;
    font-size: 0.95rem;
    line-height: 1.5;
    margin: 16px 0 8px;
  }

  .callout.tip {
    background: #eef8f8;
    border-left: 4px solid var(--teal);
    color: #114c59;
  }

  .callout.note {
    background: #fbf3e0;
    border-left: 4px solid var(--honey);
    color: #613e05;
  }

  /* Rules Grid */
  .rules-grid {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(280px, 1fr));
    gap: 16px;
    margin: 18px 0;
  }

  .rule-box {
    padding: 18px;
    border-radius: 14px;
    background: #fff;
  }

  .rule-box.bad {
    border: 2px solid rgba(200, 36, 79, 0.3);
    background: #fff8f8;
  }

  .rule-box.good {
    border: 2px solid rgba(126, 162, 51, 0.4);
    background: #fcfdf8;
  }

  .rule-box .icon {
    display: inline-block;
    font-size: 1.4rem;
    font-weight: 900;
    margin-bottom: 6px;
  }

  .rule-box.bad .icon {
    color: var(--berry);
  }

  .rule-box.good .icon {
    color: var(--leaf);
  }

  .rule-box h4 {
    margin: 0 0 8px;
    font-size: 1.1rem;
    color: var(--bark);
  }

  .rule-box p,
  .rule-box ol {
    margin: 0;
    font-size: 0.92rem;
    line-height: 1.5;
  }

  .rule-box ol {
    padding-left: 20px;
    margin-top: 8px;
  }

  /* Strategy Table */
  .table-wrap {
    overflow-x: auto;
    margin: 18px 0;
    border-radius: 12px;
    box-shadow: inset 0 0 0 1.5px rgba(74, 44, 16, 0.12);
    background: #fff;
  }

  .strategy-table {
    width: 100%;
    border-collapse: collapse;
    font-size: 0.9rem;
    text-align: left;
  }

  .strategy-table th {
    background: #f5eed8;
    color: var(--bark);
    font-family: var(--font-display);
    font-size: 1.05rem;
    font-weight: 700;
    padding: 10px 14px;
    border-bottom: 2px solid rgba(74, 44, 16, 0.15);
  }

  .strategy-table td {
    padding: 10px 14px;
    border-bottom: 1px solid rgba(74, 44, 16, 0.08);
  }

  .cell-stack {
    display: flex;
    align-items: center;
    gap: 8px;
    font-weight: 600;
  }

  .tag {
    display: inline-block;
    padding: 2px 8px;
    border-radius: 6px;
    font-size: 0.78rem;
    font-weight: 700;
  }

  .tag.top {
    background: #d4f0d6;
    color: #1a6320;
  }

  .tag.high {
    background: #dbeefb;
    color: #134e79;
  }

  .tag.mid {
    background: #fbf0d3;
    color: #694b05;
  }

  .tag.low {
    background: #f5f5f5;
    color: #555;
  }

  .tag.warn {
    background: #fce1e6;
    color: #8c102c;
  }

  /* Terrain Cards Grid */
  .terrain-cards-grid {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(240px, 1fr));
    gap: 14px;
    margin-top: 18px;
  }

  .terrain-card {
    background: #fff;
    padding: 14px 16px;
    border-radius: 12px;
    box-shadow: inset 0 0 0 1px rgba(74, 44, 16, 0.1);
  }

  .terrain-card h4 {
    margin: 0 0 6px;
    font-size: 1.05rem;
    color: var(--bark);
  }

  .terrain-card p {
    margin: 0;
    font-size: 0.88rem;
    line-height: 1.45;
  }

  /* Scenario Box */
  .scenario-box {
    background: #fff;
    border-radius: 16px;
    padding: 20px;
    border: 2px dashed rgba(74, 44, 16, 0.25);
    margin: 16px 0;
  }

  .scenario-header {
    margin-bottom: 12px;
  }

  .combo-steps {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
    gap: 12px;
    margin: 14px 0;
  }

  .combo-step {
    display: flex;
    align-items: flex-start;
    gap: 10px;
    padding: 10px;
    background: var(--cream);
    border-radius: 10px;
    font-size: 0.88rem;
  }

  .step-badge {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 24px;
    height: 24px;
    background: var(--teal);
    color: #fff;
    border-radius: 50%;
    font-weight: 700;
    font-size: 0.8rem;
    flex-shrink: 0;
  }

  .combo-total {
    padding: 10px 14px;
    background: #ebf7f0;
    border-radius: 8px;
    font-size: 0.95rem;
    color: #175e2f;
  }

  /* Tempo Principles */
  .tempo-principles {
    display: flex;
    flex-direction: column;
    gap: 8px;
    margin: 14px 0 18px;
  }

  .tempo-item {
    display: flex;
    align-items: flex-start;
    gap: 10px;
    background: #fff;
    padding: 10px 14px;
    border-radius: 10px;
    box-shadow: inset 0 0 0 1px rgba(74, 44, 16, 0.08);
    font-size: 0.88rem;
    line-height: 1.45;
  }

  .tempo-bullet {
    font-size: 1.15rem;
    line-height: 1.2;
    flex-shrink: 0;
  }

  /* Tier List */
  .tier-list {
    display: flex;
    flex-direction: column;
    gap: 16px;
    margin: 18px 0;
  }

  .tier-row {
    display: flex;
    border-radius: 14px;
    overflow: hidden;
    background: #fff;
    box-shadow: inset 0 0 0 1.5px rgba(74, 44, 16, 0.1);
  }

  .tier-label {
    display: flex;
    align-items: center;
    justify-content: center;
    width: 90px;
    font-family: var(--font-display);
    font-size: 1.8rem;
    font-weight: 900;
    color: #fff;
    flex-shrink: 0;
  }

  .s-tier .tier-label {
    background: #c8244f;
  }

  .a-tier .tier-label {
    background: #e2762c;
  }

  .b-tier .tier-label {
    background: #f3a83b;
  }

  .c-tier .tier-label {
    background: #7ea233;
  }

  .tier-content {
    padding: 16px 20px;
    flex: 1;
    min-width: 0;
  }

  .tier-header-info {
    margin-bottom: 12px;
  }

  .tier-header-info h4 {
    margin: 0 0 4px;
    font-size: 1.15rem;
    color: var(--bark);
    display: flex;
    align-items: center;
    gap: 8px;
  }

  .card-count {
    font-size: 0.8rem;
    font-weight: 600;
    opacity: 0.65;
    background: rgba(74, 44, 16, 0.08);
    padding: 2px 8px;
    border-radius: 12px;
  }

  .tier-desc {
    margin: 0;
    font-size: 0.88rem;
    line-height: 1.45;
    color: var(--ink-soft);
  }

  .tier-cards-grid {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(260px, 1fr));
    gap: 10px;
  }

  .animal-mini-card {
    background: #faf7ef;
    border: 1px solid rgba(74, 44, 16, 0.12);
    border-radius: 10px;
    padding: 10px 12px;
    display: flex;
    flex-direction: column;
    gap: 4px;
    transition:
      transform 0.12s ease,
      box-shadow 0.12s ease;
  }

  .animal-mini-card:hover {
    transform: translateY(-1px);
    box-shadow: 0 4px 10px rgba(74, 44, 16, 0.08);
    background: #fffdf7;
  }

  .card-top {
    display: flex;
    align-items: center;
    gap: 6px;
    flex-wrap: wrap;
  }

  .card-emoji {
    font-size: 1.25rem;
    line-height: 1;
  }

  .card-title {
    font-family: var(--font-display);
    font-size: 1.05rem;
    color: var(--bark);
    margin-right: auto;
  }

  .pill-cubes {
    background: #e8f2f8;
    color: #1a5676;
    border-radius: 6px;
    padding: 2px 6px;
    font-size: 0.72rem;
    font-weight: 700;
    letter-spacing: 0.02em;
    white-space: nowrap;
  }

  .pill-pts {
    background: #ebf7f0;
    color: #175e2f;
    border-radius: 6px;
    padding: 2px 6px;
    font-size: 0.72rem;
    font-weight: 700;
    letter-spacing: 0.02em;
    white-space: nowrap;
  }

  .card-habitat {
    font-size: 0.78rem;
    color: var(--bark);
    opacity: 0.9;
    font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
    background: rgba(74, 44, 16, 0.04);
    padding: 3px 6px;
    border-radius: 6px;
  }

  .habitat-label {
    font-weight: 700;
    opacity: 0.65;
    font-family: var(--font-body);
  }

  .card-verdict {
    margin: 2px 0 0;
    font-size: 0.8rem;
    line-height: 1.38;
    color: var(--ink-soft);
  }

  /* Traps */
  .traps-list {
    display: flex;
    flex-direction: column;
    gap: 14px;
    margin-top: 16px;
  }

  .trap-item {
    display: flex;
    align-items: flex-start;
    gap: 14px;
    padding: 16px;
    background: #fff;
    border-radius: 14px;
    border-left: 5px solid var(--berry);
    box-shadow: inset 0 0 0 1px rgba(74, 44, 16, 0.08);
  }

  .trap-num {
    display: flex;
    align-items: center;
    justify-content: center;
    width: 30px;
    height: 30px;
    border-radius: 50%;
    background: var(--berry);
    color: #fff;
    font-family: var(--font-display);
    font-size: 1.2rem;
    font-weight: 900;
    flex-shrink: 0;
  }

  .trap-body h4 {
    margin: 0 0 4px;
    font-size: 1.05rem;
    color: var(--bark);
  }

  .trap-body p {
    margin: 0;
    font-size: 0.9rem;
    line-height: 1.45;
  }

  /* AI Features */
  .ai-features {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(240px, 1fr));
    gap: 14px;
    margin-top: 16px;
  }

  .ai-box {
    background: #fff;
    padding: 16px;
    border-radius: 12px;
    box-shadow: inset 0 0 0 1.5px rgba(74, 44, 16, 0.1);
    border-top: 3px solid var(--teal);
  }

  .ai-box h4 {
    margin: 0 0 6px;
    font-size: 1rem;
    color: var(--teal-deep);
  }

  .ai-box p {
    margin: 0;
    font-size: 0.88rem;
    line-height: 1.45;
  }

  /* Endgame Grid */
  .endgame-grid {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(240px, 1fr));
    gap: 14px;
    margin: 16px 0 24px;
  }

  .end-card {
    background: #fff;
    padding: 16px;
    border-radius: 12px;
    box-shadow: inset 0 0 0 1px rgba(74, 44, 16, 0.1);
  }

  .end-card h4 {
    margin: 0 0 6px;
    font-size: 1.05rem;
    color: var(--bark);
  }

  .end-card p {
    margin: 0;
    font-size: 0.88rem;
    line-height: 1.45;
  }

  .cta-banner {
    text-align: center;
    padding: 24px 20px;
    background: #f5eed8;
    border-radius: 16px;
    border: 2px solid rgba(74, 44, 16, 0.15);
  }

  .cta-banner h3 {
    margin: 0 0 6px;
    font-family: var(--font-display);
    font-size: 1.7rem;
    color: var(--bark);
  }

  .cta-banner p {
    margin: 0 0 16px;
    color: var(--ink-soft);
  }

  .cta-banner .btn {
    font-size: 1.25rem;
    padding: 0.2em 1.2em 0.25em;
    text-decoration: none;
    display: inline-block;
  }

  @media (max-width: 640px) {
    .nav-content {
      padding: 8px 14px;
    }

    .brand .title {
      font-size: 1.2rem;
    }

    .brand .subtitle {
      display: none;
    }

    .content {
      padding: 16px 12px 30px;
    }

    .guide-card {
      padding: 20px 16px;
    }

    .tier-row {
      flex-direction: column;
    }

    .tier-label {
      width: 100%;
      height: 36px;
      font-size: 1.3rem;
    }

    .tier-content {
      padding: 14px 12px;
    }

    .tier-cards-grid {
      grid-template-columns: 1fr;
    }
  }
</style>
