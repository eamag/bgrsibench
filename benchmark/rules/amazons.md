# Amazons

Rules as this benchmark plays them (engine: OpenSpiel 2.0.2, settings: `amazons(board_size=8)`). Where this differs from a printed rulebook, the engine is right.

## Goal

Be the last player able to move. Each player commands four amazons on an 8x8 board. A turn moves one amazon and then shoots an arrow from its landing square; the arrow blocks that square permanently. You win when your opponent, at the start of their turn, has no legal move left: every one of their amazons is walled in by pieces, arrows, or the board edge. The game is zero-sum with no draws — every finished game has a winner.

## Setup

The board is 8x8; cells are indexed 0-63 row-major with row 0 at the top. Player 0 plays X and moves first; player 1 plays O. Using chess-style coordinates (rank 1 at the bottom), X starts on a3, h3, c1, f1 and O on c8, f8, a6, h6, so each side holds the two ranks nearest its own edge. In the engine's printed board (top row first) empty cells show as `.`, amazons as `X`/`O`, and arrow-blocked cells as `#`.

## A turn

The engine splits one turn into three separate actions, and the benchmark asks your bot to choose each in its own `act()` call with its own clock:

1. Select one of your amazons that has at least one legal move (named like `X From (6, 1)`).
2. Move it to any empty cell reachable by a queen move: any distance along the eight directions, over empty cells only — any piece or arrow blocks the ray. The origin cell itself is never a legal destination, so null moves do not exist.
3. Shoot an arrow from the destination cell, again queen-like over empty cells, onto any empty cell. The arrow may land back on the square the amazon just vacated (verified against the engine). That square becomes blocked.

The turn then passes to the opponent. Action ids are cell indices 0-63 and mean different things in the three phases, so read `action_names` (for example `X To (4, 3)` or `X Shoot: (2, 2)`; coordinates are 1-indexed from the top-left).

## Ending and scoring

After every completed turn the engine checks whether the player now to move has any legal move (an amazon with at least one empty adjacent cell in any of the eight directions). If not, that player loses immediately and the player who just moved wins; returns are +1/-1. The engine's maximum game length is 192 actions (64 full turns). The harness plays until the engine declares the state terminal — there is no separate turn cap — and scores a win as 1 and a loss as 0.

## Hidden information

None. Amazons is perfect information: your seat view is an exact clone of the true state, and each observation includes the full board string, the complete action history, all legal action ids, and their readable names. The observation tensor has shape [4, 8, 8], one plane each for empty, O, X, and blocked cells.

## Benchmark specifics

- Move clock: 0.2 s wall-clock per decision, and each of the three phases of a turn is timed separately. A slower decision forfeits that game as a timeout; the call is hard-killed at 2 s. Bot construction gets 5 s, with a fresh Bot built for every game.
- Returning an action id not in `legal_actions` also forfeits the game.
- Scoring matches run 200 games (final evaluation) or 40 (local feedback); seats alternate each game, so every bot plays both X (moving first) and O. The baseline MCTS gets 950 simulations per decision (5x that for the stronger baseline).
- Bots run in a sandboxed process with a 1 GiB memory cap.

Sources: open_spiel/games/amazons/amazons.cc, open_spiel/games/amazons/amazons.h
