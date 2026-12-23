# EinStein würfelt nicht!

Rules as this benchmark plays them (engine: OpenSpiel 2.0.2, settings: `einstein_wurfelt_nicht`). Where this differs from a printed rulebook, the engine is right.

## Goal

Move one of your cubes onto the opponent's home corner, or eliminate all six of the opponent's cubes. After every move the engine checks: Black (player 0) wins if Black just moved a cube onto the bottom-right corner square (4,4) or White has no cubes left; White (player 1) wins if White just moved a cube onto the top-left corner (0,0) or Black has no cubes left. Only the mover's own arrival at the corner counts — cubes already sitting on a corner do nothing. There are no draws: every terminal position has a winner.

## Setup

A 5x5 board, rows 0-4 top to bottom, columns 0-4 left to right. Each player has six cubes valued 1 to 6. Setup is chance, resolved by the referee, not chosen by the players: first Black's cubes are placed on the six upper-left triangle squares (row + column <= 2) with values 1-6 in a uniformly random order (720 equally likely permutations), then White's cubes on the six lower-right triangle squares (row + column >= 6), again a uniform random permutation. Black's home corner (0,0) and White's (4,4) therefore start occupied by their own cubes.

## A turn

Each turn has two steps. First the referee rolls a die, uniform 1-6. Then the player to move must move exactly one cube exactly one square; passing is impossible. White moves first in this engine, then turns alternate.

The die restricts which cube you may move. If one of your cubes shows exactly the rolled value, you must move that cube and no other. Otherwise you may move your highest-valued cube below the roll and your lowest-valued cube above the roll, whichever of the two exist.

Black's cubes move one square down, right, or diagonally down-right; White's cubes move one square up, left, or diagonally up-left — always toward the opponent's corner. Moving onto an occupied square captures the cube there. The engine allows capturing your own cubes: the captured cube is removed from the game and counts against its owner's remaining total, so capturing your own last cube loses the game for you. Action names look like `B3-down`, `W2-left`, `B6-diag*`; the `*` marks a capture.

## Ending and scoring

The game ends immediately on a corner arrival or when either player's cube count reaches zero (that player loses, whoever caused it). The engine returns +1 to the winner and -1 to the loser. Because every cube only ever moves toward its target corner, positions cannot cycle, so the engine needs no repetition rule; 200 random engine games all produced a winner.

## Hidden information

None. The game is perfect information: both seats see the identical full board, and the action history records every chance event — both setup permutations and every die roll — so the current roll is fully known to both players (it is also reflected in which cubes are selectable).

## Benchmark specifics

Game string `einstein_wurfelt_nicht`, no parameters. The referee samples all chance events (setup permutations, die rolls) from its seeded RNG; bots never choose them. Each decision gets 0.2 s wall clock (slower is a timeout; the call is killed at 2 s) and each game 5.0 s of bot init; a fresh bot is constructed per game. Scoring is win 1 / draw 0.5 / loss 0 (draws cannot occur here); a crash, timeout or illegal action loses that game. There is no harness turn cap; the engine's 112-ply MaxGameLength is an informational estimate, not an enforced limit. Evaluation matches run 1000 games (60 in local feedback runs).

Sources: open_spiel/games/einstein_wurfelt_nicht/einstein_wurfelt_nicht.cc, open_spiel/games/einstein_wurfelt_nicht/einstein_wurfelt_nicht.h, open_spiel/games/einstein_wurfelt_nicht/einstein_wurfelt_nicht_test.cc, open_spiel/integration_tests/playthroughs/einstein_wurfelt_nicht.txt
