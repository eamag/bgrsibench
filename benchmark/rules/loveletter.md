# Love Letter

Rules as this benchmark plays them (engine: TabletopGames TAG `LoveLetter` v4.0 with benchmark patch, settings: 2 players, 7 affection tokens to win, 3 visible reserve cards, 0.2 s/move, 10 s init, 400 final games). Where this differs from a printed rulebook, the engine is right.

## Goal

Win rounds to collect affection tokens; the first player to 7 tokens wins the match. Each round, players hold one card (two on their turn) and play one per turn to eliminate opponents or outlast the deck. The last player standing or the highest-value card when the deck runs out wins the round.

## Setup

The deck has 16 cards: 5 Guards (1), 2 Priests (2), 2 Barons (3), 2 Handmaids (4), 2 Princes (5), 1 King (6), 1 Countess (7), 1 Princess (8). Each round the deck is shuffled, one card is removed face down (hidden), and because this is a 2-player game, 3 more cards are placed face up as visible reserve cards. Each player is dealt 1 card. The starting player draws a second card. The previous round's winner starts the next round.

## A turn

On your turn you hold 2 cards. Play one (discard it face up) and resolve its effect. The next active player loses any Handmaid protection and draws one card, returning to 2 cards.

Card effects:
- **Guard (1)**: Name any card type except Guard and target another active, unprotected player. If they hold that card, they are eliminated. No valid target means no effect.
- **Priest (2)**: Target another active, unprotected player and look at their hand card. No valid target means no effect.
- **Baron (3)**: Target another active, unprotected player. The hand cards are compared (not revealed); lower value is eliminated. Equal values: nothing happens. No valid target means no effect.
- **Handmaid (4)**: You are protected from all card effects until the start of your next turn.
- **Prince (5)**: Target any active, unprotected player (including yourself). That player discards their hand card and draws a replacement. If they discard the Princess, they are eliminated. If the deck is empty, the replacement is the face-down removed card.
- **King (6)**: Target another active, unprotected player and swap hand cards. No valid target means no effect.
- **Countess (7)**: No effect alone. If you hold the Countess with either the King or Prince, you must play the Countess (the engine only offers it as a legal action).
- **Princess (8)**: Discarding the Princess through a Prince eliminates you; playing it has no effect (engine bug).

## Ending and scoring

A round ends when only one player remains active, or when the draw pile is empty after a card is played. The winner is the active player holding the highest-value card. On a tie, tied players sum their discard pile values; highest sum wins. If still tied, all tied players each gain one token. A new round begins. The match ends as soon as exactly one player has reached 7 tokens; if multiple reach the target simultaneously, play continues until one holds strictly more.

## Hidden information

Your own hand is visible only to you. The opponent's hand is hidden unless revealed by a Priest. The draw pile and the face-down removed card are hidden. The 3 reserve cards, all discard piles, protection status, affection tokens, and active status are public. In seat views, the opponent's hand and draw pile are redeterminised on each copy; the benchmark also swaps the true removed card with a random hidden slot so determinisations are uniform over unseen cards.

## Benchmark specifics

The engine is the TAG Java implementation run through the benchmark's JPype adapter with `competitionMode` enabled. Turns are sequential. Action keys are `ll:play:<CardType>` with optional `:guess:<CardType>` for Guard guesses and `:discard` suffix. Time limits: 0.2 s per move, 10 s initialisation. The structured observation exposes: per-player affection, hand size, discard cards, protected/active status; your own hand; draw and reserve sizes; opponent hand only as a `hand_sample` determinisation. Love Letter runs in-process (excluded from the out-of-process bot path due to a JVM determinism issue).

Sources: TabletopGames/src/main/java/games/loveletter/LoveLetterForwardModel.java, TabletopGames/src/main/java/games/loveletter/LoveLetterGameState.java, TabletopGames/src/main/java/games/loveletter/LoveLetterParameters.java, TabletopGames/src/main/java/games/loveletter/cards/CardType.java, TabletopGames/src/main/java/games/loveletter/actions/, benchmark/tag_games/__init__.py, benchmark/tag_games/observations.py, benchmark/tag_games/core.py, benchmark/tag_games/engine.patch, benchmark/config.toml, benchmark/harness/games/tag_adapter.py
