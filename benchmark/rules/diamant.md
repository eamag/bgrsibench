# Diamant

Rules as this benchmark plays them (engine: TabletopGames TAG `Diamant` v4.0 with benchmark patch, settings: 2 players, 0.2 s/move, 10 s init, 900 final games, 5 caves, relic variant on). Where this differs from a printed rulebook, the engine is right.

## Goal

Collect the most gems in your treasure chest across five caves. Gems held "in hand" are at risk; only gems banked in your chest count toward your final score. After the fifth cave ends, the player with the higher chest total wins; equal totals are a draw.

## Setup

The deck has 35 cards: 15 treasure cards (values 1, 2, 3, 4, 5, 7, 9, 10, 11, 12, 13, 14, 15, 16, 17), 15 hazard cards (3 each of five types: Scorpions, Snakes, PoisonGas, Explosions, Rockfalls), and 5 relic cards (values 5, 7, 8, 10, 12). The relic variant is active: before each cave, one relic is drawn from the relic deck and shuffled into the main deck. The main deck is shuffled and the first card is drawn to start the path. Both players begin in the cave with empty hands and empty chests.

## A turn

Each round, both players simultaneously choose **continue** (stay in the cave) or **exit** (leave with your loot). A player already out of the cave can only play the no-op **out** action. Once both have chosen, the engine resolves:

- If all players still in the cave chose exit, the cave ends: path gems are split among the exiting players, hands are banked to chests, and a new cave begins (new relic added, path reshuffled into the main deck).
- If some exit and some continue, the exiting players split the path gems (per-card integer division, remainder stays on the path), bank their hands, and leave. If exactly one player exits, they also collect all relic cards currently on the path. Play continues with the remaining player(s) and a new card is drawn.
- If all continue, a new card is drawn and added to the path.

When a **treasure** card is drawn, its gem value is split evenly among all players currently in the cave (floor division); each gets that many gems in hand, and the remainder is placed on the path as a bonus for the next player(s) to exit.

When a **hazard** card is drawn and it is the second of its type on the path, the cave collapses: all players still in the cave lose all gems in hand, all gems on the path are discarded, and a new cave begins.

## Ending and scoring

After five caves, the game ends. Each player's score is the total gems in their treasure chest. Higher score wins (TAG returns +1/-1/0 for win/loss/draw). Gems remaining in hand when the fifth cave ends are lost.

## Hidden information

The order of cards in the main deck is hidden and resampled in each seat view. The opponent's chosen action for the current round is hidden until both players have committed. Deck sizes, the path, hazards on the path, gems on the path, and both players' hand/chest totals are public.

## Benchmark specifics

The engine is the TAG (TabletopGames) Java implementation run through the benchmark's JPype adapter with `competitionMode` enabled. Actions are simultaneous: each player submits an action each round, and the engine resolves once both are in. Action keys are `dia:continue`, `dia:exit`, `dia:out`. The relic variant is on by default (one relic enters the main deck each cave; a sole exiting player claims all relics on the path). Time limits: 0.2 s per move, 10 s initialisation (includes JVM startup). The structured observation exposes: per-player score, gems in hand, chest total, in-cave status; main/relic/discard deck sizes; path cards; hazards on path; total gems on path; players in cave.

Sources: TabletopGames/src/main/java/games/diamant/DiamantForwardModel.java, TabletopGames/src/main/java/games/diamant/DiamantGameState.java, TabletopGames/src/main/java/games/diamant/DiamantParameters.java, TabletopGames/src/main/java/games/diamant/cards/DiamantCard.java, benchmark/tag_games/__init__.py, benchmark/tag_games/observations.py, benchmark/tag_games/engine.patch, benchmark/config.toml
