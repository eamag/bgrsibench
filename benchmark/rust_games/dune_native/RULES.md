# Dune: Imperium — native benchmark rules

This is a compact reference for the `dune_native` engine, not a replacement for the full physical
game's rulebook. The card, leader, board-space and conflict definitions in `data/oracle_sweep/`
specify the individual effects used by the engine.

## Table and benchmark seats

The native game is the four-seat base game. A benchmark bot controls external seats 0 and 1;
seats 2 and 3 are built-in engine players using a deterministic middle-legal-action policy. The
engine resolves those built-in turns inside `new_game` and `apply_action`, so the Python API exposes
two players.

## Winning

Players start at 1 VP. The table plays at most 10 rounds and ends when a player reaches 10 VP at
the end of a round, or after round 10 when the highest score wins. Victory points come from
conflicts, faction influence and alliances, cards, leaders and other card effects.

The benchmark's two-seat returns compare the VP of external seats 0 and 1: higher VP wins and equal
VP is a draw. The native table separately tracks all four seats and its winners.

## Setup

Each leader starts with 1 VP, two agents, three troops in the garrison and a ten-card starter deck.
Four distinct leaders are dealt from the eight in the data pack. Each player draws a hand of five.
The board has 22 spaces, a five-card Imperium Row and three reserve piles. Conflicts grow through
Tier I in round 1, Tier II in rounds 2–6 and Tier III in rounds 7–10.

## A round

1. **Round start.** Reveal the round's conflict and refresh the board.
2. **Agent turns.** In turn order, play a card with a matching icon to send an agent to a space, pay
   any printed cost and resolve the space. A player normally has two agents per round; Swordmaster
   grants a third and Mentat a temporary extra agent. Plot-timing Intrigue cards may be played at
   their listed moments. After placing, pass the agent turn; Reveal ends that player's placements.
3. **Reveal and acquire.** Every unplayed card contributes its Persuasion and Swords. Spend
   Persuasion to acquire cards from the Imperium Row or reserves into your discard pile, then pass
   the acquire step. Unspent Persuasion is lost.
4. **Combat.** Players compare strength for the current conflict. Each troop committed to the
   conflict is worth 2 strength, each revealed Sword is worth 1, and combat Intrigue can change the
   result. The highest total takes the first-place reward; ties share the next-lower reward.
5. **Rewards and cleanup.** Resolve conflict-reward and endgame-Intrigue choices, recall agents,
   draw back up to five cards and pass first player. Acquired cards shuffle back into the deck when
   needed.

## Resources and influence

- **Solari** buy upgrades and pay space costs. **Spice** pays premium costs and can be exchanged.
- **Water** pays for particular spaces. **Persuasion** is reveal-turn buying power.
- **Swords** add combat strength. **Troops** can be deployed from the garrison to the conflict.
- **Intrigue** cards are hidden and have plot, combat, after-win or endgame timing.
- Visiting a faction space gains influence. Two influence earns 1 VP permanently. The first player
  to four influence forms an alliance worth 1 VP; a rival who later passes that influence steals
  the alliance. Influence caps at six.

The High Council, Swordmaster and Mentat spaces improve later turns. Leader passives and signets,
card text and conflict rewards can modify these baseline rules.

## Python interface

`obs["legal_actions"]` contains integer action IDs and `obs["action_names"]` maps them to readable
names such as placements, `reveal`, `pass_acquire` and Intrigue plays. `obs["state"]` is a private,
steppable seat view: hidden hands, decks and unresolved cards have been resampled consistently with
what that seat can know. Use `gameapi.copy` and `gameapi.step` to simulate without changing the real
game, and `gameapi.redraw` to sample another possible hidden world.

The included `benchpy` extension also exposes `observation(seat)` as JSON, `game_info()` for static
facts, `action_name(action)` and the generic `gameapi` helpers. The same engine source and data are
used by practice and the match referee.
