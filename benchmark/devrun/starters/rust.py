"""Starter bot: plays a uniformly random legal action.

A fresh Bot is created for every game. obs['state'] is your seat view (see gameapi/BOT_API.md):
    import gameapi
    sim = gameapi.copy(obs["state"]); gameapi.step(sim, a); gameapi.is_terminal(sim) ...
obs['state'] is a benchpy state (Rust engine): also .observation(seat) (JSON string), .game_info(), .scores().
"""

import random


class Bot:
    def __init__(self, game_name: str, player_id: int, seed: int, data_dir: str):
        """game_name is the benchmark id; data_dir is the submission directory. Must return within init_time_s."""
        self.game_name = game_name
        self.player_id = player_id
        self.rng = random.Random(seed)
        self.data_dir = data_dir

    def act(self, obs: dict) -> int:
        """Return one of obs['legal_actions'] within obs['move_time_s']."""
        return self.rng.choice(obs["legal_actions"])
