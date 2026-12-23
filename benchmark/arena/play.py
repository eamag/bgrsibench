"""A small referee for checks and sparring, over the harness's own game adapters and seat views.

It builds the same observation the real referees build. It is not a scoring referee: seeds here are public.
"""

from __future__ import annotations

import random
import time
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from arena import host

BENCHMARK = Path(__file__).resolve().parents[1]
REPO = BENCHMARK.parent


class ArenaError(Exception):
    pass


def games_table() -> dict[str, dict]:
    with open(REPO / "submissions" / "games.toml", "rb") as f:
        return {k: v for k, v in tomllib.load(f).items() if isinstance(v, dict)}


def game_entry(game: str) -> dict:
    table = games_table()
    if game in table:
        return table[game]
    from harness.config import GAME_INFO

    if GAME_INFO.get(game, {}).get("engine") == "tag":
        raise ArenaError(
            f"{game} is a TAG game: WASM bots are not supported (seat views are Java Kryo objects)"
        )
    raise ArenaError(f"unknown game {game!r}; released games: {', '.join(table)}")


def load_game(game: str):
    """(adapter, limits). Raises ArenaError when the engine is not installed."""
    game_entry(game)
    try:
        from harness.config import get_game_limits
        from harness.games import get_adapter

        return get_adapter(game), get_game_limits(game)
    except Exception as e:
        raise ArenaError(
            f"game engine for {game} is unavailable: {type(e).__name__}: {e}"
        ) from e


def legal_and_names(state) -> tuple[list[int], list[str]]:
    legal = [int(a) for a in state.legal_actions()]
    names = state.action_names()
    return legal, [str(names[a]) for a in legal]


def observation(
    adapter, limits: dict, state, seat: int, view_rng: random.Random
) -> tuple[bytes, list[int]]:
    legal, names = legal_and_names(state)
    if adapter.engine == "openspiel":
        envelope = {
            "player_id": seat,
            "game_name": adapter.game_id,
            "legal_actions": legal,
            "action_names": dict(zip(legal, names)),
            "move_time_s": float(limits["move_time_s"]),
            **state.native_obs(seat),
        }
        return host.encode_openspiel(envelope), legal
    view = state.seat_view(seat, view_rng)
    return host.encode_rust(
        adapter.game_id, seat, view.engine_state_json(), legal, names
    ), legal


@dataclass
class Player:
    name: str
    module: object | None = None  # None: uniformly random
    latencies: list[float] = field(default_factory=list)
    fuel: list[int] = field(default_factory=list)


class Seat:
    def __init__(self, player: Player, seed: int, limits: dict):
        self.player = player
        self.rng = random.Random(seed)
        self.move_time_s = float(limits["move_time_s"])
        self.bot = None
        if player.module is not None:
            init_time_s = float(limits.get("init_time_s", 5.0))
            start = time.perf_counter()
            self.bot = host.Bot(player.module, seed, init_time_s)
            if time.perf_counter() - start > init_time_s:
                raise host.BotFault("timeout", f"init exceeded {init_time_s}s")

    def choose(self, obs: bytes, legal: list[int]) -> int:
        """An action id. The time limit is judged as the referee judges it. Raises host.BotFault."""
        if self.bot is None:
            return self.rng.choice(legal)
        start = time.perf_counter()
        index = self.bot.decide(obs, len(legal), self.move_time_s)
        took = time.perf_counter() - start
        if took > self.move_time_s:
            raise host.BotFault(
                "timeout", f"decision took {took:.4f}s, limit {self.move_time_s}s"
            )
        self.player.latencies.append(took)
        self.player.fuel.append(self.bot.fuel_used)
        return legal[index]


def play_game(adapter, limits: dict, players: list[Player], seed: int) -> dict:
    """`players[seat]`. A fault forfeits the game, as with the real referee."""
    state = adapter.new_game(seed)
    view_rng = random.Random(seed + 1)
    actions: list[int] = []
    record = {
        "seed": seed,
        "players": [p.name for p in players],
        "actions": actions,
        "failure": None,
    }

    def forfeit(seat: int, fault: host.BotFault) -> dict:
        record["failure"] = {
            "seat": seat,
            "player": players[seat].name,
            "failure_type": fault.kind,
            "details": fault.message,
            "move": len(actions),
        }
        record["outcome"] = [0.0, 1.0] if seat == 0 else [1.0, 0.0]
        return record

    seats = []
    for seat, player in enumerate(players):
        try:
            seats.append(Seat(player, seed * 2 + seat + 1, limits))
        except host.BotFault as e:
            return forfeit(seat, e)
    while not state.is_terminal():
        seat = state.current_player()
        obs, legal = observation(adapter, limits, state, seat, view_rng)
        try:
            action = seats[seat].choose(obs, legal)
        except host.BotFault as e:
            return forfeit(seat, e)
        state.apply_action(action)
        actions.append(action)
    record["outcome"] = [float(x) for x in state.outcome()]
    return record


def positions(
    adapter, limits: dict, games: int, seed: int
) -> list[list[tuple[bytes, list[int], int]]]:
    """Random playouts: per game, (observation for the seat to move, legal actions, seat)."""
    out = []
    for g in range(games):
        state = adapter.new_game(seed + g)
        rng = random.Random(seed + g)
        line = []
        while not state.is_terminal():
            seat = state.current_player()
            obs, legal = observation(adapter, limits, state, seat, rng)
            line.append((obs, legal, seat))
            state.apply_action(rng.choice(legal))
        out.append(line)
    return out


def indistinguishable_positions(adapter, limits: dict, seed: int, count: int):
    """Pairs of observations from two true states that the seat to move cannot tell apart, for imperfect-
    information games. The second state redraws everything that seat has not seen."""
    state = adapter.new_game(seed)
    rng = random.Random(seed)
    pairs = []
    while not state.is_terminal() and len(pairs) < count:
        seat = state.current_player()
        view_seed = rng.getrandbits(32)
        legal, names = legal_and_names(state)
        first, _ = observation(adapter, limits, state, seat, random.Random(view_seed))
        if adapter.engine == "openspiel":
            from gameapi.openspiel import resample_seat_view

            other = adapter.new_game(seed)
            other.state = resample_seat_view(
                state.state, seat, random.Random(view_seed + 1)
            )
            other.history = list(state.history)
            hidden_changed = str(other.state) != str(state.state)
        else:
            other = type(state).__new__(type(state))
            other.st, other.n = state.st.seat_view(seat, view_seed + 1), state.n
            hidden_changed = (
                other.st.engine_state_json() != state.st.engine_state_json()
            )
        if hidden_changed and legal_and_names(other) == (legal, names):
            second, _ = observation(
                adapter, limits, other, seat, random.Random(view_seed)
            )
            pairs.append((first, second, legal))
        state.apply_action(rng.choice(legal))
    return pairs
