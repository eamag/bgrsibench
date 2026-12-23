# Virus

Rules as this benchmark plays them (engine: TabletopGames TAG `Virus` v4.0 + benchmark/tag_games/engine.patch, settings: 2 players, move_time_s=0.2, init_time_s=10.0, games_final=170, imperfect information, competitionMode=true). Where this differs from a printed rulebook, the engine is right.

## Goal

Be the first player to have four healthy organs in your body. Your body has five organ slots -- Heart, Brain, Stomach, Bone, and Wild -- and each slot can hold one organ in various states of health. The game ends the moment any player reaches four healthy organs; that player wins.

## Setup

A single draw deck of 68 cards is shuffled. For each of the four real organ types (Heart, Brain, Stomach, Bone) there are 5 organ cards, 4 virus cards, and 4 medicine cards. Additionally there is 1 wild organ, 1 wild virus, 4 wild medicines, and 10 treatment cards: 2 Spreading, 3 Transplant, 3 OrganThief, 1 LatexGlove, 1 MedicalError. Each player draws 3 cards into their hand, leaving 62 in the draw deck. The discard pile starts empty. Each player's body starts with all five organ slots empty (state None).

## A turn

On your turn you take exactly one action: either play one card from your hand, or discard cards and draw replacements. After any action you draw back up to a full hand of three (shuffling the discard pile into the draw deck if it runs empty), then play passes to the opponent.

**Playing a card:**

- **Organ**: place it in your body if you do not already have that organ type. The organ starts in the Neutral (healthy) state. A wild organ can fill any empty slot.
- **Medicine**: apply to one of your own organs that exists and is not yet immunised. On a Neutral organ it becomes Vaccinated (healthy); on a Vaccinated organ it becomes Immunised (permanently healthy, cannot be infected or destroyed); on an Infected organ it cures the organ back to Neutral (the virus and the medicine are both discarded). A wild medicine works on any of your organs; a normal medicine works on its matching organ, on the Wild organ, or on any organ already infected or vaccinated by a wild card.
- **Virus**: apply to one of the opponent's organs that exists and is not immunised. On a Neutral organ it becomes Infected (sick); on an already Infected organ it destroys the organ entirely (state None, all cards discarded); on a Vaccinated organ it strips the vaccination back to Neutral. A wild virus works on any opponent organ; a normal virus works on its matching organ, on the Wild organ, or on one already affected by a wild card.
- **Treatment** cards have unique effects:
  - **OrganThief**: steal one organ from the opponent (they must have it, not immunised; you must not already have that type). The organ keeps its current state and cards.
  - **LatexGlove**: the opponent discards three cards from their hand. If their hand becomes empty, on their next turn they can only draw a fresh hand of three.
  - **Spreading**: move one virus from one of your infected organs to a matching Neutral organ in the opponent's body (same organ type or the Wild organ, or any Neutral organ if the virus is wild). Your organ returns to Neutral.
  - **Transplant**: swap one of your organs with one of the opponent's. Both organs must exist, neither can be immunised, and neither player can already have the other's organ type.
  - **MedicalError**: swap your entire body with the opponent's -- all organs, states, and cards change places. An engine bug destroys any Immunised organ in the process.

**Discarding:** instead of playing a card you may discard one card (three choices of which), any two cards (three combinations), or all three cards, then draw the same number of replacements from the draw deck.

## Ending and scoring

The game ends immediately after any action that leaves a player with four or more healthy organs. Healthy states are Neutral, Vaccinated, VaccinatedWild, and Immunised; Infected, InfectedWild, and None are not healthy. The player who reached four healthy organs wins (+1); the opponent loses (-1). A player's score is simply their count of healthy organs. Engine bug: after 100 rounds the game does not end; turns stop passing and player 0 acts alone until a player reaches four healthy organs (which may never happen).

## Hidden information

The opponent's hand and the order of the draw deck are hidden and redeterminised in seat views. Both players' bodies (all organ states and the cards on them) and the entire discard pile are fully public. Hand sizes are public.

## Benchmark specifics

Two players, 0.2 s per move, 10 s initialisation, 170 final evaluation games. competitionMode is enabled. Action keys follow the pattern `vir:replace:<card>`, `vir:replace2:<a|b>`, `vir:replaceall`, `vir:newhand`, `vir:<ActionClass>[:<card>[:on:<organ>][@<target>]]`. The structured observation exposes per-player score, hand size, full body state (each organ's state and card count), draw and discard deck sizes, and the seat's own hand. Random games last roughly 20-280 engine steps (average about 113).

Sources: src/main/java/games/virus/VirusForwardModel.java, src/main/java/games/virus/VirusGameState.java, src/main/java/games/virus/VirusGameParameters.java, src/main/java/games/virus/cards/VirusCard.java, src/main/java/games/virus/cards/VirusTreatmentCard.java, src/main/java/games/virus/components/VirusBody.java, src/main/java/games/virus/components/VirusOrgan.java, src/main/java/games/virus/actions/, benchmark/tag_games/__init__.py, benchmark/tag_games/observations.py, benchmark/tag_games/engine.patch, benchmark/config.toml
