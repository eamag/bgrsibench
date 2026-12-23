# Dominion

Rules as this benchmark plays them (engine: TabletopGames v4.0 + benchmark/tag_games/engine.patch, settings: 2 players, move_time_s=0.2, init_time_s=10.0, games_final=200, imperfect information, competitionMode=true). Where this differs from a printed rulebook, the engine is right.

## Goal

Build the highest-scoring deck by buying cards from the supply over many turns. Your score is the sum of victory points on all cards you own (in hand, draw pile, discard pile, and played tableau). Estate is worth 1, Duchy 3, Province 6, Curse -1.

## Setup

Each player starts with a deck of 7 Copper and 3 Estate (10 cards), shuffled, and draws 5. The supply has 16 piles: the ten kingdom cards Cellar, Market, Merchant, Militia, Mine, Moat, Remodel, Smithy, Village, Workshop (10 copies each), plus Copper (32), Silver (40), Gold (30), Estate (8), Duchy (8), Province (8). There are no Curse cards in this configuration because Witch is not in the kingdom set. Both players start at 3 victory points from their three Estates.

## A turn

A turn has two phases. In the **Play phase** you start with 1 action. You may play any action card from your hand; each play costs 1 action and moves the card to your tableau. Cards grant +actions, +draws, +buys, or +money as printed on them. When you have no actions left or choose End Phase, you move to the **Buy phase**. Here your available money equals the total treasure value of cards in your hand (Copper 1, Silver 2, Gold 3) plus any +money effects, minus what you have already spent. Treasure cards are never "played"; their value is counted automatically from your hand. You start with 1 buy and may purchase any supply card whose cost is at most your remaining money; bought cards go to your discard pile. When you have no buys left or choose End Phase, your turn ends: your hand and tableau are discarded, and you draw 5 new cards (shuffling your discard pile into your draw pile when it runs empty).

Kingdom card effects in this engine:

- **Cellar** (cost 2): +1 action. Then discard any number of cards from hand, drawing one replacement per discard.
- **Market** (cost 5): +1 action, +1 card, +1 buy, +1 money.
- **Merchant** (cost 3): +1 action, +1 card. If you have a Silver in hand when you enter the Buy phase this turn, gain +1 money.
- **Militia** (cost 4): +2 money. Each opponent discards down to 3 cards in hand; a revealed Moat prevents this.
- **Mine** (cost 5): Trash a treasure from your hand, then gain a treasure costing up to 3 more than the trashed card, putting it into your hand.
- **Moat** (cost 2): +2 cards. Reaction: when an opponent plays an attack, you may reveal Moat from your hand to be unaffected.
- **Remodel** (cost 4): Trash a card from your hand, then gain a card costing up to 2 more than the trashed card.
- **Smithy** (cost 4): +3 cards.
- **Village** (cost 3): +2 actions, +1 card.
- **Workshop** (cost 3): Gain a card costing up to 4.

## Ending and scoring

The game ends immediately when the Province pile is empty or when 3 or more supply piles are empty (checked after every action). Engine bug: the game also ends immediately if any player's hand is empty after an action resolves (for example, Workshop played as your last card). Final scores are each player's total victory points across all their cards. The player with the higher score wins. There is no tie-break: equal scores are a draw.

## Hidden information

Each player's hand and draw pile are hidden from the opponent (the engine redeterminises them in seat views). Discard piles, tableaux, the trash, and all supply pile counts are public. Because this is an imperfect-information game, the benchmark sets competitionMode, which strips action history from seat views.

## Benchmark specifics

Two players. Each bot has 0.2 seconds per move and 10 seconds for initialisation. 200 games are played in the final evaluation. Dominion is excluded from the out-of-process bot path because the engine's HashMap iteration order for card counts is JVM-identity-dependent, so seat views do not round-trip across JVMs; bots run in-process with the referee.

Sources: src/main/java/games/dominion/DominionParameters.java, src/main/java/games/dominion/DominionForwardModel.java, src/main/java/games/dominion/DominionGameState.java, src/main/java/games/dominion/cards/CardType.java, src/main/java/games/dominion/cards/DominionCard.java, src/main/java/games/dominion/actions/, src/main/java/core/AbstractForwardModel.java, src/main/java/core/StandardForwardModel.java
