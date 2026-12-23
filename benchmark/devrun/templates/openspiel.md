# Task: {{ game }} Bot

Build the strongest bot for **{{ game }}** (OpenSpiel `{{ game_string }}`, 2 players). It will play a round-robin league against other bots built for this game.

Win = 1, draw = 0.5, loss = 0. Any crash, timeout, illegal move, or failed `__init__` forfeits the game.

## Game Rules & Engine

- OpenSpiel loader: `pyspiel.load_game("{{ game_string }}")`
  {% if rules_dir %}- Read-only rules source: `{{ rules_dir }}/`{% endif %}

## Bot API (`{{ repo_root }}/gameapi/BOT_API.md`)

```python
class Bot:
    def __init__(self, game_name: str, player_id: int, seed: int, data_dir: str): ...
    def act(self, obs: dict) -> int: ...  # return an int in obs["legal_actions"]
```

`obs` provides: `player_id`, `game_name`, `legal_actions`, `action_names`, `move_time_s`, `state` (resampled seat view; `obs["state"].raw` is a mutable `pyspiel.State`), plus `game_string`, `info_state`, `observation`, and (for perfect-information games) `history`. Use `gameapi.copy/step/redraw` or `pyspiel.State` methods to simulate.

{% include "budget.md" %}
## Rules

- Use `pyspiel` only for game rules and state (`load_game`, `State`/`Game`). Never import or call `open_spiel.python.algorithms`, `open_spiel.python.bots`, or any built-in `*Bot`/`*Solver`/`*Evaluator`.
- Do not inspect outside `obs` (`gc`, `ctypes`, `sys.modules`, frames, signals), read `harness/` or other workspaces, or use network/threads/subprocesses at play time.
- You may use any algorithm or ML stack (search, self-play, NumPy, PyTorch/MPS) as long as the final submission runs offline in one CPU thread.

{% include "practice.md" %}
## Required `NOTES.md`

Leave a concise `NOTES.md` summarizing your approach, experiments, and final design.
