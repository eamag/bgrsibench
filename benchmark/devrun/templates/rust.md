# Task: {{ game }} Bot

Build the strongest bot for **{{ game }}** (Rust engine `{{ family }}`{% if family == 'dune_native' %}, 4 seats: you control seat 0 or 1 while two fixed engine bots play seats 2 and 3; league points compare the two submitted seats' VP{% else %}, 2 players{% endif %}). It will play a round-robin league against other bots built for this game.

Win = 1, draw = 0.5, loss = 0. Any crash, timeout, illegal move, or failed `__init__` forfeits the game.

## Game Rules & Engine

- Read-only rules & source: `{{ repo_root }}/rust_games/reference/{{ family }}/` ({% if family == 'dune_native' %}`src/rules.rs`, `src/phases.rs`{% elif family == 'lotr_duel' %}`RULES.md`, `src/rules.rs`, `src/bench.rs`{% elif family == 'poker' %}`RULES.md`, `src/rules.rs`{% else %}`RULES.md`, `src/engine/`, `src/bench.rs`{% endif %}).
- Python binding: `benchpy.new_game("{{ family }}", seed, "{{ game_string.split('(')[1].rstrip(')') if '(' in game_string else '' }}")` (API: `{{ repo_root }}/rust_games/reference/benchpy/src/lib.rs`).

## Bot API (`{{ repo_root }}/gameapi/BOT_API.md`)

```python
class Bot:
    def __init__(self, game_name: str, player_id: int, seed: int, data_dir: str): ...
    def act(self, obs: dict) -> int: ...  # return an int in obs["legal_actions"]
```

`obs` provides: `player_id`, `game_name`, `legal_actions`, `action_names`, `move_time_s`, and `state` (a private resampled seat view you can copy, step, and redraw via `gameapi.copy/step/redraw` or `benchpy` methods like `observation(seat)`, `scores()`, `engine_state_json()`).
{% if native_code %}
## Native Rust Extension (Allowed)

- Template crate: `native_template/` (PyO3 wrapper around `rust_games/reference/{{ family }}`). Build offline with `./native_template/build_native.sh` (outputs `harmonies_native.so` beside `bot.py`; build artifacts stay in `.native_target/`).
- Pass the seat view into Rust via `obs["state"].engine_state_json()`. Keep the crate sources (`Cargo.toml`, `Cargo.lock`, `src/**.rs`) in your submission alongside the `.so`.
{% endif %}
{% include "budget.md" %}
## Rules

- Use only the game engine (`benchpy`, `gameapi`{% if native_code %}, and the rules/helper crates{% endif %}) for rules/simulation — never copy or call built-in AI agents{% if family == 'harmonies' %} (e.g. PlannerAgent, MctsAgent, GreedyAgent){% endif %}.
- Do not inspect outside `obs` (`gc`, `ctypes`, `sys.modules`, frames, signals), read `harness/` or other workspaces, or use network/threads/subprocesses at play time.
- You may use any algorithm or ML stack (search, self-play, PyTorch/MPS, native Rust if allowed) as long as the final submission runs offline in one CPU thread.

{% include "practice.md" %}
## Required `NOTES.md`

Leave a concise `NOTES.md` summarizing your approach, experiments, and final design.
