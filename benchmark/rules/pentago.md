# Pentago

Rules as this benchmark plays them (engine: OpenSpiel 2.0.2, settings: `pentago`). Where this differs from a printed rulebook, the engine is right.

## Goal

Be the first to have five of your marbles in an unbroken straight line — horizontal, vertical, or diagonal. The engine checks all 32 five-cell lines on the 6x6 board: 12 horizontal (two per row), 12 vertical (two per column), and 8 diagonal (the four length-5 diagonals in each direction).

## Setup

A 6x6 board of 36 cells, divided into four 3x3 quadrants: top-left, top-right, bottom-right, bottom-left. The board starts empty. Player 1 (White, `O` in the ASCII display) moves first, player 2 (Black, `@`) second. There is no pie or swap rule; the engine does not implement one. Cells are named by column letter a-f and row number 1-6.

## A turn

A turn is one action with two mandatory parts, applied in this order:

1. Place one marble on any empty cell.
2. Rotate one of the four quadrants by 90 degrees, clockwise or counter-clockwise.

The rotation is compulsory — there is no place-without-rotating move. All 288 legal opening actions are place-plus-rotate pairs (36 empty cells x 8 rotations), and the action id is `((row * 6) + col) * 8 + rotation`. The rotation turns the whole quadrant, including the marble just placed, so a marble can be carried away from the cell it was put on. Action strings append a rotation letter to the cell name, verified by running the engine: `s`/`t` rotate the top-left quadrant counter-clockwise/clockwise, `u`/`v` the top-right, `w`/`x` the bottom-right, `y`/`z` the bottom-left. For example `c4t` places at c4 and rotates the top-left quadrant clockwise.

## Ending and scoring

After the placement and the rotation, the engine checks every line for both players (all cases verified by running the engine):

- If the mover completes a five-in-a-row, the mover wins — even when the rotation, not the placement, completed the line.
- If the mover's rotation completes the opponent's line, the opponent wins (the mover receives -1).
- If a single move completes lines for both players simultaneously, the game is a draw (returns [0, 0]).
- If all 36 cells fill with no line, the game is a draw.

Returns are +1 for a win, -1 for a loss, 0 for a draw (zero-sum, awarded at the terminal state only). The engine's maximum game length is 36 moves.

## Hidden information

None. Pentago is perfect information: your seat view is an exact clone of the true state, and each observation includes the full board string, the complete action history, all legal action ids, and their names. The observation tensor has shape [3, 6, 6] from the acting player's perspective: plane 0 marks your marbles, plane 1 the opponent's, plane 2 the empty cells.

## Benchmark specifics

- Move clock: 0.2 s wall-clock per move; a slower decision forfeits that game as a timeout, and the call is hard-killed at 2 s. Bot construction gets 5 s, with a fresh Bot built for every game.
- Returning an action id not in `legal_actions` also forfeits the game.
- The harness plays until the engine declares the state terminal, with no separate turn cap beyond the engine's 36-move maximum.
- Scoring matches run 200 games (final evaluation) or 40 (local feedback); seats alternate each game, so every bot plays both White (moving first) and Black. League points are win 1, draw 0.5, loss 0, with mean return as a secondary metric. The baseline MCTS gets 3600 simulations per move (5x that for the stronger baseline).
- Bots run in a sandboxed process with a 1 GiB memory cap.

Sources: open_spiel/games/pentago/pentago.cc, open_spiel/games/pentago/pentago.h
