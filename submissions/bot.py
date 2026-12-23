"""Starter bot: plays a uniformly random legal action. Replace act() with a strategy.

A fresh Bot is created for every game. obs["state"] is a private copy of the game
for your seat. Anything your seat cannot see has been resampled, so simulating on it
never reveals hidden information. The helpers in gameapi/ work on every engine:

    import gameapi
    sim = gameapi.copy(obs["state"])
    gameapi.step(sim, action)  # chance events are resolved inside step
    gameapi.is_terminal(sim), gameapi.current_player(sim), gameapi.result(sim, me)
    gameapi.redraw(obs["state"], me)  # another sample of the hidden information
"""

import random


class Bot:
    def __init__(self, game_name, player_id, seed, data_dir):
        """data_dir is this bot's folder. Return within the start time."""
        self.player_id = player_id
        self.rng = random.Random(seed)

    def act(self, obs):
        """Return one of obs["legal_actions"] within the move time."""
        return self.rng.choice(obs["legal_actions"])
