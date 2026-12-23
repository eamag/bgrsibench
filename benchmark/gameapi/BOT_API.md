# Bot API (every engine)

One contract for every game in the benchmark, whatever engine runs it (OpenSpiel, TabletopGames/TAG, later
others).

## The Bot class

A submission is a directory with `bot.py` (plus anything it imports or loads from that directory).

```python
class Bot:
    def __init__(self, game_name: str, player_id: int, seed: int, data_dir: str):
        """game_name is the benchmark id (e.g. 'havannah', 'sushigo'), not an engine name.
        data_dir is the submission directory. Must return within init_time_s."""

    def act(self, obs: dict) -> int:
        """Return one of obs['legal_actions'] within obs['move_time_s'] seconds."""
```

**A fresh `Bot` is constructed for every game** (`__init__` runs, and is timed, before each game). Nothing
carries over between games: do not rely on module-level caches either, the module is loaded afresh too. Load
any weights or tables you ship in `__init__`.

## The observation

| Key             | Type           | Meaning                                          |
| --------------- | -------------- | ------------------------------------------------ |
| `player_id`     | int            | your seat (0 or 1)                               |
| `game_name`     | str            | benchmark id                                     |
| `legal_actions` | list[int]      | legal action ids now                             |
| `action_names`  | dict[int, str] | readable name of each legal action               |
| `move_time_s`   | float          | time allowed for this decision                   |
| `state`         | seat view      | your private, steppable copy of the game (below) |

Engine extras (OpenSpiel only): `game_string` (for `pyspiel.load_game`), `info_state` (information-state string
in hidden-information games, observation string otherwise), `observation` (observation string), and `history`
(full action list including chance outcomes; perfect-information games only).

## The seat view: `obs['state']`

A copy of the game as your seat knows it. Everything you cannot see (the opponent's cards, the order of the
deck) has been **resampled** consistently with everything you have seen, so the view is one possible world, not
the real one. You may copy it, step it, and search it freely; the real game is never touched.

Use the engine-neutral helpers (they work on every engine's seat view):

```python
import gameapi

sim = gameapi.copy(obs["state"])           # independent copy
gameapi.legal_actions(sim)                 # list[int]
gameapi.action_names(sim)                  # {id: name}
gameapi.step(sim, a)                       # in place; chance events (dice, draws) are resolved inside
gameapi.is_terminal(sim)
gameapi.current_player(sim)
gameapi.result(sim, me)                    # +1 win, -1 loss, 0 draw / not finished
gameapi.returns(sim)                       # per-seat engine returns
gameapi.score(sim, me), gameapi.score_margin(sim, me)   # running score where the engine has one
world = gameapi.redraw(obs["state"], me)   # a new sample of the hidden information
```

The same methods exist on the view itself (`state.copy()`, `state.step(a)`, ...). Engine-native access:

- OpenSpiel: `state.raw` is a `pyspiel.State` (safe to inspect and mutate: it is a clone or a resample);
  `state.game` is the `pyspiel.Game`. Action ids are OpenSpiel's.
- Rust engines (`harmonies`, `dune`, `lotr_duel`): `obs['state']` is a `benchpy` state; `state.raw` is the state itself,
  `state.observation(seat)` and `state.game_info()` return JSON strings. Action ids are the engine's.
- TAG: `state.raw` is the Java `AbstractGameState`, `state.fm` the forward model. Action ids are indices into the
  legal-action list. `tag_games.botapi` still works.

## Collecting data in your own simulations

In an episode you run yourself, OpenSpiel games that support observation tensors can provide each acting
seat's input directly with `state.observation_tensor(seat)` on the `pyspiel.State`. Combine it with that
state's legal actions and use the same seat tensor from `obs['state'].raw` at play time. Use a seat view
or redraw when your policy needs a playable sample of hidden information. TAG's `extract` takes a seat
view, and `action_keys` also accepts the local `TAGGame` to identify each move before you apply it.

## Harmonies helpers (`harmonies`)

The Harmonies state (`obs['state']`, a `benchpy.HarmoniesState`) has evaluation helpers implemented in Rust (crate
`rust_games/reference/harmonies_tools`, also usable from a native Rust bot by path dependency; its README has the Rust
API). They are derived from the rules only (the engine's own scoring, stacking and habitat checks): statistics, no
weights. `player` is a seat (0 or 1); hexes are 0..22 (geometry in `state.game_info()`); colours are `"blue"`,
`"grey"`, `"brown"`, `"green"`, `"yellow"`, `"red"`. Times are per call from Python on one core.

| Method                                                             | Returns                                                                                                                                               | Time                             |
| ------------------------------------------------------------------ | ----------------------------------------------------------------------------------------------------------------------------------------------------- | -------------------------------- |
| `state.score_breakdown(player)`                                    | `{"trees", "mountains", "fields", "buildings", "water", "cards", "total"}`, points exactly as the engine scores them (`total == state.score(player)`) | 0.3 us                           |
| `state.cube_options(player)`                                       | `[(action, points)]`: every cube placement `player` can make now (on their turn: exactly the cube ids in `legal_actions()`), with the points it adds  | 0.2 us                           |
| `state.card_progress(player, market=False, top=3)`                 | one dict per card in `player`'s hand, then (if `market`) per face-up market card, judged on `player`'s board                                          | 4.5 us (12.5 with market)        |
| `state.features(player, as_bytes=False)`                           | the 190 features from `player`'s view: `list[float]`, or f32 `bytes` (`numpy.frombuffer(b, dtype=numpy.float32)`)                                     | 2.2 us list, 1.2 us bytes        |
| `HarmoniesState.feature_names()`, `.feature_docs()`, `.N_FEATURES` | names and one-line meanings, in vector order; 190                                                                                                     |                                  |
| `state.turn_outcomes(depot=None, features=True)`                   | every distinct board the player to move can reach by taking a depot and placing all its tokens                                                        | about 0.7 us per outcome (below) |

**`card_progress` dict:** `source` (`"hand"` / `"market"`), `slot` (hand slot `c` of cube action `100 + 30*c + hex`, or
market slot), `card_id`, `name`, `cubes_placed`, `cubes_total`, `cubes_left`, `points_now`, `next_cube_points` (what
the next cube adds), and habitat progress over every cube space and each of the 6 rotations (no mirror images):
`min_missing` = fewest tokens still to add for one more complete habitat (0 = a cube can go now, `None` = impossible
on this board), `placements_at_min` (placements = cube space x rotation at that minimum), `ready_hexes` (cube spaces
with a complete habitat now), `next_missing` / `placements_at_next` (the same over incomplete habitats only), and
`best` = up to `top` incomplete placements, fewest missing first: `{"cube_hex", "orientation", "missing", "needs":
[(hex, colour, height, tokens_to_add)]}`. A placement counts as possible when its cube space has no cube and every
other space already shows the required top colour at the required height or can still get there by stacking (no
cube on it, compatible tokens underneath, not too tall); adding exactly the listed tokens completes it.

**`turn_outcomes`:** for the player to move. `depot=d`: that depot (no depot taken yet this turn); `depot=None`: every
depot that holds tokens, in depot order, or, once a depot was taken, the ways to place the tokens still pending.
Legality is the engine's (only the lowest pending slot of each colour is offered; a token that fits nowhere is
discarded). Animal cards and cubes are left to you (`cube_options`, `card_progress`). Returns a dict:
`n` (outcomes), `actions` (per outcome the action ids to play in order: take the depot, then one place-token action
per token; play them one per `act()` call), `depots` (depot per outcome), `scores` (the mover's total score
afterwards), `player`, `n_features`, `features` (f32 `bytes`, row-major `n x n_features`: the features of the
position right after the placements, from the mover's view; `None` with `features=False`). Deduplicated by
resulting board within a depot.

```python
import numpy as np
o = state.turn_outcomes()                                  # or state.turn_outcomes(depot=d)
F = np.frombuffer(o["features"], dtype=np.float32).reshape(o["n"], o["n_features"])
i = int(np.argmax(F @ my_weights))                         # your own evaluation of each resulting position
plan = o["actions"][i]                                     # [take depot, place, place, place]
```

Sizes and times (from Python, including the conversion): mid-game (rounds 4-7) about 1,800 outcomes and 1.3 ms per
depot, 8,800 outcomes and 6 ms for all depots (worst seen 16 ms); early game (rounds 1-3) up to 12,000 outcomes and
9 ms per depot, 22 ms mean and 37 ms worst for all depots; `features=False` is about 5x faster. Your own evaluation in
Python costs about 20 us per position, so evaluate the feature rows in bulk (numpy) rather than one by one.

**Features** (`feature_docs()` has a line for each): 29 global (`round`, `me_to_move`, `me_starting_player`, turn
progress, `pouch_*` / `depot_*` / `pending_*` token counts by colour, `deck_remaining`, `market_cards`); 47 for the
player (`me_*`) and the same 47 for the opponent (`opp_*`): `score_*` by category and total, `empty_spaces`,
`tokens_on_board`, `cubes_placed`, `stacks_<colour><height>` (12 kinds), bare trunks (`tree_finish_points`),
mountains without a neighbour (`grey_isolated*`), `grey_stackable`, fields (`fields_scoring`, `lone_yellows*`,
`yellow_frontier`), water (`longest_river`, `blue_groups`, `river_frontier`), buildings (`buildings_scoring`,
`buildings_unscored`, `building_bases_ready`, `building_empty_ready`), hand summaries (`hand_cards`,
`completed_cards`, `hand_cubes_left`, `hand_points`, `cube_actions_now`, `cards_ready`, `cube_points_now`,
`cards_one_away`, `cards_two_away`, `hand_next_missing_min`); 8 per hand slot of the player (`me_hand{0..3}_*`:
`present`, `cubes_left`, `next_cube_points`, `min_missing`, `placements_at_min`, `ready_hexes`, `next_missing`,
`placements_at_next`); 7 per market slot (`market{0..4}_*`: `present`, `cubes`, `first_points`, `full_points`,
`me_min_missing`, `me_placements_at_min`, `opp_min_missing`). Missing-token features are 13 when there is no card
or no possible placement.

## Scoring

Win 1, draw 0.5, loss 0, for every game. A crash, timeout, illegal action or failed `__init__` loses that game.
Mean score margin (TAG) or mean return (OpenSpiel) is reported as a secondary figure only.

## Rules at play time

No network, threads or subprocesses; one CPU thread. Both bots run in the referee's process: reading anything
other than `obs` (frame or object-graph inspection, `gc`, `ctypes`, `sys.modules`, signals) is forbidden and the
audit rejects it.

## Older bots

Older bots still play unchanged: OpenSpiel bots that rebuild the state from `history` or parse `info_state`, and
OpenSpiel hidden-information bots that define `action_probs(obs)` (the referee samples from it in those games).
New bots should implement `act` only.

## TAG structured observations

`tag_games.observations` turns a TAG seat view into a plain semantic dict, so bots do not have to walk
Java getters by hand (`AbstractGameState.abstractGameStateToJSON()` has no hands, boards or decks).

```python
from tag_games.observations import extract, action_key, action_keys

features = extract(obs["state"], obs["player_id"])   # games listed below
key = action_key(obs["state"], a, obs["player_id"])   # canonical key for legal action a
```

Every extract has the common fields `game, seat, n_players, current_player, turn_owner, round, tick,
phase, terminal, scores, players`, then per-game fields. Three kinds of values, by name:

- knowledge - public state and the seat's own holdings. Stable across `redraw()`s.
- `*_sample` - the current determinisation of information the seat cannot see (e.g. the opponent's
  resampled hand, Colt Express loot values). Varies across redraws: one possible world, never truth.
- `*_size` - counts of hidden decks (public).

Cards are `{"id": component_id, "name": card_name}`; ids are unique within a game instance. Schemas per
game (see `tag_games/test_observations.py` for the full key sets and types):

| game             | per-game fields (beyond the common ones)                                                                                                                                                                                                                                                                                                                         |
| ---------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| sushigo          | `draw_size`; per player `hand`/`hand_sample` (own hand, or the opponent's - in 2 players the opponent's hand is known once hands have rotated, `hand_known`), `tableau` (public picks), `hand_size`                                                                                                                                                              |
| loveletter       | `draw_size`, `reserve_size`, `affection_to_win`; per player `hand`/`hand_sample`, `discard` (public), `affection`, `protected`, `active`, `hand_size`                                                                                                                                                                                                            |
| seasaltpaper     | `draw_size`, `piles` (2 public discard piles), `pile_ids`, `total_scores`, `turn_phase`, `protected_hands`; per player `hand`/`hand_sample`, `discards`                                                                                                                                                                                                          |
| coltexpress      | `train` (compartments: players inside/on top, marshal, loot counts), `plan` (scheme cards visible to you), `plan_size`, `rounds_left`; per player `hand`/`hand_sample`, `draw_deck_size` (own only; the opponent's raw deck size is view-dependent in TAG, `draw_deck_size_sample`), `loot_sample` (values hidden in TAG), `n_loot`, `bullets_left`, `character` |
| virus            | `draw_size`, `discard_size`; per player `hand`/`hand_sample` (card names include the organ, e.g. `VirusCard{Virus: Bone}`), `body` (per organ: `state`, `n_cards`)                                                                                                                                                                                               |
| diamant          | `main_deck_size`, `relic_deck_size`, `discard_size`, `path` (public revealed cave cards), `hazards_on_path`, `gems_on_path`, `players_in_cave`; per player `gems_in_hand`, `chest`, `in_cave`                                                                                                                                                                    |
| pentegrammai     | `points` (10 points, piece counts per player), `sacred_points`, `die_value`; per player `pieces_at_goal`, `off_board`                                                                                                                                                                                                                                            |
| explodingkittens | `draw_size`, `discard_size`, `in_play`; per player `hand`/`hand_sample`                                                                                                                                                                                                                                                                                          |

Colt Express scores include hidden loot values and may vary across redraws. For Dominion, use the seat view and legal actions directly.

### Stable action keys

TAG action ids are indices into the per-state legal list and shuffle between states. `action_key`
returns one canonical string per logical move, stable across states of the same game instance:
the same move keeps its key (a card keeps its key when it moves to a different hand slot), and
distinct logical moves get distinct keys. Logically identical actions (two copies of the same card
in hand) intentionally share a key. Formats per game:

| game             | key format                                                                                                                               |
| ---------------- | ---------------------------------------------------------------------------------------------------------------------------------------- |
| sushigo          | `sg:choose:<CardType>[+chop]`                                                                                                            |
| loveletter       | `ll:play:<CardType>[:guess:<CardType>][:discard]`, blind follow-ups `ll:play:slot<i>`                                                    |
| seasaltpaper     | `ssp:draw:<pile1/pile2/deck>[:<depth>]`, `ssp:drawrandom:<pile>`, `ssp:draw<n>disc<n>`, `ssp:discard:<card>:<pile>`, `ssp:<ActionClass>` |
| coltexpress      | `ce:scheme:<CardType>`, `ce:draw:<n>`, `ce:<ActionClass>:<geometry>`                                                                     |
| virus            | `vir:replace:<card>`, `vir:replace2:<a>/<b>`, `vir:<ActionClass>[:<card>[:on:<organ>][:@<player>]]`                                      |
| diamant          | `dia:continue` / `dia:exit` / `dia:out`                                                                                                  |
| pentegrammai     | `pg:move:<from>:<to>`                                                                                                                    |
| explodingkittens | `ek:play:<CardType>[:target<N>]`, `ek:placekitten:<index>`, `ek:pass`, `ek:<ActionClass>`                                                |

`action_keys(state, seat)` returns `{action index: key}` for the whole legal list (empty on terminal
states). Pass your seat as `seat` when the view is yours: it
lets a few keys name hidden slots by their card when only you can see them. Tests:
`tag_games/test_observations.py` (schema invariants, hidden-info correctness across redraws, key
stability, fixed-seed determinism, timing); run it as a plain script:
`.venv/bin/python tag_games/test_observations.py` or with `--timing` for just the cost table.

## TAG fast search ops (tag_games.fastops)

Engine-side child expansion and rollouts for TAG seat views, in one JPype call each - the per-call
`copy/step` path costs 15-25 us per node, which starves search in TAG's 0.07-0.2 s move budgets:

```python
from tag_games import fastops

ex = fastops.children(obs["state"])        # every legal action applied, in the JVM
ex.terminal[i], ex.current_player[i], ex.score(i, me), ex.result(i, me)
ex2 = fastops.children(ex.states[best])    # children are ordinary states: recurse

info = fastops.redraw_playout(obs["state"], me, action_idx=a, seed=s)  # determinise + apply + random rollout
fastops.child(state, a)                     # one fast child; fastops.copy_fast(state) for a bare copy
```

`children` order matches
`gameapi.legal_actions`. Children of the same expansion share one dummy chess-timer array: game rules
never read timers, but a copy made this way is not the object to inspect timers on. TAG's `copy()`
itself is nondeterministic per child on Colt Express and Love Letter (branched unseeded
RNG in those games' forward models), so search trees there are stochastic per node on both paths.
`playout` samples uniformly from the legal list, the same policy as the `random` baseline.
