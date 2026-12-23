# Game interface ()

Every engine plugs into the one referee (`harness/match_worker.py`) through an adapter. OpenSpiel and
TabletopGames (TAG) are the two adapters today; Ludii, a designer's executable or an original Python game would
be a third file here plus one line in `ENGINES` (`__init__.py`).

## What an adapter provides

`GameAdapter` (one per benchmark game id, built by `get_adapter(game_id)` from `GAME_INFO["engine"]`):

| Member                                      | Meaning                                                                                |
| ------------------------------------------- | -------------------------------------------------------------------------------------- |
| `new_game(seed) -> RefereeState`            | a new game; any opening chance events already resolved                                 |
| `seat_view_supported`                       | False when hidden information cannot be resampled (the game stays out of new runs)     |
| `legacy_action_probs`                       | True when v5 bots' `action_probs` must be sampled (OpenSpiel hidden-information games) |
| `forfeit(loser) -> (returns, margins)`      | what a forfeited game records                                                          |
| `create_baseline(name, seat, seed)`         | the engine's public/held-out baselines, same `act(obs)` contract                       |
| `worker_readable_paths()` / `rules_paths()` | files the sandboxed referee / the developer agent may read                             |

`RefereeState` (the real game, never shown to a bot):

| Method                                                  | Meaning                                                                                                                                                     |
| ------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `current_player()`, `legal_actions()`, `action_names()` | decision node only: chance is never exposed                                                                                                                 |
| `apply_action(a)`                                       | applies `a`, then resolves chance events with the referee's seeded generator                                                                                |
| `is_terminal()`                                         |                                                                                                                                                             |
| `outcome()`                                             | per seat 1 / 0.5 / 0 (the league score)                                                                                                                     |
| `returns()`, `margins()`                                | engine returns and score margin (secondary figures)                                                                                                         |
| `seat_view(seat, rng)`                                  | a steppable copy for `seat` with everything it cannot see resampled consistently with what it has seen; it must share no mutable object with the real state |
| `native_obs(seat)`                                      | cheap engine extras for the observation (never hidden information)                                                                                          |

## What a seat view provides (bot side)

The object in `obs['state']` must implement the methods `gameapi` calls: `copy()`, `redraw(player)`,
`legal_actions()`, `action_names()` (or `action_descriptions()`), `step(a)` (resolving chance inside),
`is_terminal()`, `current_player()`, `result(player)` (+1/−1/0), `returns()`, `score(player)`,
`score_margin(player)`, plus `raw` for engine-native access. Bot-side code must live where bots may read it
(`gameapi/`, `tag_games/`), not under `harness/`.

## Adapters today

- **OpenSpiel** (`openspiel_adapter.py`): perfect information → `state.clone()`. Hidden information →
  `gameapi.openspiel.resample_seat_view`: OpenSpiel's `resample_from_infostate`, except gin_rummy, whose
  resampler keeps the true history (so `history()` and the opponent's information string would leak the deal);
  there the view is rebuilt by swapping hidden cards in the chance outcomes and replaying. go_fish, dark_hex,
  liars_dice, leduc_poker and nv_bidding have no working resampler: `seat_view` False.
- **TAG** (`tag_adapter.py`): TAG's `copy(playerId)` redraws hidden components from that seat. The wrapper
  protects the Sushi Go referee state from mutations during copying and samples Love Letter's face-down
  reserve card. Hidden-information games use TAG's competition mode to omit the unredacted engine history.

- **Rust** (`rust_adapter.py`): every game in `rust_games/` through the `benchpy` extension; the seat view
  is the engine's own `seat_view(seat, seed)` (Harmonies: unseen deck shuffled, token PRNG reseeded).

## Checking a new adapter

Play a few hundred random-vs-random games through `engine.run_match` and sample seat views against the truth
(`scratch/validate/validate_game.py`): hidden-information games should differ from the truth at most
decisions, perfect-information games never, and the seat's own information and legal actions always match.
