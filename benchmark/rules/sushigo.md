# Sushi Go

Rules as this benchmark plays them (engine: TabletopGames TAG `SushiGo` v4.0 with benchmark patch, settings: 2 players, 3 rounds, 10 cards per hand, 0.2 s/move, 10 s init, 400 final games). Where this differs from a printed rulebook, the engine is right.

## Goal

Score the most points over three rounds by drafting and playing sushi cards. After three rounds, pudding cards award bonus points, and the higher total wins. Equal scores are broken by pudding count; if still tied, the game is a draw.

## Setup

The deck has 108 cards: 26 Maki (8 cards with 3 icons, 12 with 2 icons, 6 with 1 icon), 14 Tempura, 14 Sashimi, 14 Dumpling, 10 Salmon Nigiri, 10 Pudding, 6 Wasabi, 5 Squid Nigiri, 5 Egg Nigiri, 4 Chopsticks. The deck is shuffled and each player is dealt 10 cards. The remaining 88 cards form a hidden draw pile used only to refill hands between rounds. Player 0 takes the first turn.

## A turn

Both players simultaneously select one card from their hand. Once both have chosen, the cards are revealed and added to each player's tableau, and any immediate scoring effects resolve. Hands then rotate: in a 2-player game the two hands simply swap. This repeats until all cards are played (10 turns per round). A player who has previously played a Chopsticks card may instead use it: they pick a card normally, then pick a second card from the remaining hand (engine bug: if it sits before the first pick, the card preceding it, or the returned Chopsticks, is played instead). The Chopsticks card returns to their hand after use.

## Ending and scoring

Card effects on reveal: Tempura scores 5 points every time a pair is completed. Sashimi scores 10 points every time a triple is completed. Dumpling scores cumulatively: 1 point for the first, then +2, +3, +4, +5 for each subsequent one (totals 1, 3, 6, 10, 15, 20...). Nigiri score base points -- Squid 3, Salmon 2, Egg 1 -- tripled if an unused Wasabi is in the tableau (the Wasabi is consumed). Wasabi and Chopsticks alone score nothing.

At round end, Maki is scored: the player with the most Maki icons gains 6 points (split evenly among ties, rounded down), and second-most gains 3 points (split among ties, only when there is no tie for most). All played cards except Pudding are discarded between rounds; Pudding stays in the tableau across all three rounds. Fresh hands of 10 are dealt from the draw pile (reshuffling the discard pile if it runs dry).

After the third round, Pudding is scored: the player with strictly more Puddings gains 6 points; if both have the same number, neither scores. The fewest-Puddings penalty of -6 applies only in games with more than 2 players, so it does not apply here. The higher total score wins; ties are broken by Pudding count, then declared a draw.

## Hidden information

Your own hand is visible only to you. The draw pile contents are hidden. Opponent hands are hidden until hands rotate: after the first rotation in a 2-player game, both players have seen every card in circulation, so the opponent's hand becomes fully known. All played tableau cards and the discard pile are visible to both players. In seat views, unknown hands are redeterminised on each copy.

## Benchmark specifics

The engine is the TAG Java implementation run through the benchmark's JPype adapter with `competitionMode` enabled. Actions are simultaneous: each player submits a card choice per turn and the engine resolves once both are in. Action keys are `sg:choose:<CardType>` with `+chop` suffix when Chopsticks is used. Time limits: 0.2 s per move, 10 s initialisation. The structured observation exposes: per-player score, hand size, tableau cards, draw pile size; your own hand; opponent hand only when known (otherwise a `hand_sample` determinisation). Sushigo is approved for the out-of-process bot path.

Sources: TabletopGames/src/main/java/games/sushigo/SGForwardModel.java, TabletopGames/src/main/java/games/sushigo/SGGameState.java, TabletopGames/src/main/java/games/sushigo/SGParameters.java, TabletopGames/src/main/java/games/sushigo/cards/SGCard.java, TabletopGames/src/main/java/games/sushigo/actions/ChooseCard.java, benchmark/tag_games/__init__.py, benchmark/tag_games/observations.py, benchmark/tag_games/core.py, benchmark/tag_games/engine.patch, benchmark/config.toml, benchmark/harness/games/tag_adapter.py
