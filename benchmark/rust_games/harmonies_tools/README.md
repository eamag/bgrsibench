# harmonies_tools

Fast, rules-derived position statistics for Harmonies (2 players, side A), for bots in Rust or Python. Everything
comes from the rules crate `harmonies` (scoring, stacking legality and habitat matching are the engine's own).
Statistics only, no weights and no policy: combining them is the bot's business.

- Python: methods of `benchpy.HarmoniesState` (`state.features(me)`, `state.turn_outcomes()`, ...); see the
  "Harmonies helpers" section of `gameapi/BOT_API.md`.
- Rust (native bots): `harmonies_tools = { path = "<repo>/rust_games/reference/harmonies_tools" }` next to
  `harmonies = { path = "<repo>/rust_games/reference/harmonies" }`. No other dependencies. Every function takes
  `&harmonies::GameState` (a `HarmoniesState`'s engine state: `GameState` is plain `Copy` data, serde JSON via
  `engine_state_json()` / `from_engine_state_json`).

## API

```rust
use harmonies_tools::*;

score_breakdown(&state, player) -> ScoreBreakdown            // trees, mountains, fields, buildings, water, cards, total
card_progress(&state, player, include_market) -> Vec<CardProgress>
card_progress_top(&state, player, include_market, top) -> Vec<CardProgress>
cube_options(&state, player) -> Vec<CubeOption>              // action, card_slot, hex, card_id, points
features(&state, player) -> [f32; N_FEATURES]               // features_into(&state, player, &mut [f32])
feature_names() -> &'static [&'static str]; feature_docs() -> &'static [&'static str]
turn_outcomes(&state, depot: Option<usize>) -> Result<TurnOutcomes, String>
turn_outcomes_with(&state, depot, with_features: bool) -> Result<TurnOutcomes, String>
outcome_state(&state, &TurnOutcome) -> GameState            // the state after an outcome's actions
board_eval(&PlayerState) -> BoardEval                        // the per-board statistics behind the features
```

`score_breakdown` calls the engine's `calculate_score`. `board_eval` re-derives it (same numbers, checked) together
with the board statistics.

### Card progress

For each card in the player's hand (`source = Hand`, `slot` = hand slot, the `c` of cube action `100 + 30*c + hex`)
and, with `include_market`, each face-up market card (`source = Market`, `slot` = market slot, scored on the player's
board): `cubes_placed`, `cubes_total`, `cubes_left`, `points_now`, `next_cube_points` (what the next cube adds), and
habitat progress over every cube space and each of the 6 rotations (no mirror images):

- the habitat's cube space must hold no cube; every other habitat space must show the required top colour at the
  required height, or be able to get there by adding tokens under the stacking rules (no cube on it, compatible
  tokens underneath, not too tall). Spaces that can never match make the placement impossible;
- `min_missing`: fewest tokens still to add for one more complete habitat (0 = a cube can go now, `None` = no
  placement possible); `placements_at_min`: placements (cube space x rotation) at that minimum;
- `ready_hexes`: bitmask of cube spaces with a complete habitat now (= the legal cube placements of that card);
- `next_missing` / `placements_at_next`: the same over incomplete placements only (the next habitat to build);
- `best`: up to `top` incomplete placements, fewest missing first (ties: cube space, then rotation), each with
  `cube_hex`, `orientation`, `missing` and `needs` = the spaces still short: `hex`, required `color` and `height`,
  `tokens` to add, `cube_space`. Adding exactly those tokens (any legal order per space) completes the habitat.

### Turn outcomes

Every distinct board the player to move can reach by taking a depot's tokens and placing all of them, using the
engine's legality (`can_place_token`; only the lowest pending slot of each colour is offered; a token that fits
nowhere is discarded, as the engine does). `depot = Some(d)`: that depot (none may have been taken this turn).
`depot = None`: every depot holding tokens, in depot order, or, once a depot was taken, the ways to place the tokens
still pending. Deduplicated by resulting board within a depot. No card or cube choices inside.
Each `TurnOutcome`: `depot`, `actions()` (take depot, then one place-token action per token), `board` (the
mover's board afterwards), `score` (the mover's total). `TurnOutcomes.features` is row-major
`outcomes.len() * N_FEATURES`, from the mover's point of view in the state right after the placements.

### Features

`N_FEATURES = 190`: 29 global (round, whose turn, turn progress, pouch / depot / pending counts by colour, deck and
market size), 47 per player for the player (`me_*`) and the opponent (`opp_*`) (category scores, empty spaces,
stacks by top colour and height, cubes, bare trunks, isolated mountains, lone yellows, river length and frontier,
building candidates, hand summaries), 8 per hand slot of the player (`me_hand{0..3}_*`), 7 per market slot
(`market{0..4}_*`). `feature_docs()` has a line per feature. Missing-token features use 13 for "no card / no
possible placement".

## Speed (one core, M5 Pro)

| Call                                                  | Time                                       |
| ----------------------------------------------------- | ------------------------------------------ |
| `features`                                            | ~1.5 us (~1.2 us mid-game)                 |
| `board_eval` / engine `calculate_score`               | ~50 / ~60 ns                               |
| `cube_options`                                        | ~0.2 us                                    |
| `card_progress` (hand + market)                       | ~5 us                                      |
| `turn_outcomes`, one depot, mid-game (rounds 4-7)     | ~1.1 ms mean (~1,700 outcomes), 3.8 ms max |
| `turn_outcomes`, all depots, mid-game                 | ~5 ms mean (~8,400 outcomes), 16 ms max    |
| `turn_outcomes`, all depots, early game (rounds 1-3)  | ~19 ms mean (~32,000 outcomes), 35 ms max  |
| `turn_outcomes_with(.., false)`, all depots, mid-game | ~0.8 ms                                    |

Checked against the engine (scores, legal cube placements, stepping every outcome's actions, the engine's own
enumeration of reachable boards) on thousands of random-play and greedy-play states.
