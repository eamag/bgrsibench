"""mcts_high baseline: the same OpenSpiel MCTSBot as mcts_low with a clearly larger simulation budget.

Simulations = [harness] mcts_high_multiplier (default 5) x the game's mcts_simulations, so the two rungs
stay in a fixed relationship and the bot stays deterministic for a given seed. A move takes about
multiplier x 20 ms; baselines are trusted and never charged against move_time_s, this only costs wall
clock in evaluations.
"""

import pyspiel

from harness.baselines._strength import mcts_high_multiplier
from harness.config import get_game_limits, get_game_string, load_config


class MCTSHighBot:
    def __init__(self, game_name: str, player_id: int, seed: int, data_dir: str = ""):
        self.game_name = game_name
        self.player_id = player_id
        self.seed = seed
        self.game_string = get_game_string(game_name)
        self.game = pyspiel.load_game(self.game_string)
        base = int(get_game_limits(game_name, load_config())["mcts_simulations"])
        self.nsims = max(base + 1, round(base * mcts_high_multiplier()))

    def act(self, obs: dict) -> int:
        # Rebuild the state from the full action history supplied for perfect-information games.
        state = self.game.new_initial_state()
        for a in obs["history"]:
            state.apply_action(a)
        evaluator = pyspiel.RandomRolloutEvaluator(1, self.seed)
        bot = pyspiel.MCTSBot(
            self.game, evaluator, 1.4, self.nsims, 100, False, self.seed, False
        )
        return int(bot.step(state))

    def action_probs(self, obs: dict) -> dict[int, float]:
        raise NotImplementedError("mcts_high is a perfect-information baseline")
