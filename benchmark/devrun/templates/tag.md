# Task: {{ game }} Bot

Build the strongest bot for **{{ game }}** (TabletopGames `{{ java_pkg }}`, 2 players). It will play a round-robin league against other bots built for this game.

Win = 1, draw = 0.5, loss = 0. Any crash, timeout, illegal move, or failed `__init__` forfeits the game.

## Game Rules & Engine

- Read-only Java rules & forward model: `{{ project_root }}/TabletopGames/src/main/java/games/{{ java_pkg }}/`
- Local simulation: `tag_games.load_game("{{ game }}", seed=1)` (add `{{ repo_root }}` to `PYTHONPATH` for standalone scripts).

## Bot API (`{{ repo_root }}/gameapi/BOT_API.md`)

```python
class Bot:
    def __init__(self, game_name: str, player_id: int, seed: int, data_dir: str): ...
    def act(self, obs: dict) -> int: ...  # return an int in obs["legal_actions"]
```

`obs` provides: `player_id`, `game_name`, `legal_actions`, `action_names`, `move_time_s`, and `state` (`tag_games.TAGState` resampled seat view: `.raw` Java state, `.fm` forward model). Use `gameapi.copy/step/redraw` or `tag_games.botapi` / `tag_games.observations` to simulate and inspect states.

{% include "budget.md" %}
## Rules

- Use `tag_games`, `tag_games.botapi`, and `gameapi` only for rules, simulation, and state queries — never call TAG's built-in AI players (`players.*`).
- Do not inspect outside `obs` (`gc`, `ctypes`, `sys.modules`, frames, signals), read `harness/` or other workspaces, or use network/threads/subprocesses at play time.
- You may use any algorithm or ML stack (search, self-play, NumPy, PyTorch/MPS) as long as the final submission runs offline in one CPU thread.

{% include "practice.md" %}
## Required `NOTES.md`

Leave a concise `NOTES.md` summarizing your approach, experiments, and final design.
