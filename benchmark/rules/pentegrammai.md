# PenteGrammai

Rules as this benchmark plays them (engine: TabletopGames v4.0 + benchmark/tag_games/engine.patch, settings: 2 players, move_time_s=0.07, init_time_s=10.0, games_final=150, perfect information). Where this differs from a printed rulebook, the engine is right.

## Goal

Race all five of your pieces around a circular track of ten points to your goal point. Player 0's goal is point 7; player 1's goal is point 2. The first player to have all five pieces on their goal point wins.

## Setup

The board is a circle of 10 points numbered 0 through 9. Points 2 and 7 are sacred. Player 0 places five pieces on points 0, 1, 2, 3, 4. Player 1 places five pieces on points 5, 6, 7, 8, 9. A single six-sided die is rolled to determine the first player's move.

## A turn

On your turn you must move exactly one of your pieces clockwise (toward increasing point numbers, wrapping from 9 back to 0) by exactly the number of points shown on the die. The die is re-rolled after every individual turn, so each player gets a fresh roll.

A move from point `from` to point `to = (from + die) mod 10` is legal only if the destination can accept your piece. The placement rule in this configuration is: sacred points (2 and 7) accept any number of pieces from either player; every other point accepts a piece only if it is completely empty (no pieces of either colour). This means you cannot stack your own pieces on ordinary points, and you cannot land on a point occupied by an opponent's piece unless it is sacred.

If you have at least one legal move, you must take one; passing is only allowed when no legal move exists. In particular, if your only legal moves all start from your goal point, you must move one of those pieces off the goal (the "must move from sacred line" rule is active). There is no capture or blot rule in this configuration, and pieces never leave the board once placed.

## Ending and scoring

The game ends immediately after any move that leaves a player with all five pieces on their goal point; that player wins. The game also ends when 500 rounds have been completed (a round is one turn by each player). At the round limit the player with more pieces on their goal point wins; equal counts are a draw. A player's score at any time is simply the number of their pieces currently on their goal point.

## Hidden information

None. This is a perfect-information game: the full board state, both players' piece positions, and the current die value are visible to both players in every seat view.

## Benchmark specifics

Two players. Each bot has 0.07 seconds per move and 10 seconds for initialisation. 150 games are played in the final evaluation. PenteGrammai is one of the TAG games whose seat views round-trip across JVMs, so bots may run in separate sandboxed processes when that path is enabled.

Sources: src/main/java/games/pentegrammai/PenteGameState.java, src/main/java/games/pentegrammai/PenteForwardModel.java, src/main/java/games/pentegrammai/PenteParameters.java, src/main/java/games/pentegrammai/PenteMoveAction.java, src/main/java/core/StandardForwardModel.java
