"""Uniform random baseline bot for"""

import random


class RandomBot:
    def __init__(self, game_name: str, player_id: int, seed: int, data_dir: str = ""):
        self.game_name = game_name
        self.player_id = player_id
        self.rng = random.Random(seed)

    def act(self, obs: dict) -> int:
        legal = obs["legal_actions"]
        return self.rng.choice(legal)

    def action_probs(self, obs: dict) -> dict[int, float]:
        legal = obs["legal_actions"]
        p = 1.0 / len(legal)
        return {int(a): p for a in legal}
