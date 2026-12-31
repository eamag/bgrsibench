# The Lord of the Rings: Duel for Middle-earth — rules

Source of truth: **the physical game** (Repos Production 2024, Antoine Bauza & Bruno Cathala), i.e. the official
rulebook, the official Player Aids (EN/FR/DE), the printed components, and Repos Production's official FAQ and
staff/designer rulings. This file is the rule of record an implementation must satisfy; the engine source in
`src/` is the authority for implementation details.

2 players. Seat 0 = Fellowship of the Ring, seat 1 = Sauron. Sauron moves first.

## Setup

- 2 Fellowship Units on Arnor, 2 Sauron Units on Mordor.
- Fellowship takes 3 Coins, Sauron 2; the rest is the reserve.
- 3 Landmark tiles faceup, the other 4 facedown as a stack.
- Alliance tokens sorted by Race: 3 tokens per Race, 6 Races, 18 total, each stack shuffled facedown.
- Quest of the Ring track assembled below the board.
- Chapter 1 dealt from its own 23-card deck: 20 cards in the display per the chapter diagram, 3 facedown to the
  discard. Chapters 2 and 3 are dealt the same way at their transition.

## A turn

Exactly one action:

- **Take a chapter card.** Take an available card (one not partially covered by another) and either play it
  (pay its cost, then immediately benefit from its effect) or discard it for the current chapter's coins —
  chapter 1: 1 Coin, 2: 2, 3: 3. End by revealing any newly available cards.
- **Take a Landmark tile.** Pay its cost, place it, immediately place a Fortress pawn on its region and benefit
  from its other effects. End the turn without revealing a new tile; the tiles are refilled only at a chapter
  transition ("reveal new Landmark tiles until there are, if possible, 3 faceup").

## Costs

- Printed Coins are paid to the reserve.
- Printed Skills must be in your play area; **each missing Skill may be paid with 1 Coin**, with no limit.
- A card with no Skill and no Coin cost is free.
- Chaining (chapter 2 on): a matching chaining symbol in your play area plays the card for free, ignoring its
  Skills.
- Landmark surcharge: **+1 Coin per Fortress you already have on the central board**, so your first tile has no
  surcharge.

## Card colours

| Colour | Effect                                                                                                                                                    |
| ------ | --------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Grey   | Skills (Ruse, Strength, Courage, Knowledge, Leadership). 1 Skill per symbol, each usable once per turn; where symbols are separated, choose one per turn. |
| Yellow | Take the printed Coins from the reserve.                                                                                                                  |
| Blue   | Advance your character on the Quest of the Ring track, one space per Ring symbol.                                                                         |
| Green  | A Race symbol: Elves, Ents, Hobbits, Humans, Dwarves, Wizards. Drives alliances.                                                                          |
| Red    | Choose one of the two regions shown by the banners and place all Units in the chosen region.                                                              |
| Purple | Chapter 3 only: move 1 of your Units to an adjacent region / your opponent loses 1 Coin / remove 1 enemy Unit from any region.                            |

Permanent skills and per-turn skills are behaviourally identical here, because a turn is one purchase: no state
can distinguish them.

## Landmarks

Costs are printed only on the physical tiles (no official PDF prints them); all 7 vectors below were read
icon-by-icon from component photography.

| Tile (region)         | Ruse | Strength | Courage | Knowledge | Leadership | Effect                                                                                                                                                                 |
| --------------------- | ---- | -------- | ------- | --------- | ---------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Barad-dûr (Mordor)    |      |          | 3       | 1         | 2          | Place 1 Fortress in Mordor. Take all the cards in the discard, secretly choose 1, and play it for free.                                                                |
| Bree (Arnor)          |      | 3        | 2       |           | 1          | Place 1 Fortress and 2 Units in Arnor. Complete 2 movements on the central board.                                                                                      |
| Erebor (Rhovanion)    | 1    | 2        | 1       | 1         | 1          | Place 1 Fortress in Rhovanion. Take 5 Coins. Complete 1 movement on the central board.                                                                                 |
| Grey Havens (Lindon)  |      | 3        |         | 1         | 2          | Place 1 Fortress in Lindon. Take the top 2 tokens of any Race and reveal them. Choose 1 to place in front of you. Put the second token, facedown, on top of its stack. |
| Helm's Deep (Rohan)   | 3    |          |         | 1         | 2          | Place 1 Fortress and 3 Units in Rohan.                                                                                                                                 |
| Isengard (Enedwaith)  | 2    |          | 3       | 1         |            | Place 1 Fortress in Enedwaith. Discard 1 Grey card from your opponent's play area. Move your character 1 space on the Quest of the Ring track.                         |
| Minas Tirith (Gondor) | 3    | 1        |         | 2         |            | Place 1 Fortress and 1 Unit in Gondor. Move your character 2 spaces on the Quest of the Ring track.                                                                    |

A tile cannot be taken when its region already holds a Fortress (either owner) — the board has one Fortress space
per region. Bree, Helm's Deep and Minas Tirith name a single region, so no placement choice exists there.

The effects above follow the official Player Aid. A movement takes 1 of your Units to an adjacent region (see
"Margins and conflicts").

## Quest of the Ring track

29 spaces, 0..28: Nazgûl start 0, Frodo and Sam start 14, Mount Doom 28. Bonus spaces sit at 3/6/9/12 relative to
each side (absolute 3/6/9/12 and 17/20/23/26), in the order **take 1 Coin → place 1 Unit → take another turn →
remove 1 enemy Fortress**. Reaching or passing one lets you benefit immediately, once.

The Nazgûl piece rides on top of Frodo and Sam's, so "when Frodo and Sam move, the Nazgûl automatically moves as
well … the distance between the characters will only decrease, never increase." That is exactly two independent
counters, each advancing only on its own side's Ring moves: distance = 14 − Nazgûl moves. Each side needs 14 of
its own steps — Frodo/Sam to reach Mount Doom (Fellowship wins), the Nazgûl to close the gap (Sauron wins).

The rulebook's worked example (a 2-Ring play passing a coin bonus) cannot be reconciled with the printed spacing
and is treated as illustrative; the printed track governs.

## Race alliances

- **2 matching Race symbols:** take the top 2 tokens of that Race, reveal them, and **choose 1** to place in front
  of you; the other goes back facedown on top of its stack. The token's own effect is then optional.
- **3 different Race symbols, once per game:** take the top token of each of the 3 Races, reveal them, and
  **choose 1**; the other 2 go back facedown on their stacks.
- One symbol may serve both conditions. Revealed tokens are public — there is no hidden information. Unchosen
  revealed tokens return unseen.
- The Eagle symbol (on one token, Hobbits-0) is a Race symbol for the six-Race victory only; it never fills a Race
  stack and never counts toward the pair/trio triggers.

### Alliance tokens

The 18 effects follow the official Player Aid. The name is the one the engine shows in its moves.

| Token     | Effect                                                                                                             |
| --------- | ------------------------------------------------------------------------------------------------------------------ |
| Elves-0   | When you play a Yellow card, take another turn after this one.                                                     |
| Elves-1   | When you play a Red card, you may place all its Units in any 1 of the 7 regions.                                   |
| Elves-2   | Once per turn, benefit from any 1 Skill.                                                                           |
| Humans-0  | When you play a Yellow card, also move your character 1 space on the Quest of the Ring track.                      |
| Humans-1  | When you play a Red card, place 1 additional Unit in the chosen region.                                            |
| Humans-2  | When you discard a card, take 2 times the chapter's Coins (2, 4 or 6).                                             |
| Dwarves-0 | When you take a Landmark tile, ignore the additional Coin cost.                                                    |
| Dwarves-1 | When you take a Landmark tile, take another turn after this one.                                                   |
| Dwarves-2 | When you play a Green card, also complete 2 movements on the central board.                                        |
| Wizards-0 | Now: move your character 2 spaces on the Quest of the Ring track.                                                  |
| Wizards-1 | Now: place 2 Units in 1 region of your choice, or 1 Unit in each of 2 regions.                                     |
| Wizards-2 | Now: take all the cards in the discard, secretly choose 1, and play it for free.                                   |
| Hobbits-0 | The Eagle symbol: counts as 1 of the 6 different Race symbols needed to win.                                       |
| Hobbits-1 | When you play a Blue card, also place 1 Unit in any region.                                                        |
| Hobbits-2 | When you play a card using a chaining symbol, take 3 Coins.                                                        |
| Ents-0    | Now: take another turn after this one.                                                                             |
| Ents-1    | Now: remove 1 enemy Fortress from any region.                                                                      |
| Ents-2    | Now, choose 3 times between: remove 1 enemy Unit, your opponent loses 1 Coin, or complete 1 movement on the board. |

"Now" effects happen once, when you gain the token. The others last for the rest of the game, but never apply to the
play that gained the token.

## Margins and conflicts

The adjacent regions are: Mordor–Rohan, Mordor–Gondor, Rohan–Gondor, Rohan–Rhovanion, Rohan–Enedwaith,
Gondor–Enedwaith, Enedwaith–Arnor, Enedwaith–Rhovanion, Rhovanion–Arnor and Arnor–Lindon.

Placing or moving Units into a region holding enemy Units triggers a conflict: both players remove one Unit and
repeat until at least one side has none there. Fortresses never fight and never prevent placement, so both
players may occupy a region. Multiple movements resolve one at a time, each with its own conflict; the same Unit
may move repeatedly.

## Victory

Three immediate conditions: Frodo and Sam reach Mount Doom; the Nazgûl catch them; **or** you hold 6 different
Race symbols (Eagle counts as one); **or** you are present in all 7 regions (Fortress and/or at least 1 Unit).
Otherwise, when chapter 3 ends, the player present in the most regions wins — a tie shares the victory.

## Optionality (official)

> FAQ: "Suis-je obligé d'appliquer un effet dont je bénéficie ?" — **"Non."**
> Repos Production, BGG 3353445: "Official ruling: it's optional."

Effects are optional: a chapter card's effect, a quest-track bonus, an alliance token's effect. A declined
immediate effect is wasted forever. **Not** optional: taking a tile's Fortress, paying a cost, and the alliance
token pick ("Choose 1").

Related official rulings: the extra turn is optional and non-cumulative ("You get only 1 extra turn. You cannot
add extra turns."), and it is decided after the next chapter is set up, seeing the new cards; one earned at the
end of chapter 3 is lost. Coin and Unit gains are capped by the component supply — 30 Coins, 15 Units per side —
and a gain with the supply exhausted places nothing.

## Open question

Nothing official covers the trio trigger when one of the three Races has run out of tokens (only 3 per Race). The
printed condition is on symbols ("when you have 3 different Race symbols"), which would fire and take from
whichever of the three stacks still hold tokens; this engine instead requires three non-empty stacks. Both
readings are defensible; see `src/rules.rs` for the implementation.

## Card data provenance

The 69-card table is compared against four independent transcriptions as per-chapter multisets — card order
inside a chapter does not matter, because the deck is shuffled, so any ordering of the same 23 cards is the same
chapter. Two-region cards are compared as sets, so a source that prints the regions in the other order is not a
difference.

| Source                                                                              | Agreement with this table                                                                                                                      |
| ----------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------- |
| benderrodrigo/lotr-duel (card DSL inline in `index.html`)                           | 69/69, re-parsed independently with the chaining symbols mapped by card content rather than by name                                            |
| Vermihunter/lotr-duel-for-middle-earth (Java)                                       | 67/69; the repo carries the card table twice (`DefaultConfig.json` and a hardcoded copy in `DefaultRoundConfigCreator.java`) and the two agree |
| uYu/MiddleEarthDuel (`data/cards.json`)                                             | 66/69; its own `completeness.json` marks the deck `fully_validated_machine_readable_deck: false`                                               |
| Reilynn-Olsen text server (its own repo says the values were never source-verified) | 61/69                                                                                                                                          |

Five cards were disputed. This table was the majority reading in every case, and all five were then confirmed
against scans of the printed cards (a fan asset pack from the game's BGG file page):

- `ch3-04` green Co2/Kn1/Le1 is **Ents**: the card carries the Ent crest and Ent artwork. The Java source calls it
  Dwarves, which would give Dwarves three green cards and Ents one, breaking the two-per-Race symmetry.
- The axe chaining symbol is on `ch3-13` (Ru1/St1/Kn1/Le2, 3 Units in Gondor and Arnor), not on `ch3-17`.
- The treasure symbol is on `ch3-11` (Ru2/Co1, 5 Coins), not on `ch3-10` (Ru1/Kn1/Le1, 5 Coins, no symbol).
- `ch2-17` costs 1 Coin **and** Ruse 1, and its effect is "choose Knowledge or Leadership": the printed cost row
  shows the coin and one Ruse icon, while the effect shows the crown and book separated by a slash. The Java source
  instead folds Ruse into the gain options.
- Grants pair with requirements by colour (a yellow chapter-2 card grants the symbol a yellow chapter-3 card
  requires), which the photos bear out.

All 69 cards have since been read off the scans card by card, so the table no longer rests on the transcriptions
alone. The sweep was twelve parallel readers over blocks of five or six cards, checked against the seven cards
read by eye first (7/7 exact). **Result: 69/69
reconcile, no data change.**

- Colour multiset per chapter is exact: chapter 1 is 4 green, 4 blue, 4 yellow, 8 grey, 3 red; chapter 2 is
  4 / 5 / 2 / 7 / 5; chapter 3 is 4 green, 5 blue, 2 yellow, 6 red, 6 purple.
- Skill cost vectors are exact for all 23 chapter-3 cards and, once the grey cards' band icons are attributed to
  the skill _gained_ rather than to the cost, for every chapter-1 and chapter-2 card as well. Chapter 1's grey
  cards print Ruse twice, Strength twice, Courage twice, Knowledge once, Leadership once — the same eight values
  this table stores.
- Chaining symbols granted are exact per colour: 10 in chapter 1, 7 in chapter 2, none in chapter 3.
- Chaining symbols required are exact: 9 in chapter 2, 8 in chapter 3, none in chapter 1. Chapter 2 requires
  chapter 1's grants minus Fish, and chapter 3 requires chapter 2's grants plus Fish, so both directions of the
  cross-chapter pairing hold against the print.

Two glyph pairs are easy to confuse on a 292 px scan, and each disputed icon was resolved by comparing it at 10×
with a known-good reference pentagon: the pouch (`BACKPACK`) against the wide two-handled cauldron (`POT`), and the
spiral rolled bundle (`BEDROLL`) against the two-roll parchment (`SCROLL`). Both printed cards carry the symbol this
table stores; the readers had given two different glyphs one name.

Card anatomy, for anyone re-reading a scan: the band along the top holds the effect; a pentagon at the band's
top-right is the chaining symbol the card **grants**; the row under the band holds the coin cost as a gold disc and
the skill costs as round colour-coded icons, and the leftmost icon of that row, in a square frame, is the chaining
symbol the card **requires**.

## Sources

- Official rulebook (EN): https://cdn.svc.asmodee.net/production-rprod/storage/games/7-wonders-LOTR/rules/7dume-en01-rules-1725540544zdnes.pdf
- Official Player Aid (EN/FR/DE): https://cdn.svc.asmodee.net/production-rprod/storage/games/7-wonders-LOTR/7dume-en01-player-aid-1726668186R5ckw.pdf
- Official Repos FAQ (FR; the EN page is empty): https://www.rprod.com/fr/duel-pour-la-terre-du-milieu/faq
- BGG 3353445 (effects optional, official), 3418031 (last token in a stack), 3386845 (one extra turn only),
  3564845 and 3470809 (revealing fewer / keeping the last token)
- Component photography: https://geekdad.com/wp-content/uploads/2025/01/duel-locations.jpg (all 7 tiles), plus
  the rectified per-tile faces in uYu/MiddleEarthDuel `assets/landmarks/`
- Chapter-card scans: the fan asset pack "LOTR DUEL v2.zip" on the BGG _Files_ page for BGG id 421006 (fileid 454633)
