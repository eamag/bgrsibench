"""mcts_low baseline: OpenSpiel MCTSBot with random rollouts.

Simulation budgets are fixed per game (config.toml: mcts_simulations) so the
baseline is deterministic for a given seed; a move takes about 20 ms.
"""

import pyspiel

from harness.config import get_game_limits, get_game_string, load_config


class MCTSLowBot:
    def __init__(self, game_name: str, player_id: int, seed: int, data_dir: str = ""):
        self.game_name = game_name
        self.player_id = player_id
        self.seed = seed
        self.game_string = get_game_string(game_name)
        self.game = pyspiel.load_game(self.game_string)
        self.nsims = int(get_game_limits(game_name, load_config())["mcts_simulations"])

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
        raise NotImplementedError("mcts_low is a perfect-information baseline")
