"""One fixed public Can't Stop policy shared by the paired engine pilot."""

from __future__ import annotations

import random

HEIGHTS = (2, 4, 6, 8, 10, 12, 10, 8, 6, 4, 2)


class CantStopPolicy:
    def __init__(self, game_name: str, player_id: int, seed: int):
        self.seat = player_id
        self.rng = random.Random(seed)
        self.tag = False

    def act(self, obs: dict) -> int:
        moves = obs["legal_actions"]
        if len(moves) == 1:
            return moves[0]
        state = obs["state"]
        if self.tag:
            from tag_games.observations import action_keys, extract

            keys = action_keys(state)
            board = extract(state, self.seat)
            banked = board["players"][self.seat]["markers"]
            temporary = board["temp_markers"]
        else:
            keys = obs["action_names"]
            board = state.raw.observation_tensor(self.seat)
            banked = board[11 * self.seat : 11 * (self.seat + 1)]
            temporary = board[22:33]

        if "cs:pass" in keys.values():
            gain = sum(
                (temp - old) / height
                for temp, old, height in zip(temporary, banked, HEIGHTS)
                if temp
            )
            topped = any(temp == height for temp, height in zip(temporary, HEIGHTS))
            name = "cs:pass" if topped or gain >= 0.45 else "cs:roll"
            return next(move for move in moves if keys[move] == name)

        def value(move: int) -> float:
            columns = [
                int(col) - 2 for col in keys[move].removeprefix("cs:use:").split("+")
            ]
            gain = sum(1 / HEIGHTS[col] for col in columns)
            closures = sum(
                max(temporary[col], banked[col]) + columns.count(col) == HEIGHTS[col]
                for col in set(columns)
            )
            return gain + closures

        ordered = sorted(moves, key=keys.__getitem__)
        best = max(value(move) for move in ordered)
        return self.rng.choice([move for move in ordered if value(move) == best])
