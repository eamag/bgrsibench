# Backgammon

Rules as this benchmark plays them (engine: OpenSpiel 2.0.2, settings: `backgammon`). Where this differs from a printed rulebook, the engine is right.

## Goal

Be the first to bear off all 15 of your checkers. The game is zero-sum: the winner gets +1 and the loser -1. There is no doubling cube and no match play — each game is a single independent contest. If neither player finishes within the turn cap, the game is a draw (0, 0).

## Setup

Each player has 15 checkers on a board of 24 points. Player 0 (X) moves from point 0 toward point 23, with home board points 18-23. Player 1 (O) moves from point 23 toward point 0, with home board points 0-5. The starting position is standard: each player has 2 checkers on their 24-point, 5 on their 13-point, 3 on their 8-point, and 5 on their 6-point (in each player's own 1-24 numbering, where 24 is furthest from home). A chance node first rolls to determine who starts: 30 equally likely non-double outcomes, with even action ids giving X the first turn and odd ids giving O the first turn. The starting player also uses that roll for their first move.

## A turn

A turn begins with a chance node rolling two dice: 36 equally likely ordered outcomes. The rolling player then chooses one action that encodes up to two checker moves, one per die. Checkers move the number of points shown on a die toward the player's home board. A point with two or more enemy checkers is blocked; a point with exactly one enemy checker (a blot) can be landed on, sending that checker to the bar. Checkers on the bar must re-enter (in the opponent's home board) before any other move. Both dice must be played if legally possible; if only one can be played, the larger must be chosen; if neither can be played, the turn is passed. Doubles (e.g. 3-3) grant four moves instead of two, played as two successive actions with the same dice. Bearing off is only allowed when all 15 checkers are in the home board; a die can bear off a checker from the exact corresponding point, or from the furthest occupied point when the die exceeds the distance.

Action ids range from 0 to 1351, encoding the two checker moves as base-26 digits (0-23 for points, 24 for bar, 25 for pass) plus a flag for which die moves first. `action_names` renders moves in standard notation like `24/23 24/22` or `6/5/4`, with `*` marking hits.

## Ending and scoring

The game ends when one player bears off all 15 checkers. The winner receives +1 and the loser -1 (the default `winloss_scoring`; gammons and backgammons are not scored). If 500 player turns elapse without a winner (`max_player_turns=500`), the game ends as a draw with returns (0, 0). The harness plays until the engine declares the state terminal.

## Hidden information

None. Backgammon is classified as perfect information in OpenSpiel: once the dice are rolled, both players see the full state. Your seat view is an exact clone of the true state, and each observation includes the full board string, the complete action history, all legal action ids, and their readable names. The observation tensor has shape [200], encoding both players' checker counts per point, bar counts, borne-off counts, whose turn it is, and the current dice values.

## Benchmark specifics

- Move clock: 0.1 s wall-clock per decision. A slower decision forfeits that game as a timeout; the call is hard-killed at 2 s. Bot construction gets 5 s, with a fresh Bot built for every game.
- Returning an action id not in `legal_actions` also forfeits the game.
- Scoring matches run 400 games (final evaluation) or 60 (local feedback); seats alternate each game. The baseline MCTS gets 40 simulations per move (5x that for the stronger baseline).
- Bots run in a sandboxed process with a 1 GiB memory cap.

Sources: open_spiel/games/backgammon/backgammon.cc, open_spiel/games/backgammon/backgammon.h
