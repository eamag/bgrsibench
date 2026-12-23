# Clobber

Rules as this benchmark plays them (engine: OpenSpiel 2.0.2, settings: `clobber(rows=8,columns=8)`). Where this differs from a printed rulebook, the engine is right.

## Goal

Leave your opponent with no capture. Players alternate moving one of their own pieces onto an orthogonally adjacent enemy piece, which removes the enemy piece from the board. You win when, after your move, no two opposing pieces are orthogonally adjacent anywhere on the board: the player to move then has no legal move and loses, even though many pieces may still be on the board. The game is zero-sum with no draws.

## Setup

An 8x8 board filled in a checkerboard pattern. Player 0 is White (`o`) and moves first; player 1 is Black (`x`). The bottom-left corner a1 is White and colors alternate from there, so a8 is Black; each side starts with 32 pieces. The engine prints the board with row labels 8 (top) down to 1 (bottom) and column labels a-h.

## A turn

Pick one of your pieces and one orthogonally adjacent enemy piece — up, down, left, or right, never diagonally. Your piece moves onto the enemy's cell, the enemy piece is removed, and your origin cell becomes empty. Every move therefore removes exactly one piece from the board (verified: 64 pieces before a move, 63 after). A move exists whenever any of your pieces touches an enemy piece orthogonally; the initial position offers 112 legal moves.

Action ids encode (row, column, direction) in mixed base: id = (row * 8 + col) * 4 + direction, with row 0 the top row and direction 0=up, 1=right, 2=down, 3=left, giving 256 distinct ids. `action_names` renders each as a from-to string like `b8c8` (the piece on b8 captures onto c8), using the printed row labels where 1 is the bottom row.

## Ending and scoring

After each move the engine scans the whole board for any orthogonally adjacent opposing pair. A capture is symmetric — if your piece touches an enemy piece, each side could capture the other — so "no pairs remain" means neither player has a move. The player who just moved wins (+1) and the other loses (-1). The engine's maximum game length is 63 moves (at least one piece always remains). The harness plays until the engine declares the state terminal, with no separate turn cap, and scores a win as 1 and a loss as 0.

## Hidden information

None. Clobber is perfect information: your seat view is an exact clone of the true state, and each observation includes the full board string, the complete action history, all legal action ids, and their names. The observation tensor has shape [3, 8, 8] from the acting player's perspective: plane 0 marks your pieces, plane 1 the opponent's, plane 2 the empty cells.

## Benchmark specifics

- Move clock: 0.2 s wall-clock per move; a slower decision forfeits that game as a timeout, and the call is hard-killed at 2 s. Bot construction gets 5 s, with a fresh Bot built for every game.
- Returning an action id not in `legal_actions` also forfeits the game.
- Scoring matches run 500 games (final evaluation) or 40 (local feedback); seats alternate each game, so every bot plays both White (moving first) and Black. The baseline MCTS gets 1100 simulations per move (5x that for the stronger baseline).
- Bots run in a sandboxed process with a 1 GiB memory cap.

Sources: open_spiel/games/clobber/clobber.cc, open_spiel/games/clobber/clobber.h
