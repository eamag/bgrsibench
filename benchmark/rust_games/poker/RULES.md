# Poker — Heads-Up No-Limit Texas Hold'em (`poker`)

Two-player No-Limit Texas Hold'em powered by [`rs_poker`](https://github.com/elliottneilclark/rs-poker) (`rs_poker::arena::GameState` and `rs_poker::core::Rankable`) behind `benchgame::Game` / `benchpy`.

## Match Format

- **Default config (`""`):** `hands=50,stack=200,sb=1,bb=2,ante=0,reset_stacks=1,max_raises=0`
  - **50 hands per match**, **100 BB stacks** (`200` chips; Small Blind = `1`, Big Blind = `2`).
  - Stacks reset to `200` chips at the start of every hand (standard heads-up cash match).
  - The Button (Dealer) alternates every hand (`hand_number % 2`), so each seat plays 25 hands on the Button and 25 in the Big Blind.
  - **Match scoring:** the player with higher cumulative net chips after 50 hands wins (`returns = [+1, -1]`, tie `[0, 0]`). `score(seat)` and `score_margin(seat)` report cumulative net chips won/lost.
- **Configurable options** (useful for fast offline RL / self-play training and variants):
  - `hands=<1..10000>`: e.g. `benchpy.new_game("poker", seed, "hands=1")` runs single-hand episodes for fast self-play / CFR / RL.
  - `stack=<4..2000>`, `sb=<int>`, `bb=<int>`, `ante=<int>`: blind, ante, and stack depth.
  - `reset_stacks=0|1`: `1` = cash match (default), `0` = freezeout / Sit & Go until one player busts or `hands` complete.
  - `max_raises=<0..255>`: `0` = unlimited raises (default No-Limit), `>0` = max raises per street.

## Texas Hold'em Rules

- Standard 52-card deck. Card IDs are `0..52` with `rank = card // 4` (`0=2 .. 8=T, 9=J, 10=Q, 11=K, 12=A`) and `suit = card % 4` (`0=c, 1=d, 2=h, 3=s`).
- **Heads-Up Blinds & Turn Order:**
  - The **Button** posts the Small Blind (`sb`) and acts **first preflop**.
  - The **Big Blind** posts `bb` and acts **first on Flop, Turn, and River**.
- **Streets:** Preflop (2 private hole cards each), Flop (3 board cards), Turn (4th board card), River (5th board card).
- **No-Limit Betting:**
  - Opening bet on a postflop street must be at least `bb` (or effective all-in if shorter).
  - A raise must increase the current street bet by at least the size of the previous bet/raise on that street (at least `bb`), or be an effective all-in.
  - Bets are capped at the effective stack `min(my_street_bet + my_stack, opp_street_bet + opp_stack)`.
  - At showdown, `rs_poker::core::Rankable` evaluates the best 5-card hand out of 7 cards (2 hole + 5 board); exact ties split the pot evenly.

## Action ID Encoding (`0 .. initial_stack + 1`)

- `0`: **Fold** (legal only when facing a bet, `to_call > 0`).
- `1`: **Check** (when `to_call == 0`) or **Call** (when `to_call > 0`).
- `target + 1` (for `target` in `1..=initial_stack`): **Bet / Raise to `target`** chips on the current street (e.g. `5` = bet/raise to `4` chips; `201` = all-in to `200` chips preflop).

## Observations & Hidden Information

- `obs["state"].observation(seat)` returns a JSON string containing:
  - `seat`, `current_player`, `terminal`, `hand_number`, `max_hands`, `hands_remaining`, `button`, `sb`, `bb`, `ante`, `initial_stack`, `reset_stacks`
  - `street` (`"preflop"|"flop"|"turn"|"river"`), `street_index` (`0..3`)
  - `hole_cards` (e.g. `["As", "Kd"]`), `hole_card_ids` (e.g. `[51, 45]`)
  - `board`, `board_ids`
  - `stacks`, `street_bets`, `total_commits`, `pot`, `current_bet`, `to_call`, `min_raise_to`, `max_bet`
  - `cum_chips` (net match chips won/lost over completed hands)
  - `action_history` (list of `[street_index, seat, action_id]` in the current hand)
  - `last_hand` (public summary of the previous hand; `shown_hands` is populated only on showdowns, never on folds)
- `seat_view(seat, seed)` / `gameapi.redraw(state, seat)` resamples the opponent's hole cards, the remaining deck, and the RNG state uniformly from all unseen cards.
