# Can't Stop OpenSpiel port

`os_cantstop` is the benchmark's two-player port of the default TAG `CantStop` implementation.
The [TAG source](https://github.com/GAIGResearch/TabletopGames/tree/ab51aaa98/src/main/java/games/cantstop)
is MIT-licensed. The [license](LICENSE) accompanies this port. Only the default column heights,
three temporary markers, and three-column victory are supported. Empty pass and an explicit forced bust
are legal because the TAG forward model exposes them. As in TAG, each illegal pair can contribute legal
single-column moves even if a different pair is legal. OpenSpiel adds a 10,000-decision draw horizon.
The pilot requires both engines to terminate together.

Build from the benchmark root with `./openspiel_ports/build.sh`. The tested OpenSpiel checkout is
`3c5361621d8b0fc05fc0456604d8fada7096a2cb`. The script builds the native binding in `scratch` and installs it
alongside the normal wheel. Run the native game and its benchmark commands with `BENCH_OPENSPIEL_PORTS=1`.

```python
import pyspiel
game = pyspiel.load_game("tag_cant_stop")
state = game.new_initial_state()
```

Player action IDs are fixed across positions. The action string is the same semantic key used by the TAG
observation helper. Player actions are pass (0), roll (1), forced bust (2), single-column allocations
(3–13), and unordered column-pair allocations (14–79). Chance actions 0–1295 encode the four ordered
fair d6 values as consecutive base-six digits with the most significant die first and 1 subtracted from
each face. A raw `pyspiel.State` exposes one explicit chance node after each roll. The benchmark seat-view API
resolves it internally. Agents writing their own loops can sample with `rng.randrange(1296)` at those nodes.

The 50-entry observation tensor is player 0's banked markers, player 1's banked markers, temporary markers,
and closed flags (eleven entries each, in columns 2–12 order), then the four dice faces, turn seat and
phase (0 decision, 1 chance, 2 allocation). Values are public. `legal_actions_mask()` has 80 entries at
player nodes.
