# Gin Rummy

Rules as this benchmark plays them (engine: OpenSpiel 2.0.2, settings: `gin_rummy`). Where this differs from a printed rulebook, the engine is right.

## Goal

Play a single hand of gin rummy and score more points than your opponent. Points come from knocking with less deadwood than your opponent, with bonuses for gin and for undercutting. This engine plays one hand only, not a multi-hand match to a target score.

## Setup

A standard 52-card deck (4 suits, 13 ranks). Card values for deadwood: ace = 1, number cards = face value, jack/queen/king = 10. Each player is dealt 10 cards. One card is turned face up as the upcard; the remaining 31 cards form the stock. Player 0 always acts first.

A meld is either a set (3 or 4 cards of the same rank) or a run (3 or more consecutive cards of the same suit). Deadwood is the total value of cards not in any meld, minimized over all valid meld arrangements.

## A turn

**First upcard phase.** Player 0 may take the upcard into their hand or pass. If player 0 passes, player 1 may take it or pass. If both pass, the upcard is buried in the discard pile and player 0 draws from the stock. Whoever takes the upcard (or draws stock) then discards one card face up, ending their turn.

**Normal turns.** The active player draws either the upcard (the top discard) or the top card of the stock, then discards one card face up as the new upcard. If your deadwood (with 11 cards, best 10) is at or below the knock card, you may knock instead of discarding.

**Knocking.** The knocker discards one card face down, then lays out their melds one at a time. Any cards not laid into melds count at full value as deadwood, which must be at or below the knock card. If the knocker's deadwood is zero, that is gin.

**Layoffs.** After a non-gin knock, the defender may lay off individual cards onto the knocker's melds (extending runs at either end, adding to sets), then lay out their own melds. Cards not laid off or melded count as the defender's deadwood. On a gin hand the defender gets no layoff phase.

## Ending and scoring

The hand ends when a player knocks, or in one of three draw situations: both players pass at the wall (stock down to 2 cards), the same card is discarded as upcard twice in a row by alternating players, or 50 upcard draws have occurred. In all draw cases both players score 0.

On a knock, the knocker scores the defender's deadwood minus their own. If the knocker has gin (zero deadwood), they add a 25-point gin bonus and cannot be undercut. Otherwise, if the knocker's score is zero or negative (the defender had equal or lower deadwood), the knocker is undercut and loses an additional 25-point undercut bonus, giving that margin to the defender. Utilities range from -123 to +123.

The wall: when the stock reaches 2 cards, the active player may knock (automatically taking the upcard) or pass, ending the hand as a draw.

## Hidden information

Imperfect information. Each player sees their own hand, the upcard, the discard pile, the stock size, the knock card, and any melds or layoffs made during a knock. The opponent's hand and the stock contents are hidden. The engine tracks which cards a player has publicly drawn.

## Benchmark specifics

- Game string: `gin_rummy` (defaults: `oklahoma=false`, `knock_card=10`, `gin_bonus=25`, `undercut_bonus=25`, `num_ranks=13`, `num_suits=4`, `hand_size=10`).
- Move clock: 0.1 seconds per move; 5.0 seconds initialization budget.
- Evaluation: 1,000 games final, 100 local.
- Bots receive an information-state string (own hand plus public state) and a resampled seat view: the opponent's unknown cards and the stock are redrawn consistently with what the seat has seen, so bots never see the real deal.
- Action IDs: 0-51 are cards, 52 = draw upcard, 53 = draw stock, 54 = pass, 55 = knock, 56+ = lay meld. 241 distinct actions total.
- Maximum game length is 300 moves; utility range is -123 to +123 (zero-sum).

Sources: open_spiel/games/gin_rummy/gin_rummy.cc, open_spiel/games/gin_rummy/gin_rummy.h, open_spiel/games/gin_rummy/gin_rummy_utils.cc, open_spiel/games/gin_rummy/gin_rummy_utils.h
