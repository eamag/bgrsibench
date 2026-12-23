# Breakthrough

Rules as this benchmark plays them (engine: OpenSpiel 2.0.2, settings: `breakthrough`). Where this differs from a printed rulebook, the engine is right.

## Goal

Be the first to move a piece onto the opponent's back row, or capture all enemy pieces. The game is zero-sum with no draws: the winner gets +1 and the loser -1.

## Setup

An 8x8 board. Player 0 (Black, `b`) moves first and starts with 16 pieces filling the two rows nearest the top edge (row labels 7 and 8 in the engine's display). Player 1 (White, `w`) starts with 16 pieces filling the two rows nearest the bottom edge (row labels 1 and 2). The engine prints the board with row labels 8 (top) down to 1 (bottom) and column labels a-h. Black moves toward increasing row indices (downward in the display, toward label 1); White moves toward decreasing row indices (upward, toward label 8).

## A turn

Move one of your pieces one step forward: straight ahead, diagonally forward-left, or diagonally forward-right. A step to an empty cell is a regular move. A diagonal step onto an enemy piece captures it — captures are only allowed diagonally, never straight ahead. You cannot move backward or sideways. Black moves first, then players alternate. The initial position offers 22 legal moves for Black.

Action ids encode (from-row, from-column, direction, capture-flag) in mixed base, giving 768 distinct ids (8 x 8 x 6 x 2). `action_names` renders each as a from-to string like `a7a6` for a straight move or `a7b6*` for a diagonal capture, using the printed row labels where 1 is the bottom row.

## Ending and scoring

The game ends immediately when a piece reaches the opponent's back row: Black wins by moving any piece to row index 7 (display label 1, White's back row), and White wins by reaching row index 0 (display label 8, Black's back row). The game also ends when one player has no pieces left — all 16 captured. In either case the winner receives +1 and the loser -1. The engine's maximum game length is 209 moves. The harness plays until the engine declares the state terminal, with no separate turn cap.

## Hidden information

None. Breakthrough is perfect information and deterministic (no chance nodes): your seat view is an exact clone of the true state, and each observation includes the full board string, the complete action history, all legal action ids, and their readable names. The observation tensor has shape [3, 8, 8]: plane 0 marks Black pieces, plane 1 marks White pieces, plane 2 marks empty cells.

## Benchmark specifics

- Move clock: 0.2 s wall-clock per move. A slower decision forfeits that game as a timeout; the call is hard-killed at 2 s. Bot construction gets 5 s, with a fresh Bot built for every game.
- Returning an action id not in `legal_actions` also forfeits the game.
- Scoring matches run 100 games (final evaluation) or 20 (local feedback); seats alternate each game, so every bot plays both Black (moving first) and White.
- Bots run in a sandboxed process with a 1 GiB memory cap.

Sources: open_spiel/games/breakthrough/breakthrough.cc, open_spiel/games/breakthrough/breakthrough.h
