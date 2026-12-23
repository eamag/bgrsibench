# The Lord of the Rings: Duel for Middle-earth (lotr_duel)

A native Rust implementation of The Lord of the Rings: Duel for Middle-earth (Repos
Production 2024, Bauza & Cathala; exactly 2 players — a 7 Wonders Duel
reimplementation) behind `benchgame::Game`. The rules target **the physical game**: the
official rulebook and Player Aids (EN/FR/DE), the printed components, and Repos
Production's official FAQ and rulings — consolidated as the rule of record in
[`RULES.md`](RULES.md). The community reference state machine `engine.mjs` — kept, with the
original playtest JSONs, in the local (git-ignored) archive `scratch/game_rules/playtest_data/`
— is a cross-check, not a spec: it is an unpublished fan playtest app whose own README says
its card effects "still await card-by-card review". The static data (69 chapter cards, 7 landmark tiles, 7 regions, 6
races with 18 alliance tokens, the 3 display layouts, the ring track) is transcribed from
`playtest_data/board.json` and `playtest_data/chapter-cards.json` and verified against
the printed components. Seat 0 = Fellowship, seat 1 = Sauron; Sauron takes the first
turn.

## Layout

- `RULES.md` — the rule of record: the physical game (official rulebook, Player Aids, FAQ, rulings), including
  the printed landmark costs and the quest-track map.
- `src/types.rs` — value types: skills, colors, races, chaining symbols, token triggers,
  `Effect` (queue entries), `EffectSpec` (printed effects), pending `Choice`, `Victory`.
- `src/data.rs` — the transcribed static tables (`CARDS`, `LANDMARKS`, `REGIONS` +
  `ADJACENCY`, `RACE_TOKENS`, `LAYOUTS`, ring bonuses) and name helpers.
- `src/state.rs` — the plain-value `GameState` (serde round-trips exactly as
  `engine_state_json` / `from_engine_state_json`).
- `src/rules.rs` — setup, pricing (chaining, permanent/flexible skills, landmark
  surcharge), the effect queue (`drain`: check-before-pop, choice pauses), root actions
  (play / discard / landmark), choice resolution, chapter flow and win checks.
- `src/bench.rs` — the `benchgame::Game` impl (`LotrDuel { pub state }`): action ids,
  observation JSON, `seat_view` hidden-info resampling, `game_info_json`.
- `tests/data.rs` — structural data tests (counts, spot checks from the JSONs, landmark
  costs, adjacency, layouts, chain graph).
- `tests/rules.rs` — rule semantics on directly constructed states (pricing, conflicts,
  alliance triggers, ring, win checks, chapter flow, token effects, engine discipline).
- `tests/fullgame.rs` — 120 seeded random playouts: termination within 140 root
  decisions, replay determinism, serde round-trips.
- `tests/privacy.rs` — hidden-info assertions: views keep everything public and the
  observation identical while actually resampling facedown slots, unseen discard and
  unknown alliance tokens; RecoverPlay knowledge asymmetry; pair-pick reveals.
- `tests/contract.rs` — the shared `benchgame::testkit` suite.

## Action-id layout

- `0..=19` play slot i — quiescent, available (all covering slots taken) and affordable.
- `20..=39` discard slot i — quiescent and available (affordability not required);
  income = chapter coins (x2 with the Humans discard token).
- `40..=42` take landmark i (market index) — quiescent, affordable, region has no
  fortress (either owner); +1 coin per fortress the taker already owns.
- `43..=122` choice option k — only while a choice is pending; the skip option, when the
  choice is optional, is the last one.
- At a pending choice only `43..` are legal; at quiescence only the root ranges; at a
  terminal state nothing. `num_distinct_actions = 123`.

`scores()` is the game's own progress metric (no VP exist): per seat the number of
regions with presence (units > 0 or own fortress) — also the chapter-3 fallback ranking.

## Validated rules (tests/data.rs, tests/rules.rs)

- Setup: coins [3, 2]; units 2 Fellowship in Arnor, 2 Sauron in Mordor; landmark stack =
  shuffle(7) with the top 3 in the market; each race's 3 tokens shuffled; chapter 1
  dealt (20 slots in layout order, 3 hidden leftovers to the discard, `seen = 0`);
  Sauron to act. Chapters 2 and 3 are shuffled lazily from `rng_state` at their
  transition; the market refills to 3 only then.
- Availability/visibility are derived, never stored: a slot is available when untaken
  with all `DependsOn` slots taken; visible when faceup or available.
- Price: chaining (a played card granting the required symbol) makes the card free;
  otherwise missing skills after permanent skills, one flexible point per optional
  skill card, one per `BENEFIT_FROM_ANY_SKILL` token (exhaustive minimization, the
  reference `missing()`), plus printed coins; landmarks add +1 coin per own fortress
  unless the Dwarves token is held. Skills are permanent, never consumed.
- Root actions queue (front, in order): the card's effects (red cards: +1 unit with the
  Humans token, any region with the Elves token), then `CHAPTER_CARD_<COLOR>_USED`
  triggers of tokens owned before the play, then `CHAINING_SYMBOL_USED` triggers (only
  chained plays). Landmark takes queue the tile's effects then `LANDMARK_TILE_USED`
  triggers. Tokens gained mid-resolution never fire on the play that created them.
- Drain: win check (6 distinct races, then 7-region presence — acting player only)
  before each pop and after each resolve; a pending choice pauses the queue; ring 14
  wins inside the ring effect (Fellowship: Mount Doom, Sauron: catch) and clears the
  queue before any bonuses; all 20 slots taken at the queue's end deal the next chapter
  (chapter 3: fallback by region presence, exact tie = draw, winner -1); then the turn
  passes, unless an extra turn is pending — it is offered as a mandatory take-or-decline
  choice (`ChoiceKind::ExtraTurn`) placed after any chapter transition, so the player
  sees the new chapter's cards before deciding; multiple grants do not stack.
- Alliance picks: the pair pick fires exactly when a race's support becomes 2 and its
  stack is non-empty (reveal top 2, forced); the trio pick fires once per player at 3
  distinct supported races with non-empty stacks (top 1 of the first three races in
  first-support order, forced), queued after a just-fired pair pick. Grey Havens: pick a
  race (skippable — the effect as a whole is optional), reveal its top 2, take 1
  (mandatory — see below). Taking a token
  compacts the stack (the unchosen revealed token stays known); OneTimeImmediate
  effects queue at the take.
- Board effects: placements clamp to the 15-unit supply and both sides lose
  `min(fp, sp)` in the region (fortresses never fight); moves are per unit to a
  neighboring region (suicide moves legal); enemy-unit removal, fortress removal and
  the Ents maneuver are per-step skippable (skip forfeits the remaining steps);
  `DiscardEnemyGray` moves an opponent played gray card to the discard (`seen = 3`,
  its skills/chaining are lost); `RecoverPlay` marks the whole discard seen by the
  chooser at choice creation and plays the pick for free (no cost, no chaining
  triggers, color triggers with the pre-play token set do fire).
- Economy: income caps at 30 coins on the map, losses clamp at 0, discard income is
  chapter coins (x2 with the Humans token).

## Flagged decisions (reconciled against the official rulebook and rulings)

Community defaults from engine.mjs, checked 28 Nov 2026 against the official rulebook/Player-Aid PDFs and
BGG rulings (rule of record: [`RULES.md`](RULES.md); the evidence dossier — quote-level sources, photo reads,
thread citations — is the local, untracked archive `scratch/game_rules/`):

- FLAG A — pair alliance triggers fire exactly once per race (at the 2nd symbol). CONFIRMED: only 2 Green
  cards per race exist, so a 3rd matching symbol is impossible in legal play; discard-pile plays (Barad-dur,
  Wizards token) do count toward the trigger (INFERRED: state-based "as soon as you have" wording).
- FLAG B — mid-effect choices may be skipped; skipping forfeits the remaining steps of that effect.
  CONFIRMED for track bonuses and alliance-token effects (official Repos ruling: "it's optional"); landmark
  effects are declinable but then wasted (INFERRED, all-or-nothing community framing); partial declines are
  UNCLEAR officially — this engine treats effects as all-or-nothing.
- FLAG C — skills are modeled as permanent, reusable resources. The rulebook says "Each symbol may only be
  used once per turn, on each of your turns" — behaviorally identical here: a turn is exactly one purchase
  (rulebook p.3), the only in-turn card play (RecoverPlay) is free, and extra turns are new turns (official
  ruling), so no state can distinguish the two models.
- FLAG D — the RecoverPlay choice is skippable even with a non-empty discard. CONFIRMED (optional ruling).
- FLAG E — win-check order: ring (inside the ring effect) -> races -> regions, checked before every queue
  pop and after every resolve; only the acting player can win. engine.mjs order kept (no official
  statement found; it can only bind when one play grants two wins at once).
- FLAG F — fallback winner = most regions present, an exact tie is a shared draw. CONFIRMED (rulebook).
- FLAG G — unit supply clamps placements at 15 on board, coin losses clamp at 0, income caps the map at 30
  coins (component counts: 15 units/side, 30 coins total; the official FAQ confirms the cap — a gain with the
  supply exhausted places nothing).
- Extra turns — granted but optional, and non-cumulative: the official FAQ answers "Suis-je obligé d'appliquer
  un effet dont je bénéficie ?" with "Non.", and the designer ruling is "You get only 1 extra turn. You cannot
  add extra turns." (Antoine Bauza, BGG thread 3386845). Modelled as a mandatory take-or-decline
  `ChoiceKind::ExtraTurn` issued at end of turn; turns still chain when earned during the extra turn itself.
- Grey Havens follow-up token pick — **mandatory**: "Choose 1 to place in front of you" (Player Aid, identical
  in EN/FR/DE), and the decline is all-or-nothing at the race choice, before the reveal. engine.mjs also
  forces it.
- Trio trigger with an exhausted stack — UNCLEAR, the one open rules question. The code counts only races
  whose stack is non-empty before testing for 3, so three distinct symbols do not fire the trio if one of
  those races has run out of tokens; the physical text puts the condition on symbols ("when you have 3
  different Race symbols"), which would fire and take from whichever of the three stacks still hold tokens.
  No official statement either way; engine.mjs takes the symbol reading.
- Ring track — 14 steps per side, both sides carry the same 4 bonuses, positions 3/6/9/12 with order
  coin -> unit -> another turn -> remove fortress. CONFIRMED from the printed track at high zoom. The
  rulebook's worked example (a 2-Ring play reaching a coin bonus) is inconsistent with the printed spacing;
  the track is authoritative, and this engine follows the track.
- Landmark skill costs — CONFIRMED for all 7 tiles: the Player Aid prints no costs, so both the 2500 px
  component photograph and the rectified per-tile faces were read icon-by-icon against the rulebook's colour
  legend (Ruse dark, Strength blue, Courage red, Knowledge green, Leadership purple). The two dissenting
  transcriptions found online are each a one-tile copy-paste artefact and are falsified by the photos.

## Notes and deviations (spec vs data/reference)

- `PlayerState` carries `eagles` and `race_order` fields beyond the spec's layout: the
  Hobbits' Eagles token support counts as a distinct race for the six-race win (no
  stack, so it never triggers picks — the official FAQ also confirms the Eagle symbol
  does not count toward the pair/trio Alliance-token triggers, only Green-card symbols
  do, matching this model), and the trio reveal uses the races in
  first-support order (engine.mjs relies on JS object key insertion order). Both are
  required to replicate the reference; everything else follows the spec's struct.
- `played` is `[u8; 64]`, not 40: a player can hold more than 40 played cards (up to a
  provable 62 = 60 slot plays + 2 recoveries); serde's derive only supports arrays up
  to 32 elements, so the big arrays use a small custom serde helper (`types::serde_big`).
- Alliance stacks compact from index 0 with a `NO_TOKEN` (255) sentinel instead of an
  explicit per-race length field; `stack_len` derives it.
- The chain symbol FISH is granted by ch1-06 but required by ch3-06 (a ch(n-2) chain;
  every other requirement chains from the immediately preceding chapter). Transcribed as
  printed; the chain-graph test asserts "granted exactly once, from an earlier chapter".
- `seat_view`'s card resampling is chapter-aware: the spec's "all 69 minus accounted"
  pool does not conserve in chapters 1-2 (those decks are still undealt, and the seat
  knows a facedown chapter-1 slot cannot hold a chapter-3 card), so hidden positions are
  dealt per chapter from that chapter's unaccounted cards — the same multiset the seat
  can deduce in every real state.
- The observation shows a slot's card id only when the slot is visible; taken slots show
  null (their cards are public through `players.played` / the seen discard). The pending
  choice is public state (kind, optional, option count); option names are included only
  for the acting seat.
- engine.mjs resolves the extra turn without a decision in non-training mode (a boolean
  that survives a chapter transition), so it has no extra-turn choice in its action
  space; this crate adds one (`ChoiceKind::ExtraTurn`, options take/decline, issued
  after any chapter transition). Multiple `TakeAnotherTurn` grants in one action do not
  stack in either.

## Running

```
cargo test --offline --manifest-path rust_games/Cargo.toml -p lotr_duel
cargo build --offline --release -p lotr_duel
```
