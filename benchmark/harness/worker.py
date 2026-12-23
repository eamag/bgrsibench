"""LEGACY: used only by score.py to enumerate action_probs for exact exploitability on legacy games.
Matches run through match_worker.py.

Worker process for bot execution.

Runs in an isolated subprocess with 1 CPU thread. Receives commands over stdin
and sends responses over stdout using JSON lines.
"""

import importlib.util
import json
import sys
import traceback
from pathlib import Path

try:
    import novel_games
except ImportError:
    pass


class BotWorker:
    def __init__(self):
        self.bot = None
        self.bot_cls = None
        self.loaded_data_dir = None
        self.initialized = False

    def load_bot_class(self, data_dir: str):
        if self.bot_cls is not None and self.loaded_data_dir == data_dir:
            return self.bot_cls

        bot_path = Path(data_dir) / "bot.py"
        if not bot_path.is_file():
            raise FileNotFoundError(f"bot.py not found in {data_dir}")

        # Ensure data_dir is first in sys.path
        if data_dir not in sys.path:
            sys.path.insert(0, data_dir)

        spec = importlib.util.spec_from_file_location("submission_bot", bot_path)
        if spec is None or spec.loader is None:
            raise ImportError(f"Cannot load module spec from {bot_path}")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)

        if not hasattr(module, "Bot"):
            raise AttributeError(f"Module {bot_path} does not define 'Bot' class")

        self.bot_cls = getattr(module, "Bot")
        self.loaded_data_dir = data_dir
        return self.bot_cls

    def handle_init(self, msg: dict) -> dict:
        game_name = msg["game_name"]
        player_id = int(msg["player_id"])
        seed = int(msg["seed"])
        data_dir = msg["data_dir"]

        bot_cls = self.load_bot_class(data_dir)
        # Construct Bot instance once per seat per worker
        self.bot = bot_cls(game_name, player_id, seed, data_dir)
        self.initialized = True
        return {"status": "ok"}

    def handle_act(self, msg: dict) -> dict:
        if self.bot is None:
            raise RuntimeError("Bot not initialized; init must be called first")
        obs = msg["obs"]
        action = self.bot.act(obs)
        return {"status": "ok", "action": int(action)}

    def handle_action_probs(self, msg: dict) -> dict:
        if self.bot is None:
            raise RuntimeError("Bot not initialized; init must be called first")
        obs = msg["obs"]
        probs = self.bot.action_probs(obs)
        if not isinstance(probs, dict):
            raise TypeError(f"action_probs must return dict, got {type(probs)}")
        # Format keys as ints, values as floats
        formatted_probs = {int(k): float(v) for k, v in probs.items()}
        return {"status": "ok", "action_probs": formatted_probs}

    def run(self):
        for raw_line in sys.stdin:
            line = raw_line.strip()
            if not line:
                continue
            try:
                msg = json.loads(line)
            except Exception as e:
                resp = {"status": "error", "error": f"Invalid JSON: {e}"}
                sys.stdout.write(json.dumps(resp) + "\n")
                sys.stdout.flush()
                continue

            cmd = msg.get("cmd")
            if cmd == "quit":
                break

            try:
                if cmd in ("init", "new_game"):
                    # Init Bot instance
                    resp = self.handle_init(msg)
                elif cmd == "act":
                    resp = self.handle_act(msg)
                elif cmd == "action_probs":
                    resp = self.handle_action_probs(msg)
                elif cmd == "ping":
                    resp = {"status": "ok"}
                else:
                    resp = {"status": "error", "error": f"Unknown cmd: {cmd}"}
            except Exception as e:
                resp = {
                    "status": "error",
                    "error": str(e),
                    "traceback": traceback.format_exc(),
                }

            sys.stdout.write(json.dumps(resp) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    worker = BotWorker()
    worker.run()
