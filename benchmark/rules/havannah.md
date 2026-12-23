# Havannah

Rules as this benchmark plays them (engine: OpenSpiel 2.0.2, settings: `havannah(board_size=6)`). Where this differs from a printed rulebook, the engine is right.

## Goal

Be the first to complete one of three winning structures with a single connected group of your own stones: a ring (a closed loop of stones encircling at least one board cell), a bridge (a group touching two of the six corner cells), or a fork (a group touching three of the six board edges). "Connected" means edge-adjacent; each cell has up to six neighbors.

## Setup

A hexagonal board of side length 6: 91 playable cells laid out in 11 rows. Rows are numbered 1-11 and columns lettered a-k, so a cell is named like `a1` or `k11`; this is also the action string. The board starts empty. Player 1 (White, `O` in the ASCII display) moves first, player 2 (Black, `@`) second. There is no swap rule: the engine's `swap` parameter defaults to false and the benchmark game string does not set it (verified by running: after the opening move the second player has exactly 90 legal replies, and replaying the first stone's cell is not among them).

## A turn

Place one stone on any empty cell. Stones never move and are never removed, and there is no other action, so a turn is exactly one placement. The opening position offers 91 legal actions; the action id of a cell is `x + 11 * y` with x the column index (a=0) and y the row index (row 1 = 0).

## Ending and scoring

After every placement the engine examines the placed stone's connected group and declares an immediate win for the mover if any of these holds (all verified by running the engine):

- Fork: the group touches three or more of the six edges. Edge cells are the non-corner cells along a side; the six corner cells count only as corners, never as edges.
- Bridge: the group touches two or more corner cells.
- Ring: the group contains a closed loop that encircles at least one cell. A loop of six stones around a single cell wins, even when the enclosed cell holds an opponent stone; a small four-stone cycle that encloses no cell does not win.

If all 91 cells fill with no winner, the game is a draw. Returns are +1 for a win, -1 for a loss, 0 for a draw (zero-sum, awarded at the terminal state only). The engine's maximum game length is 91 moves.

## Hidden information

None. Havannah is perfect information: your seat view is an exact clone of the true state, and each observation includes the full board string, the complete action history, all legal action ids, and their names. The observation tensor has shape [3, 11, 11] from the acting player's perspective: plane 0 marks your stones, plane 1 the opponent's, plane 2 the empty cells.

## Benchmark specifics

- Move clock: 0.2 s wall-clock per move; a slower decision forfeits that game as a timeout, and the call is hard-killed at 2 s. Bot construction gets 5 s, with a fresh Bot built for every game.
- Returning an action id not in `legal_actions` also forfeits the game.
- The harness plays until the engine declares the state terminal, with no separate turn cap beyond the engine's 91-move maximum.
- Scoring matches run 200 games (final evaluation) or 40 (local feedback); seats alternate each game, so every bot plays both White (moving first) and Black. League points are win 1, draw 0.5, loss 0, with mean return as a secondary metric. The baseline MCTS gets 1700 simulations per move (5x that for the stronger baseline).
- Bots run in a sandboxed process with a 1 GiB memory cap.

Sources: open_spiel/games/havannah/havannah.cc, open_spiel/games/havannah/havannah.h
