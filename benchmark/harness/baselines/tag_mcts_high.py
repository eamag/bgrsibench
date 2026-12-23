"""mcts_high baseline for TAG games: TAG's BasicMCTS with a larger per-move time budget.

The public rung mcts_low is BasicMCTS with a 20 ms budget (tag_games/baselines.py). mcts_high multiplies
that budget by [harness] mcts_high_multiplier (default 5, i.e. 100 ms per move); the player class and all
other parameters are identical, so the two rungs differ only in search time. This module subclasses the
TAG baseline instead of modifying tag_games. It is imported lazily (only when a tag mcts_high bot is
actually built), so importing the harness does not start the JVM.
"""

from harness.baselines._strength import mcts_high_multiplier


def create_tag_mcts_high(game_name: str, player_id: int, seed: int, data_dir: str = ""):
    import tag_games.baselines as tag_base

    budget_ms = max(40, round(20 * mcts_high_multiplier()))
    return tag_base.BasicMCTSBaseline(
        game_name, player_id, seed, data_dir, budget_ms=budget_ms
    )
