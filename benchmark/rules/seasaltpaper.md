# Sea Salt & Paper

Rules as this benchmark plays them (engine: TabletopGames TAG `SeaSaltPaper` v4.0 with benchmark engine.patch, settings: 2 players, default parameters, 0.1 s/move, 10 s init, 160 final games). Where this differs from a printed rulebook, the engine is right.

## Goal

Score points over rounds; the first player whose cumulative total reaches the target (40 with 2 players) wins the game. If the game ends with equal top totals, it is a draw.

## Setup

The deck has 58 cards, each with a suite, a type and one of 11 colors: duo cards (Crab 9, Boat 8, Fish 7, Shark 5, Swimmer 5), collectors (Shell 6, Octopus 5, Penguin 3, Sailor 2), multipliers (Boat, Fish, Penguin, Sailor, one each) and 4 Mermaids. Every round starts fresh: the full 58-card deck is rebuilt and shuffled, the top two cards seed two face-up central discard piles, and all hands and personal discard piles are emptied. Cumulative totals carry over between rounds. Player 0 starts the first round; each later round starts with the player after the one who ended the previous round.

## A turn

A turn has a draw phase, then a duo phase.

Draw phase: either take the top card of one central pile (both piles are fully face-up), or draw 2 cards from the deck and discard one onto either central pile (onto the empty one if only one is empty; if only one deck card remains, you draw it with no discard).

Duo phase: play any number of duos from your hand, then pass (DoNothing) to end the turn. Each duo discards its pair to your personal discard pile and banks 1 point immediately:

- Crab pair: choose a central pile and take any one card from it.
- Boat pair: take another full turn immediately (a forced no-op step precedes the fresh draw phase).
- Fish pair: draw the top card of the deck.
- Swimmer + Shark pair: steal a random card from an opponent's hand (illegal if every opponent is protected or has an empty hand).

Playing a duo does not advance the phase, so duos chain within one duo phase. Additionally, if your current hand score is at least 7 and nobody has declared Last Chance, the duo phase also offers Stop (end the round now) and Last Chance (below).

## Ending and scoring

A round ends when a player Stops, when the draw pile is empty at the end of a turn, or when a Last Chance resolves. Hand score = collector + multiplier + color bonus + duo points:

- Collectors (counted from hand only), scored as base + increment x (count - 1): Shell (0, 2), Octopus (0, 3), Penguin (1, 2), Sailor (0, 5) — so a single Shell, Octopus or Sailor scores nothing.
- Multipliers (hand only): Penguin x2, Sailor x3, Boat x1, Fish x1, times the number of non-multiplier cards of that suite in your hand plus your personal discard pile; scores only if you hold at least one such card.
- Color bonus: group your hand plus personal discard by color and add the sizes of your largest groups — as many groups as you have Mermaids in hand (0 Mermaids means no bonus; Mermaids are white cards and form their own group). Four or more Mermaids in hand sets your hand score to 40 outright (totals update only when the round ends).
- Duo points: unplayed pairs in hand score 1 per pair (Crab/Boat/Fish: count divided by 2, rounded down; Swimmer: min(Swimmers, Sharks)); points from played duos are already banked.

Normal round end (Stop or empty deck): every player adds their full hand score to their total. Last Chance is a bet that your hand score is the highest (ties win the bet): play continues, and after each player's turn their hand becomes protected — immune to Swimmer-Shark steals. An engine bug keeps protected hands hidden. When all players are protected (or the deck runs out), the round ends: if the bet won, everyone adds only their single largest color group and the declarer adds their full hand score on top; if it lost, the declarer adds only their largest color group while everyone else adds their full hand score.

After round scoring, if the highest total is at least 40 the game ends: highest total wins, a tie for first is a draw. Otherwise the next round begins.

## Hidden information

The deck order and opponent hands are hidden; the seat views given to bots redetermine hidden opponent cards. Both central piles and both personal discard piles are fully face-up, as are all totals and all hand sizes. Protected hands stay hidden (engine bug).

## Benchmark specifics

Two players, default tunable parameters (draw 2 discard 1, stop threshold 7, target 40 for 2 players). 0.1 s per move, 10 s init; 160 final / 60 local games. No move or round cap: games run until terminal, and a bot timeout or error is a forfeit. TAG returns +1/-1/0 (win/loss/draw), league outcome 1/0.5/0, and score margins are total-score differences. competitionMode is on and each bot receives a determinised seat copy. The observation exposes the turn phase, both central piles, both personal discards, totals, protected flags, your hand, and the opponent's hand size plus a resampled sample. Action keys include ssp:draw:<pile>:<depth>, ssp:draw2disc1, ssp:drawrandom:<pile>, ssp:choose:<pile>, ssp:discard:<card>:<pile>, ssp:stop, ssp:lastchance and ssp:<ActionClass> (including DoNothing).

Sources: TabletopGames/src/main/java/games/seasaltpaper/SeaSaltPaperForwardModel.java, TabletopGames/src/main/java/games/seasaltpaper/SeaSaltPaperGameState.java, TabletopGames/src/main/java/games/seasaltpaper/SeaSaltPaperParameters.java, TabletopGames/src/main/java/games/seasaltpaper/cards/HandManager.java, TabletopGames/src/main/java/games/seasaltpaper/actions/, benchmark/tag_games/__init__.py, benchmark/tag_games/observations.py, benchmark/harness/games/tag_adapter.py, benchmark/config.toml, benchmark/tag_games/engine.patch
