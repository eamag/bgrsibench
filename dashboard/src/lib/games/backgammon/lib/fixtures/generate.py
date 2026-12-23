"""Write random OpenSpiel backgammon games for spielBackgammon.test.ts.

    python generate.py openspiel.json 40 && bunx prettier --write openspiel.json

Each game stores its actions and a SHA-256 over every position: the observation string, plus legal ids and
action names at decision nodes. The first `full` games also keep the text, to make a mismatch readable.
"""

import hashlib
import json
import random
import sys

import pyspiel


def play(seed: int, full: bool) -> dict:
    game = pyspiel.load_game("backgammon")
    state, rng = game.new_initial_state(), random.Random(seed)
    actions, positions, digest = [], [], hashlib.sha256()
    while not state.is_terminal():
        legal, names = state.legal_actions(), []
        text = state.observation_string(0)
        if not state.is_chance_node():
            player = state.current_player()
            names = [state.action_to_string(player, a) for a in legal]
            digest.update(
                f"{text}{','.join(map(str, legal))}\n{';'.join(names)}\n".encode()
            )
        else:
            digest.update(text.encode())
        if full:
            positions.append(
                {
                    "text": text,
                    "legal": [] if state.is_chance_node() else legal,
                    "names": names,
                }
            )
        action = rng.choice(legal)
        state.apply_action(action)
        actions.append(action)
    out = {
        "actions": actions,
        "final": state.observation_string(0),
        "sha256": digest.hexdigest(),
    }
    if full:
        out["positions"] = positions[:40]
    return out


if __name__ == "__main__":
    path, count = sys.argv[1], int(sys.argv[2])
    with open(path, "w") as f:
        json.dump([play(seed, full=seed < 1) for seed in range(count)], f)
