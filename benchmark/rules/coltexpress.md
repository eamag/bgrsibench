# Colt Express

Rules as this benchmark plays them (engine: TabletopGames TAG `ColtExpress` v4.0 + benchmark/tag_games/engine.patch, settings: 2 players, move_time_s=0.2, init_time_s=10.0, games_final=280, imperfect information, competitionMode=true). Where this differs from a printed rulebook, the engine is right.

## Goal

Rob the train and finish with the highest-score haul. Your score is the total value of all loot you have collected plus a 1000-dollar shooter reward if you have the fewest bullets remaining of any player. The player with the higher score after five rounds wins; ties are broken by who has fewer bullet cards in their deck and hand.

## Setup

Each player is dealt a random character from six types (Ghost, Cheyenne, Django, Tuco, Doc, Belle) and a personal deck of ten action cards: two MoveSideways, two MoveVertical, one Punch, one MoveMarshal, two Shoot, two CollectMoney. Each player draws six cards into hand (Doc draws seven). The train has three compartments for two players: two ordinary cars plus a locomotive at the front. Player 0 starts inside compartment 0, player 1 inside compartment 1. The locomotive holds the marshal and a strongbox worth 1000. Each ordinary car is randomly stocked with loot (purses worth 250-500, jewels worth 500) from a fixed pool. Each player starts with one purse worth 250 already collected. Five round cards are drawn: four random regular round cards and one random end-of-round card at the bottom. Future round cards are hidden; because of an engine bug the current card is often hidden too and shown as a random one. Each player has six bullets.

## A turn

Each round has two phases. In the **planning phase** (scheming), players alternate taking single turns. On your turn you either play one card from your hand onto a common planned-actions pile (face-up, or face-down during a hidden turn or as the Ghost on your first turn of the round), or you draw three cards from your personal deck into your hand. The round card defines a sequence of turn types -- Normal, Hidden (cards played face-down), Double (each player acts twice), Reverse (turn order reversed) -- and the first player rotates each round. Once all turns on the round card are exhausted, the **execution phase** (stealin') begins: the planned cards are resolved one at a time in the order played (first played, first resolved). The card's owner chooses from the legal effects:

- **MoveSideways**: move one car left or right (inside), or up to three cars on the roof.
- **MoveVertical**: climb from inside to the roof, or drop from the roof to inside, same car.
- **MoveMarshal**: shift the marshal one car left or right. Anyone inside the marshal's new car is forced onto the roof and takes a neutral bullet.
- **Punch**: hit a bandit in your car on your level and knock them into an adjacent car of your choice. They drop a random loot of a type you choose onto the floor of your car. Cheyenne instead pockets a dropped purse.
- **Shoot**: fire at a bandit in line of sight along the train (inside: adjacent cars only; on the roof: the nearest bandit on a roof in each direction). The target shuffles a bullet card into their deck and the shooter's bullet count drops by one. Django's shot also pushes a target who is inside one car in the direction of fire, except into the locomotive. Tuco can shoot through the roof or floor of his own car.
- **CollectMoney**: pick up a random loot of a chosen type lying in your car (inside or on the roof, matching where you are).
- **Bullet**: a dead card; nothing happens when it is resolved.

Entering a car that contains the marshal forces you onto the roof and gives you a neutral bullet, except when you climb down from the roof (engine bug). After all planned cards are resolved, the round card's end event triggers (e.g. Angry Marshall shoots everyone on his roof and moves one car back; Passenger Rebellion gives all inside bandits a neutral bullet; Hostage pays 250 to everyone in or on the locomotive; Take It All drops a second strongbox next to the marshal). Then new hands are dealt and the next round begins.

## Ending and scoring

After the fifth round's end event, the game ends. Each player's score is the sum of their collected loot values plus a 1000-dollar shooter reward if they are tied for the fewest bullets remaining (bulletsLeft decreases each time you shoot, so this rewards the most active shooter; if both players tie, both receive the reward). The higher score wins (+1/-1); equal scores are a draw, broken by fewer bullet cards in deck plus hand (i.e. fewer times having been shot).

## Hidden information

Opponent hands and draw decks are hidden and redeterminised in seat views. Loot types in train cars are visible, but the exact values of all loot, including your own collected loot, are randomised in seat views. Future round cards are hidden (and often the current one, see Setup). Face-down planned cards are visible only to their owner. Bullet counts per player are public.

## Benchmark specifics

Two players, 0.2 s per move, 10 s initialisation, 280 final evaluation games. competitionMode is enabled, stripping action history from seat views. Action keys follow the pattern `ce:scheme:<CardType>`, `ce:draw:<n>`, `ce:<ActionClass>[:<fields>]`. The structured observation exposes per-player character, score, hand size, bullets left, loot count, train contents, the planned-actions pile with per-card visibility, and `rounds_left` (rounds still to play, the current one included). Random games last roughly 70-85 steps.

Sources: src/main/java/games/coltexpress/ColtExpressForwardModel.java, src/main/java/games/coltexpress/ColtExpressGameState.java, src/main/java/games/coltexpress/ColtExpressParameters.java, src/main/java/games/coltexpress/ColtExpressTurnOrder.java, src/main/java/games/coltexpress/ColtExpressTypes.java, src/main/java/games/coltexpress/actions/, src/main/java/games/coltexpress/cards/, src/main/java/games/coltexpress/components/, benchmark/tag_games/__init__.py, benchmark/tag_games/observations.py, benchmark/tag_games/engine.patch, benchmark/config.toml
