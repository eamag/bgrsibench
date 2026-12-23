# Can't Stop

Rules as this benchmark plays them (engine: OpenSpiel port `tag_cant_stop`, settings: 2 players, 0.2 s/move, 5 s init, 400 final games, 10,000-decision draw horizon). Where this differs from a printed rulebook, the engine is right.

## Goal

Be the first to complete three columns. Each of the eleven columns (labelled 2 through 12) has a fixed height: columns 2 and 12 need 2 steps, 3 and 11 need 4, 4 and 10 need 6, 5 and 9 need 8, 6 and 8 need 10, and 7 needs 12. When your marker reaches the top of a column during a bank, that column is completed, closed to both players, and you score one point. Three points wins.

## Setup

Both players start with all markers at position 0 on every column. Player 0 moves first. There are no hidden components; the entire state is public.

## A turn

On your turn you face a choice: **pass** or **roll**.

- **Pass** ends your turn. Any temporary markers you placed this turn become permanent (banked) at their current positions. If a temporary marker sits exactly at a column's height, that column is completed and closed. Passing with no temporary markers (an "empty pass") is legal and simply yields the turn.
- **Roll** throws four six-sided dice (1,296 equally likely ordered outcomes). You must then allocate the dice: the four faces form three possible pairings, each giving two sums in 2..12. For each pairing, if both target columns can advance (not closed, within height, and you have enough of your three temporary markers free), that pair move is legal. If a pairing is illegal, each of its two columns may still be offered as a single-column move. You pick one legal allocation: two different columns advance one step each, a double advances one column two steps, and a single advances one step. Then you are back at the pass-or-roll decision.

If no allocation is legal after a roll, the only available action is **bust**: all temporary markers are removed and your turn ends with nothing banked.

You have three temporary markers per turn. A column that already has your temporary marker does not consume a new one when advanced again.

## Ending and scoring

The game ends the moment a player banks their third completed column; that player wins (returns +1/-1). If 10,000 player decisions are reached without a winner, the game is a draw (returns 0/0). Once a column is closed, neither player can advance on it further. Each player tracks their own banked positions independently; only the player who completes a column scores it.

## Hidden information

None. The game is perfect-information: both players see all banked markers, temporary markers, closed flags, and the current dice.

## Benchmark specifics

The engine is a C++ OpenSpiel port of the TAG `CantStop` game. Action IDs are fixed: 0=pass, 1=roll, 2=bust, 3-13=single-column allocations (columns 2-12), 14-79=unordered column-pair allocations. Chance nodes after each roll expose all 1,296 dice outcomes explicitly; the benchmark seat-view API resolves them internally. The 50-float observation tensor concatenates: player 0 banked positions (11), player 1 banked positions (11), temporary markers (11), closed flags (11), four dice faces, current turn, and phase. Unlike the printed game, an empty pass is legal, a forced bust is an explicit action, and single-column moves from a failed pairing are offered even when a different pairing is legal. A 10,000-decision draw horizon is an OpenSpiel addition. Time limits: 0.2 s per move, 5 s initialisation.

Sources: benchmark/openspiel_ports/cant_stop/cant_stop.cc, benchmark/openspiel_ports/cant_stop/README.md, benchmark/harness/config.py, benchmark/config.toml
