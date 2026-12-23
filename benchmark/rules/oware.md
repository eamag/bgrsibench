# Oware

Rules as this benchmark plays them (engine: OpenSpiel 2.0.2, settings: `oware`). Where this differs from a printed rulebook, the engine is right.

## Goal

Capture more seeds than your opponent. The game is zero-sum: the engine returns +1 for a win, -1 for a loss, 0 for a draw.

## Setup

Two players, 0 and 1, each own a row of six houses (player 0: houses 0-5, player 1: houses 6-11), and every house starts with four seeds: 48 seeds in total. Player 0 moves first. House indices run in sowing order counterclockwise around the board, so sowing always proceeds to the next higher index, wrapping from house 11 back to house 0; sowing from your own row therefore crosses into the opponent's row. A move is an action id 0-5 naming one house in your own row (action names are A-F for player 0, a-f for player 1).

## A turn

Choose one of your non-empty houses and sow its seeds one at a time counterclockwise, skipping the house you drew from (a house never receives its own seeds). If the last seed lands in the opponent's row, you capture: starting at that house and moving backwards against the sowing direction, take every consecutive house holding exactly two or three seeds, stopping at the first house that does not. Captured seeds go to your score pile and never re-enter play.

Grand slam: if that capture would take every seed in the opponent's row (all houses from the row's start up to the last-seed house hold two or three seeds, and all houses beyond the last-seed house are empty), no capture happens at all. The move is legal but scores nothing.

Feeding: if the opponent's row is empty, you may only play a house that sows at least one seed into it. The engine's exact test is that the chosen house holds more seeds than there are houses after it in your own row. If no such move exists, you have no legal move and the game ends.

## Ending and scoring

The game ends when any of these occurs after a move: a player's score exceeds half the seeds (more than 24 of 48); the exact position — player to move, both scores, all twelve houses — repeats one seen since the last capture or since the start (any capture resets this memory); or the player to move has no legal move. On repetition or with no legal move, the seeds still on the board are collected by the owner of each row. A score above 24 ends the game without that step (in random play the board is then already empty). The higher score wins; 24-24 is a draw. This was verified over 2,500 random engine games: no terminal position ever left seeds uncollected.

## Hidden information

None. Oware is perfect-information and deterministic. The seat view handed to a bot is a full clone of the state; the observation string lists the player to move, both scores and all twelve houses, and the action history records every move.

## Benchmark specifics

Game string `oware` with default parameters (six houses per player, four seeds per house). Each decision gets 0.2 s wall clock (slower is a timeout; the call is killed at 2 s) and each game 5.0 s of bot init; a fresh bot is constructed per game. Scoring is win 1 / draw 0.5 / loss 0; a crash, timeout or illegal action loses that game. There are no chance events for the referee to resolve. There is no harness turn cap — games run until the engine ends them (the engine itself asserts a game stays under 1000 plies). Evaluation matches run 200 games (40 in local feedback runs).

Sources: open_spiel/games/oware/oware.cc, open_spiel/games/oware/oware.h, open_spiel/games/oware/oware_board.h, open_spiel/games/oware/oware_test.cc, open_spiel/integration_tests/playthroughs/oware.txt
