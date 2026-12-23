# Harmonies rules (as implemented by the vendored engine)

Source: the "Game & Features" section of the engine's README (harmonies@618ca29) and the rule comments in
`src/engine/rules.rs`, trimmed to the rules. The engine source in `src/engine/` is the authority.

Harmonies (Libellud, 2024). Players draft coloured tokens from a central board and arrange them on their own
hexagonal board. Stacks of tokens form terrain; habitats built from them attract animals (cubes from animal
cards). Most points wins. This benchmark plays **2 players, board side A** (23 hexes, river scoring).

## A turn

One mandatory action and two optional ones, **in any order, interleaved freely**:

1. **Mandatory, once:** take all 3 tokens of one of the 5 central depots and place all of them on your board.
2. **Optional, once:** take 1 animal card from the 5 face-up cards in the market (at most 4 unfinished cards in
   hand).
3. **Optional, any number of times:** place an animal cube from a card in hand onto a habitat on your board
   that matches the card's pattern (any of the 6 rotations; mirror images are not allowed). The cube goes on
   the pattern's cube space, which must not already hold a cube. Each cube advances that card's points track;
   a card whose cubes are all placed is completed and leaves the hand.

Optional actions may happen before taking tokens, between placing two tokens, or after. The turn ends with
"end turn" once the tokens are taken and placed. At the end of the turn emptied depots are refilled from the
pouch and the market is refilled from the deck. A drafted token that can no longer be placed anywhere is
discarded.

## Stacking

- Blue (water) and yellow (field): only on an empty space; nothing goes on top.
- Brown (trunk): on empty or on one brown (at most 2 brown). Green (foliage): on empty, on 1 brown or on 2 brown
  (a tree of height 1, 2 or 3); nothing on top.
- Grey (mountain): on empty or on grey, up to height 3.
- Red (building): on an empty space, or on a single grey, brown or red token (a height-2 building); nothing on
  top of a height-2 building.

## Scoring (end of game)

| Category       | Rule                                                                                     |
| -------------- | ---------------------------------------------------------------------------------------- |
| Trees          | Green on top: height 1 = 1, 2 = 3, 3 = 7 points                                          |
| Mountains      | Grey stack adjacent to at least one other mountain: height 1 = 1, 2 = 3, 3 = 7           |
| Fields         | Each group of 2+ connected yellow spaces: 5                                              |
| Buildings      | Height-2 red with at least 3 different colours among its neighbours: 5                   |
| Water (side A) | Longest river of connected blue: 0, 2, 5, 8, 11, 15 points for 1..6 tokens, +4 per extra |
| Animals        | For every card (in hand or completed): the highest points reached on its track           |

## End of the game

The end is triggered when, at the end of a turn, a depot must be refilled but the pouch is empty, or the
player has 2 or fewer empty spaces. The round is then finished so both players have the same number of turns.
Most points wins; ties go to the player with more animal cubes placed; a remaining tie is a draw.

## Components

120 tokens in the pouch (23 blue, 23 grey, 21 brown, 19 green, 19 yellow, 15 red); 15 start in the depots.
32 animal cards (see `src/engine/cards.rs` for each pattern and points track); 5 start face up.

## Action ids (221)

| Ids                                                                                                               | Action                                                            |
| ----------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------- |
| 0..=4                                                                                                             | take the tokens of depot d                                        |
| 5..=94                                                                                                            | place pending token `slot` (0..2) on hex h: `5 + 30*slot + h`     |
| 95..=99                                                                                                           | take market card m: `95 + m`                                      |
| 100..=219                                                                                                         | place a cube from hand card `c` (0..3) on hex h: `100 + 30*c + h` |
| 220                                                                                                               | end turn                                                          |
| Pending tokens of the same colour are interchangeable, so only the lowest pending slot of each colour is offered. |
