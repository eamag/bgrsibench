# Rust games

Run `sh rust_games/build.sh` from the benchmark directory to build the Python
module, prepare the read-only rules for agents, and compile the match referee.
The referee and Python bindings use the same registry in
[benchgame](benchgame/src/registry.rs). Match decisions pass through a seat
view, which resamples hidden information before the bot receives the state.

- [Harmonies](harmonies/RULES.md) uses board A with two players.
- [Dune](dune_native/src/bench.rs) uses two submitted players and two fixed
  policies. Submitted-seat points compare victory points between the first two
  seats. The referee also records the four-seat table winners.
- [Duel](lotr_duel/RULES.md) uses two players.
- [Poker](poker/RULES.md) is Heads-Up No-Limit Texas Hold'em (2 players, 50-hand 100 BB cash match by default; `hands=1` supported for fast single-hand self-play).
