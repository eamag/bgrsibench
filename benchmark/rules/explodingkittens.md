# Exploding Kittens

Rules as this benchmark plays them (engine: TabletopGames TAG `ExplodingKittens` v4.0 with benchmark engine.patch, settings: 2 players, default parameters, 0.2 s/move, 10 s init, 400 final games). Where this differs from a printed rulebook, the engine is right.

## Goal

Be the last player alive. Drawing an Exploding Kitten without a Defuse eliminates you; with two players the survivor wins the moment the other is eliminated.

## Setup

With 2 players the game uses 53 cards: 4 Attack, 4 Skip, 4 Favor, 4 Shuffle, 5 See-the-Future, 5 Nope, 4 each of five cat cards (Taco, Melon, Beard, Rainbow, Furry), 6 Defuse and 1 Exploding Kitten (always one fewer than the player count). Each player receives one Defuse plus 7 random cards dealt from the action cards only — kittens and spare Defuses are added to the deck afterwards, so opening hands contain exactly one Defuse and no kittens. The remaining 4 Defuses and the kitten go into the 37-card draw pile, which is then shuffled. Player 0 starts.

## A turn

The engine allows exactly one action per turn, then you draw one card, then the turn passes — unlike the printed game, you cannot play several cards in one turn. Your action is either Pass (draw only) or playing one card:

- Attack: you draw nothing; the target takes two turns back to back (each with its own action and draw). Attacking while you still have extra turns transfers them (the target gets 2 plus your remaining turn count).
- Skip: you end one turn without drawing; if you have further turns pending, you still take them.
- Favor: the target chooses one of their card types and gives you one card of that type (they must hold at least one card).
- Shuffle: shuffles the draw pile.
- See the Future: you privately see the top 3 cards of the draw pile (fewer if the deck is smaller).
- Cat cards: play a pair of the same cat to steal a random card from the target's hand; a single cat cannot be played.
- Defuse and Exploding Kitten are never playable; Nope is only an interrupt (below).

Every card play is nopeable: before its effect resolves, each other player holding a Nope is asked in turn order whether to play it. Each Nope counters the previous card, and a Nope can itself be noped — the original player may nope a Nope aimed at their card, but cannot nope their own card directly. When the chain ends, an even number of Nopes lets the original effect happen; an odd number counters it. All played cards, including Nopes, go to the discard pile. Your turn still ends with your draw whether or not your card was countered — unless a Skip or Attack resolved, which skip the draw.

End-of-turn draw: drawing an Exploding Kitten while holding a Defuse discards the Defuse and lets you secretly reinsert the kitten anywhere in the draw pile, from top to bottom (only you learn the position); that turn's end-of-turn draw is skipped. Drawing a kitten with no Defuse eliminates you immediately.

## Ending and scoring

Elimination is the only ending: the last surviving player wins and eliminated players lose. With 2 players the game ends the instant someone is eliminated, so draws are impossible (30/30 random test games were decisive). TAG returns +1/-1; the game is registered without score margins (has_scores = false).

## Hidden information

Opponent hands and the draw pile order are hidden; bot seat views redetermine them. See-the-Future reveals the top 3 cards to you alone, and a reinserted kitten stays visible only to the player who placed it. The discard pile, cards in play during a Nope chain, hand sizes, and draw/discard counts are public.

## Benchmark specifics

Two players, default parameters (7 cards dealt each; the nopeOwnCards parameter exists but is never read by the forward model, so it has no effect). 0.2 s per move, 10 s init; 400 final / 60 local games. No move cap: games run until terminal, and a bot timeout or error is a forfeit. competitionMode is on and each bot receives a determinised seat copy. Action keys: ek:play:<CardType>[:target<N>], ek:pass, ek:placekitten:<index>, ek:givecard:<card>:<giver>-><recipient>. The structured observation exposes your hand, both hand sizes, draw and discard pile sizes, and the cards currently in play.

Sources: TabletopGames/src/main/java/games/explodingkittens/ExplodingKittensForwardModel.java, TabletopGames/src/main/java/games/explodingkittens/ExplodingKittensGameState.java, TabletopGames/src/main/java/games/explodingkittens/ExplodingKittensParameters.java, TabletopGames/src/main/java/games/explodingkittens/cards/ExplodingKittensCard.java, TabletopGames/src/main/java/games/explodingkittens/actions/, benchmark/tag_games/__init__.py, benchmark/tag_games/observations.py, benchmark/harness/games/tag_adapter.py, benchmark/config.toml, benchmark/tag_games/engine.patch
