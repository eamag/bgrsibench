# Pig

Rules as this benchmark plays them (engine: OpenSpiel 2.0.2, settings: `pig`). Where this differs from a printed rulebook, the engine is right.

## Goal

Be the first player to reach a total score of 100 or more. Each player has a running banked score and, during their turn, a separate turn total that is at risk.

## Setup

Two players, both starting at score 0. Player 0 takes the first turn. The game uses a single fair six-sided die; each face (1 through 6) comes up with probability 1/6.

## A turn

On your turn you repeatedly choose one of two actions:

- **Roll**: the die is cast. If the result is 2 through 6, that value is added to your turn total and you may roll again or stop. If the result is 1, your turn total is wiped to zero, you bank nothing, and the turn passes to your opponent.
- **Stop**: your turn total is added to your banked score, the turn total resets to zero, and the turn passes to your opponent.

There is one forced-move rule: if your banked score plus your current turn total is already 100 or more, **stop** is the only legal action. You cannot risk a roll that could push you over the target, because the engine ends the game the moment any player's banked score reaches 100.

## Ending and scoring

The game ends immediately when any player's banked score reaches 100 or more. That player wins (+1 utility); every other player loses (-1 utility in the two-player game). The win is checked only against banked score, not score plus turn total, so you must actually stop (or be forced to stop) to bank the points.

There is also a hard turn cap: the game ends after 1000 total moves (each roll and each stop counts as one move). If nobody has reached 100 by then, the game is a draw and both players receive 0 utility.

## Hidden information

None. Pig is a perfect-information game. Both players see the full state at all times: both banked scores, the current turn total, and whose turn it is. The only randomness is the explicit die roll, resolved by chance nodes between decision points.

## Benchmark specifics

- Game string: `pig` (default parameters: `players=2`, `winscore=100`, `diceoutcomes=6`, `horizon=1000`, `piglet=false`).
- Move clock: 0.02 seconds per move; 5.0 seconds initialization budget.
- Evaluation: 20,000 games in the final scoring run, 2,000 in local feedback runs.
- Bots receive the full observation string (both scores, turn total, current player) and the complete action history. Seat views are exact clones of the real state.
- Utilities are zero-sum: +1 win, -1 loss, 0 draw (horizon reached with no winner). A forfeit awards the maximum utility to the opponent and the minimum to the forfeiting bot.

Sources: open_spiel/games/pig/pig.cc, open_spiel/games/pig/pig.h
