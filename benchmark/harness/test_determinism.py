"""Determinism regression test: the same deal must replay bit-identically.

Every engine plays the same small set of games twice through its real referee path -
`engine.run_shard`, i.e. match_worker.py in a subprocess for OpenSpiel and TAG games, the Rust referee for
Rust games - with the identical per-game seed tables (`engine.deal_seeds`, fixed here by one deal id and
one match seed). The two passes must agree on every field of every per-game record except wall-clock ones:
returns, score margin, league score, decision count and any failure. TAG games additionally get a direct
check that the seat views handed out over one deal are the same views twice (see `tag_seat_views`).

Run:  `.venv/bin/python harness/test_determinism.py`                  (about 25 s, exit 1 on a mismatch)
      `.venv/bin/python harness/test_determinism.py tag_loveletter`   (one game)

Why it exists: TAG's `AbstractGameState.copy(playerId)` redraws hidden components from
`redeterminisationRnd`, a `java.util.Random` that the engine creates unseeded (TabletopGames
src/main/java/core/AbstractGameState.java:108) and that every copy re-creates unseeded. Seat views - and so
every determinisation a bot builds from one - differed between replays of the same deal. `TAGAdapter.seat_view`
now seeds that generator from the referee's seeded view RNG, and `TAGAdapter.create_baseline` seeds the TAG
Java players, whose generators were `new Random()` behind a seed they ignored. This test fails without both
and passes with them.

The bots are the harness's baselines (`harness/baselines/`), each constructed from its own HMAC bot
seed. `baseline:osla` is used for the TAG games because it is the shipped rung that reads its observation:
it evaluates every action on a copy of the seat view. Fully time-budgeted rungs (TAG's mcts_low / mcts_high:
BUDGET_TIME with a 20/100 ms budget) are excluded on purpose - a wall-clock search cannot replay.

the eligible TAG cases (sushigo, cantstop, coltexpress, pentegrammai - the seat views round-trip
across JVMs) play with every bot in its own sandboxed process that rebuilds the Kryo seat view on its own JVM;
the excluded ones (seasaltpaper, loveletter, dominion) keep the in-process referee. Each game record says which
path ran ("tag_bot_process"), and the test fails if a case used the wrong one. The process path is opt-in
(BENCH_TAG_BOT_PROCESS=1); without it every TAG case runs in-process on the JVM.

The workers run unsandboxed by default: on macOS the match profile cannot exec an interpreter that sits
behind a symlink, which is how a worktree gets its .venv (a live checkout is unaffected). The sandbox is
orthogonal to determinism - same seeds, same protocol, same code path. DET_USE_SANDBOX=1 keeps it on.
"""

from __future__ import annotations

import hashlib
import json
import os
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from harness import engine  # noqa: E402
from harness.config import get_game_limits  # noqa: E402
from harness.games import get_adapter  # noqa: E402

SEED = 20261201  # match seed; the deal id below is what fixes the seeds, so both passes share them
DEAL = "determinism-regression"
GAMES = int(os.environ.get("DET_GAMES_PER_CASE", "2"))
VIEWS = 3  # seat views sampled per decision by the TAG seat-view section
VIEW_DECISIONS = 100  # decisions per deal sampled there (the whole deal of a card game can be 500+ long)
WALL_CLOCK = {
    "init_s"
}  # round-tripped timings, ignored (any key ending in "_s" is dropped too)

# game, bot for seat A, bot for seat B. Both engines' and TAG's committed baselines.
CASES: tuple[tuple[str, str, str], ...] = (
    ("pentago", "baseline:random", "baseline:mcts_low"),
    ("chess", "baseline:random", "baseline:mcts_low"),
    ("gin_rummy", "baseline:random", "baseline:random"),
    ("harmonies", "baseline:random", "baseline:greedy"),
    ("poker", "baseline:call_station", "baseline:tight_aggressive"),
    ("sushigo", "baseline:random", "baseline:osla"),
    ("seasaltpaper", "baseline:random", "baseline:osla"),
    ("cantstop", "baseline:random", "baseline:cs_policy"),
    ("coltexpress", "baseline:random", "baseline:osla"),
    ("pentegrammai", "baseline:random", "baseline:osla"),
    ("loveletter", "baseline:random", "baseline:osla"),
    ("dominion", "baseline:random", "baseline:osla"),
)


def stable(rec: dict) -> dict:
    """A per-game record without the fields that describe how long things took."""
    return {
        k: v
        for k, v in sorted(rec.items())
        if k not in WALL_CLOCK and not k.endswith("_s")
    }


def _expected_tag_path(game: str) -> bool:
    """Which TAG path this test expects: the out-of-process path for the games whose seat views
    round-trip across JVMs , the in-process referee for the excluded ones - unless
    the env override forces every TAG game in-process."""
    from harness.games.tag_adapter import TAG_BOT_PROCESS_GAMES

    if os.environ.get("BENCH_TAG_BOT_PROCESS", "0") != "1":
        return False
    return game in TAG_BOT_PROCESS_GAMES


def play(game: str, spec_a: str, spec_b: str, indices: list[int]) -> list[dict]:
    """One pass over `indices` through the game's real referee path (a fresh worker per pass)."""
    records, restarts = engine.run_shard(
        game, spec_a, spec_b, indices, SEED, get_game_limits(game), deal=DEAL
    )
    return [
        {"restarts": restarts, **stable(r)}
        for r in sorted(records, key=lambda r: r["g"])
    ]


def _view_rows(view) -> list:
    """Every component of a TAG seat view with its cards, as component ids relative to the view's smallest.

    Component ids come from a JVM-wide counter, so a second game of the same deal in one process numbers the
    same components from a higher base: the shape is what is compared, not the absolute numbers.
    """
    rows = []
    for comp in view.raw.getAllComponents().getComponents():
        try:
            cards = [int(c.getComponentID()) for c in comp.getComponents()]
        except Exception:  # a component that is not a container (token, die, board)
            cards = None
        rows.append([int(comp.getComponentID()), cards])
    base = min(r[0] for r in rows) if rows else 0
    return sorted(
        [i - base, None if cards is None else [c - base for c in cards]]
        for i, cards in rows
    )


def tag_seat_views(game: str) -> list[str]:
    """One hash per seat view (and per redraw of it) that the referee hands out over the same deal.

    The direct check on TAG seat-view determinism: `AbstractGameState.copy(playerId)` resamples hidden
    components from an unseeded `redeterminisationRnd`, so before TAGAdapter.seat_view seeds that generator
    this sequence differed between two passes over one deal for every TAG game - including the ones whose
    baseline happens never to look at its observation, which the table above cannot see.
    """
    adapter = get_adapter(game)
    out = []
    for idx in range(GAMES):
        seeds = engine.deal_seeds(game, DEAL, [idx])[str(idx)]
        state = adapter.new_game(seeds[0])
        view_rng, chooser = random.Random(seeds[1]), random.Random(seeds[2])
        for _ in range(VIEW_DECISIONS):
            if state.is_terminal():
                break
            for _ in range(VIEWS):
                seat = state.current_player()
                view = state.seat_view(seat, view_rng)
                for v in (view, view.redraw(seat)):
                    out.append(
                        hashlib.sha256(json.dumps(_view_rows(v)).encode()).hexdigest()[
                            :16
                        ]
                    )
            state.apply_action(chooser.choice(state.legal_actions()))
    return out


def main(argv: list[str]) -> int:
    # Set here, not at import: test discovery imports this module, and the setting would
    # silently turn off bot sandboxing for the whole suite.
    if os.environ.get("DET_USE_SANDBOX") != "1":
        os.environ.setdefault("BENCH_BOT_NO_SANDBOX", "1")
    wanted = set(argv[1:]) or {g for g, _, _ in CASES}
    cases = [c for c in CASES if c[0] in wanted]
    missing = wanted - {c[0] for c in cases}
    if missing:
        print(f"unknown game(s): {sorted(missing)}; known: {[c[0] for c in CASES]}")
        return 2
    indices = list(range(GAMES))
    failures = 0
    for game, spec_a, spec_b in cases:
        first = play(game, spec_a, spec_b, indices)
        second = play(game, spec_a, spec_b, indices)
        bad_records = [r for r in first + second if r["fa"] or r["fb"]]
        same = first == second
        ok = same and not bad_records
        n_a = [r["n"] for r in first]
        n_b = [r["n"] for r in second]
        print(
            f"{game:18s} {spec_a.split(':')[1]:>6s} vs {spec_b.split(':')[1]:<6s} "
            f"n={n_a}/{n_b} score_a={[r['sa'] for r in first]} identical={same} "
            f"{'OK' if ok else 'MISMATCH'}",
            flush=True,
        )
        for r in bad_records:
            for f in r["fa"] + r["fb"]:
                print(
                    f"    FAILURE game {r['g']} {f['failure_type']}: {f['details'][:200]}"
                )
        if not same:
            for a, b in zip(first, second):
                diff = {
                    k: (a.get(k), b.get(k))
                    for k in a.keys() | b.keys()
                    if a.get(k) != b.get(k)
                }
                if diff:
                    print(f"    game {a['g']} differs on {diff}")
        if get_adapter(game).engine == "tag":
            # the record says which path each game used, and it must be the one this
            # game is eligible for (out of process where the seat view round-trips, in-process for
            # the excluded ones).
            paths = {r["tag_bot_process"] for r in first + second}
            path_ok = paths == {_expected_tag_path(game)}
            ok = ok and path_ok
            views_a, views_b = tag_seat_views(game), tag_seat_views(game)
            views_same = views_a == views_b
            # A hidden-information game must actually resample: a "fix" that froze the views (one seed for
            # every call) would replay just as happily and hide the determinisations bots need.
            varies = (
                len(set(views_a)) > 1 or get_adapter(game).information != "imperfect"
            )
            ok = ok and views_same and varies
            print(
                f"{'':18s} {len(views_a)} seat-view hashes identical={views_same} vary={varies} "
                f"bot_process={sorted(paths)}{' OK' if path_ok else ' WRONG PATH'}",
                flush=True,
            )
            if not views_same:
                first_diff = next(
                    i for i, (x, y) in enumerate(zip(views_a, views_b)) if x != y
                )
                print(f"    first differing seat view: #{first_diff}")
        failures += not ok
    print("ALL_IDENTICAL" if failures == 0 else f"MISMATCHED_CASES={failures}")
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
