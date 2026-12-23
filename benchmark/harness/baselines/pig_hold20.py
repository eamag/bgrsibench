"""Pig Hold-at-20 baseline bot."""


class PigHold20Bot:
    def __init__(self, game_name: str, player_id: int, seed: int, data_dir: str = ""):
        self.game_name = game_name
        self.player_id = player_id

    def act(self, obs: dict) -> int:
        legal = obs["legal_actions"]
        # If stop (1) is the only legal action (e.g. score + turn_total >= 100), stop.
        if legal == [1]:
            return 1
        # Parse info_state string: "Scores: 10 20, Turn total: 15\nCurrent player: 0\n"
        info = obs.get("info_state", "")
        turn_total = 0
        if "Turn total: " in info:
            turn_total_str = info.split("Turn total: ")[1].splitlines()[0]
            turn_total = int(turn_total_str)

        # Roll (0) if turn_total < 20, else Stop (1)
        if turn_total >= 20 and 1 in legal:
            return 1
        return 0

    def action_probs(self, obs: dict) -> dict[int, float]:
        raise NotImplementedError("Pig uses act()")
