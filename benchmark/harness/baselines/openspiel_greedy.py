"""greedy baseline for OpenSpiel perfect-information games: one-step lookahead.

pyspiel (2.0.2) exposes no per-game heuristic score mid-game, so the greedy rung scores each legal move
by the engine's terminal returns when the move ends the game (win/draw now) and 0 otherwise, with random
tie-breaks. It is deliberately cheap (about 1 ms per move) and sits between random and mcts_low in the
public ladder; on games without immediate terminal moves it is close to random, which is why the ladder
also carries mcts_high as the informative stronger rung.
"""

import math
import random

import pyspiel

from harness.config import get_game_string


class OpenSpielGreedyBot:
    def __init__(self, game_name: str, player_id: int, seed: int, data_dir: str = ""):
        self.game_name = game_name
        self.player_id = int(player_id)
        self.seed = int(seed)
        self.rng = random.Random(seed)
        self.game_string = get_game_string(game_name)
        self.game = pyspiel.load_game(self.game_string)

    def act(self, obs: dict) -> int:
        state = self.game.new_initial_state()
        for a in obs["history"]:
            state.apply_action(a)
        legal = list(obs["legal_actions"])
        best, best_v = [], -math.inf
        for a in legal:
            child = state.clone()
            child.apply_action(a)
            v = float(child.returns()[self.player_id]) if child.is_terminal() else 0.0
            if v > best_v + 1e-9:
                best, best_v = [a], v
            elif abs(v - best_v) <= 1e-9:
                best.append(a)
        return self.rng.choice(best)

    def action_probs(self, obs: dict) -> dict[int, float]:
        raise NotImplementedError("greedy is a perfect-information baseline")
