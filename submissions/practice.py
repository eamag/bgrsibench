"""Two-seat practice for trusted Python bots. No sandbox or enforced clock."""

import argparse
import json
import random
import sys
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from time import perf_counter


class RandomBot:
    def __init__(self, game_name, player_id, seed, data_dir):
        self.rng = random.Random(seed)

    def act(self, obs):
        return self.rng.choice(obs["legal_actions"])


def load_bot(path, game, seat, seed):
    if path is None:
        return RandomBot(game, seat, seed, "")
    spec = spec_from_file_location(f"player_{seat}", path / "bot.py")
    module = module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module.Bot(game, seat, seed, str(path.resolve()))


def play(adapter, limits, paths, seed, swap=False):
    game = adapter.game_id
    state = adapter.new_game(seed)
    rng = random.Random(seed + 1000)
    seats = ["B", "A"] if swap else ["A", "B"]
    bots = []
    moves = []
    timings = {p: dict(init_ms=0, max_move_ms=0, slow_calls=0) for p in seats}
    report = dict(seed=seed, seats=seats, moves=moves, timings=timings, forfeit=None)

    def loss(player, reason):
        return dict(
            report,
            winner="B" if player == "A" else "A",
            forfeit={"player": player, "reason": reason},
        )

    for seat, player in enumerate(seats):
        start = perf_counter()
        try:
            bots.append(load_bot(paths[player], game, seat, seed * 2 + seat))
        except Exception as exc:
            return loss(player, "init " + type(exc).__name__)
        elapsed = perf_counter() - start
        timings[player].update(
            init_ms=round(elapsed * 1000, 3),
            slow_calls=int(elapsed > limits["init_time_s"]),
        )
    while not state.is_terminal():
        seat = state.current_player()
        player = seats[seat]
        legal = state.legal_actions()
        names = state.action_names()
        obs = {
            "player_id": seat,
            "game_name": game,
            "legal_actions": list(legal),
            "action_names": names.copy(),
            "move_time_s": limits["move_time_s"],
            "state": state.seat_view(seat, rng),
            **state.native_obs(seat),
        }
        start = perf_counter()
        try:
            action = bots[seat].act(obs)
        except Exception as exc:
            return loss(player, "act " + type(exc).__name__)
        elapsed = perf_counter() - start
        timing = timings[player]
        timing["max_move_ms"] = max(timing["max_move_ms"], round(elapsed * 1000, 3))
        timing["slow_calls"] += int(elapsed > limits["move_time_s"])
        if type(action) is not int or action not in legal:
            return loss(player, "illegal action")
        moves.append([seat, action, names[action]])
        state.apply_action(action)
    a, b = state.outcome()
    return dict(report, winner=seats[0] if a > b else seats[1] if b > a else "draw")


def practice_parser():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--games", type=int, default=2)
    parser.add_argument(
        "--json", type=Path, help="Write decisions, timing and forfeits"
    )
    return parser


def run(adapter, limits, paths, parser, args):
    """Run a local series. Each pair repeats one seed with the seats reversed."""
    if args.games < 1 or not 0 <= args.seed < 2**64 - args.games:
        parser.error("Use a positive game count and an unsigned 64-bit seed")
    for path in paths.values():
        if path and not (path / "bot.py").is_file():
            parser.error(f"Missing bot.py in {path}")
    reports = []
    for i in range(args.games):
        result = play(adapter, limits, paths, args.seed + i // 2, i % 2)
        reports.append(result)
        print(
            f"{adapter.game_id} {i + 1}  A seat {i % 2}  winner {result['winner']}  "
            f"{len(result['moves'])} moves  forfeit {result['forfeit'] or 'none'}"
        )
        for player, timing in result["timings"].items():
            print(
                f"  {player}  init {timing['init_ms']} ms  max move {timing['max_move_ms']} ms"
                f"  slow calls {timing['slow_calls']}"
            )
    summary = {}
    for player in ("A", "B"):
        wins = sum(r["winner"] == player for r in reports)
        draws = sum(r["winner"] == "draw" for r in reports)
        forfeits = sum(
            r["forfeit"] is not None and r["forfeit"]["player"] == player
            for r in reports
        )
        slow = sum(r["timings"][player]["slow_calls"] for r in reports)
        points = wins + draws / 2
        by_seat = []
        for seat in (0, 1):
            games = [r for r in reports if r["seats"][seat] == player]
            seat_points = sum(
                0.5 if r["winner"] == "draw" else int(r["winner"] == player)
                for r in games
            )
            by_seat.append(dict(seat=seat, games=len(games), points=seat_points))
        summary[player] = dict(
            by_seat=by_seat,
            wins=wins,
            draws=draws,
            losses=len(reports) - wins - draws,
            points=points,
            forfeits=forfeits,
            slow_calls=slow,
        )
        print(
            f"{player}  {points:g}/{len(reports)} points  {wins} wins  {draws} draws  "
            f"{forfeits} forfeits  {slow} slow calls  "
            + "  ".join(
                f"seat {r['seat']} {r['points']:g}/{r['games']}" for r in by_seat
            )
        )
    if args.json:
        report = dict(game=adapter.game_id, summary=summary, games=reports)
        args.json.write_text(json.dumps(report, indent=2) + "\n")
    return int(any(r["forfeit"] for r in reports))


def starter_adapter(config):
    if config["engine"] == "openspiel":
        from harness.games.openspiel_adapter import OpenSpielAdapter

        return OpenSpielAdapter(config["key"], config)
    if config["engine"] == "rust":
        from harness.games.rust_adapter import RustAdapter

        return RustAdapter(config["key"], config)
    raise ValueError(f"Unknown engine {config['engine']}")


if __name__ == "__main__":
    root = Path(__file__).resolve().parent
    parser = practice_parser()
    args = parser.parse_args()
    config = json.loads((root / "game.json").read_text())
    # None keeps player B on the built-in random opponent when bot.py changes.
    paths = {"A": root, "B": None}
    sys.exit(run(starter_adapter(config), config, paths, parser, args))
