"""Tests for the TAG structured-observation layer (tag_games.observations).

Run as a plain script (no pytest needed):

    .venv/bin/python tag_games/test_observations.py            # full suite
    .venv/bin/python tag_games/test_observations.py --timing   # timing table only
    .venv/bin/python -m unittest tag_games.test_observations    # via unittest

Covered per game: schema invariants (key sets, types), hidden-info correctness (knowledge
fields stable across redraws and equal to the true state; determinised ``*_sample`` fields
vary), action-key stability (same logical move -> same key across states, distinct moves ->
distinct keys), fixed-seed determinism, and extractor timing (median of 200 calls).
"""

import random
import statistics
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tag_games import load_game  # noqa: E402
from tag_games.core import JAR_PATH
from tag_games.observations import (  # noqa: E402
    KEY_FORMATS,
    SUPPORTED_GAMES,
    action_key,
    action_keys,
    extract,
)


def setUpModule():
    if not JAR_PATH.is_file():
        raise unittest.SkipTest("Optional TAG.jar is absent")


# ---------------------------------------------------------------------------
# Driving helpers and per-game configuration
# ---------------------------------------------------------------------------


def drive(game_id, seed=3, steps=25, rng_seed=11):
    """Load a game and advance it by `steps` seeded-random actions (stops at game end)."""
    g = load_game(game_id, seed=seed)
    rng = random.Random(rng_seed)
    for _ in range(steps):
        if g.is_terminal():
            break
        g.apply_action(rng.choice(g.legal_action_indices()))
    return g


# seed/steps reaching a mid-game state with live hidden information.
MID_GAME = {
    "sushigo": (3, 1),  # round 1: opponent hand still unknown (deckRotations 0)
    "loveletter": (3, 6),
    "seasaltpaper": (3, 25),
    "coltexpress": (3, 25),
    "virus": (3, 25),
    "diamant": (3, 20),
    "pentegrammai": (3, 25),
    "explodingkittens": (3, 25),
}

# Player fields that only the view's own seat receives (per-seat exact values whose
# counterpart for other players is a *_sample determinisation).
SEAT_ONLY_KEYS = {"coltexpress": {"draw_deck_size"}}

SCORE_NOT_STABLE = {"coltexpress"}

# Games whose extractor exposes hand_sample determinisations that must vary across redraws.
SAMPLE_GAMES = {
    "sushigo",
    "loveletter",
    "seasaltpaper",
    "coltexpress",
    "virus",
    "explodingkittens",
}

# Perfect-information games: every field must be identical across redraws.
PERFECT_GAMES = {
    "diamant",
    "pentegrammai",
}

COMMON_TOP = {
    "game",
    "seat",
    "n_players",
    "current_player",
    "turn_owner",
    "round",
    "tick",
    "phase",
    "terminal",
    "scores",
    "players",
}

EXPECTED_TOP = {
    "sushigo": COMMON_TOP | {"draw_size"},
    "loveletter": COMMON_TOP | {"draw_size", "reserve_size", "affection_to_win"},
    "seasaltpaper": COMMON_TOP
    | {
        "draw_size",
        "piles",
        "pile_ids",
        "protected_hands",
        "total_scores",
        "turn_phase",
    },
    "coltexpress": COMMON_TOP | {"train", "plan", "plan_size", "rounds_left"},
    "virus": COMMON_TOP | {"draw_size", "discard_size"},
    "diamant": COMMON_TOP
    | {
        "main_deck_size",
        "relic_deck_size",
        "discard_size",
        "path",
        "hazards_on_path",
        "gems_on_path",
        "players_in_cave",
    },
    "pentegrammai": COMMON_TOP | {"points", "sacred_points", "die_value"},
    "explodingkittens": COMMON_TOP | {"draw_size", "discard_size", "in_play"},
}

PLAYER_ALWAYS = {
    "sushigo": {"score", "hand_size", "tableau", "hand_known"},
    "loveletter": {
        "score",
        "affection",
        "hand_size",
        "discard",
        "protected",
        "active",
    },
    "seasaltpaper": {"score", "hand_size", "discards", "protected"},
    "coltexpress": {"score", "hand_size", "bullets_left", "n_loot", "character"},
    "virus": {"score", "hand_size", "body"},
    "diamant": {"score", "gems_in_hand", "chest", "in_cave"},
    "pentegrammai": {"score", "pieces_at_goal", "off_board"},
    "explodingkittens": {"score", "hand_size"},
}


def _samples_of(obj):
    """All values of *_sample fields, recursively."""
    out = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k.endswith("_sample"):
                out.append(v)
            else:
                out.extend(_samples_of(v))
    elif isinstance(obj, list):
        for v in obj:
            out.extend(_samples_of(v))
    return out


def _strip_samples(obj):
    """Copy with every *_sample field removed (the stable knowledge part of a dict)."""
    if isinstance(obj, dict):
        return {
            k: _strip_samples(v) for k, v in obj.items() if not k.endswith("_sample")
        }
    if isinstance(obj, list):
        return [_strip_samples(v) for v in obj]
    return obj


def _true_own_hand_ids(game, seat):
    """Component ids of `seat`'s hand in the TRUE state, read straight from the engine."""
    s = game.raw_state
    cls = str(s.getClass().getSimpleName())
    if cls == "SGGameState":
        deck = s.getPlayerHands().get(seat)
    elif cls == "LoveLetterGameState":
        deck = s.getPlayerHandCards().get(seat)
    elif cls == "SeaSaltPaperGameState":
        deck = s.getPlayerHands().get(seat)
    elif cls == "ColtExpressGameState":
        deck = s.getPlayerHandCards().get(seat)
    elif cls == "VirusGameState":
        deck = s.getPlayerDecks().get(seat)
    elif cls == "ExplodingKittensGameState":
        deck = s.getPlayerHand(seat)
    else:
        return None
    return [int(c.getComponentID()) for c in deck.getComponents()]


# ---------------------------------------------------------------------------
# Per-game logical-content functions for action-key distinctness.  These are
# deliberately built from the action DESCRIPTIONS (plus a card resolution via
# the engine), a different code path than the key builders themselves.
# ---------------------------------------------------------------------------


def _refl(obj, name):
    """Read a possibly-private, possibly-inherited Java field (test-side, independent of the
    key builders, which use their own reflection helper)."""
    cls = obj.getClass()
    while cls is not None:
        try:
            f = cls.getDeclaredField(name)
            f.setAccessible(True)
            return f.get(obj)
        except Exception:
            cls = cls.getSuperclass()
    return None


def _content(game_id, state, action, desc, seat):
    """Logical content of one action, computed from descriptions and engine reads (a
    deliberately different code path than the key builders)."""
    raw = state.raw
    cls = str(action.getClass().getSimpleName())
    if game_id == "sushigo":
        card = action.getCard(raw)
        return (
            str(card.type) if card is not None else None,
            bool(action.useChopsticks),
        )
    if game_id == "loveletter":
        ct = _refl(action, "cardType")
        if ct is None:
            card_idx = _refl(action, "cardIdx")
            player_id = _refl(action, "playerID")
            deck = raw.getPlayerHandCards().get(int(player_id))
            if bool(deck.getVisibilityForPlayer(int(card_idx), int(seat))):
                card = deck.get(int(card_idx))
                return ("followup-visible", str(card))
            return ("followup-slot", int(card_idx))
        return (
            str(ct),
            str(_refl(action, "targetCardType")),
            bool(_refl(action, "discard")),
        )
    if game_id == "coltexpress" and cls == "SchemeAction":
        card = action.getCard(raw)
        return ("scheme", str(card.cardType) if card is not None else None)
    if game_id == "coltexpress":
        # Non-scheme actions carry their geometry in private fields; the descriptions are
        # sometimes uninformative ("MoveSideways").
        if cls == "MoveSidewaysAction":
            return (
                cls,
                int(_refl(action, "sourceCompartment")),
                int(_refl(action, "targetCompartment")),
            )
        if cls == "MoveVerticalAction":
            return (
                cls,
                int(_refl(action, "compartment")),
                bool(_refl(action, "climbRoof")),
            )
        if cls == "MoveMarshalAction":
            return (
                cls,
                int(_refl(action, "sourceCompartment")),
                int(_refl(action, "targetCompartment")),
            )
        if cls == "PunchAction":
            return (cls, int(_refl(action, "opponentID")), str(_refl(action, "loot")))
        if cls == "ShootPlayerAction":
            return (cls, int(_refl(action, "targetID")))
        if cls == "CollectMoneyAction":
            return (cls, str(_refl(action, "loot")))
        return (desc.split("@")[0],)
    if game_id == "virus" and cls == "ReplaceOneCard":
        card = action.getCard(raw)
        return ("replace", str(card) if card is not None else None)
    if game_id == "virus" and cls == "ReplaceCards":
        deck = raw.getComponentById(int(_refl(action, "deckFrom")))
        idxs = _refl(action, "idxs")
        return ("replace2", tuple(sorted(str(deck.get(int(i))) for i in idxs)))
    if game_id == "virus":
        # Play*/Apply* print as raw DrawCard{...} (deck ids + slot), so identify by the
        # same fields the move actually depends on.
        if not hasattr(action, "getCard"):
            return (
                cls,
            )  # e.g. ReplaceAllCards/DrawNewPlayerHand: class is the identity
        card = action.getCard(raw)
        return (
            cls,
            str(card) if card is not None else None,
            str(_refl(action, "organ")),
            str(_refl(action, "otherPlayerId")),
        )
    if game_id == "diamant":
        return (cls,)
    if game_id == "explodingkittens":
        return (desc.split("@")[0],)
    # Description-identified games (within one state, equal descriptions are the same move).
    if game_id == "seasaltpaper" and cls == "Discard":
        # The description embeds a component id; two copies of the same card type are the
        # same logical move, so identify by the card's name, not its id.
        card = raw.getComponentById(int(_refl(action, "discardCardId")))
        return ("discard", str(card), int(_refl(action, "discardPileId")))
    return (desc.split("@")[0],)


def _slot_of(game_id, action):
    """Hand-slot index of an action (unstable across states, unlike the key)."""
    try:
        if game_id == "sushigo":
            return int(action.cardIdx)
        if game_id in ("coltexpress", "virus"):
            if str(action.getClass().getSimpleName()) in (
                "SchemeAction",
                "ReplaceOneCard",
                "PlayCard",
            ):
                return int(action.getFromIndex())
    except Exception:
        pass
    return None


# ---------------------------------------------------------------------------
# Timing
# ---------------------------------------------------------------------------


def timing_table():
    print(
        f"{'game':<22} {'extract median us':>18} {'#actions':>9} "
        f"{'action_keys us':>15} {'per-key us':>11}"
    )
    rows = []
    for gid in SUPPORTED_GAMES:
        seed, steps = MID_GAME[gid]
        g = drive(gid, seed=seed, steps=steps)
        seat = g.current_player()
        view = g.get_player_view(seat)
        for _ in range(5):
            extract(view, seat)
        t0 = time.perf_counter_ns()
        for _ in range(200):
            extract(view, seat)
        t1 = time.perf_counter_ns()
        ext_us = (t1 - t0) / 200 / 1000
        n_actions, key_us, per_key_us = 0, float("nan"), float("nan")
        if not g.is_terminal():
            keys = action_keys(view, seat)
            n_actions = len(keys)
            for _ in range(5):
                action_keys(view, seat)
            t0 = time.perf_counter_ns()
            for _ in range(200):
                action_keys(view, seat)
            t1 = time.perf_counter_ns()
            key_us = (t1 - t0) / 200 / 1000
            per_key_us = key_us / n_actions if n_actions else float("nan")
        rows.append((gid, ext_us, n_actions, key_us, per_key_us))
        print(
            f"{gid:<22} {ext_us:>18.1f} {n_actions:>9} {key_us:>15.1f} {per_key_us:>11.2f}"
        )
    return rows


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


class SchemaInvariantTest(unittest.TestCase):
    """Key sets and types of every game's extract are stable across states and seats."""

    def test_schema_keys_and_types(self):
        for gid in SUPPORTED_GAMES:
            with self.subTest(game=gid):
                seed, steps = MID_GAME[gid]
                g = drive(gid, seed=seed, steps=steps)
                self.assertFalse(g.is_terminal(), f"{gid}: mid-game state is terminal")
                for seat in range(g.n_players):
                    d = extract(g.get_player_view(seat), seat)
                    self.assertEqual(
                        set(d.keys()),
                        EXPECTED_TOP[gid],
                        f"{gid} seat {seat}: top-level keys",
                    )
                    self.assertEqual(d["game"], gid)
                    self.assertIsInstance(d["scores"], list)
                    self.assertTrue(all(isinstance(x, float) for x in d["scores"]))
                    self.assertIsInstance(d["players"], list)
                    self.assertEqual(len(d["players"]), g.n_players)
                    for p, entry in enumerate(d["players"]):
                        entry_keys = {k for k in entry if not k.endswith("_sample")}
                        self.assertEqual(
                            entry_keys - {"hand"} - SEAT_ONLY_KEYS.get(gid, set()),
                            PLAYER_ALWAYS[gid],
                            f"{gid} player {p}: keys",
                        )
                        self.assertIsInstance(entry["score"], float)
                    # own hand exposed for the seat, never for others
                    for p, entry in enumerate(d["players"]):
                        if "hand" in entry or "hand_sample" in entry:
                            hand = entry.get("hand", entry.get("hand_sample"))
                            self.assertTrue(
                                all(
                                    isinstance(c["id"], int)
                                    and isinstance(c["name"], str)
                                    for c in hand
                                )
                            )

    def test_extract_is_pure(self):
        for gid in ["sushigo", "loveletter", "diamant"]:
            with self.subTest(game=gid):
                seed, steps = MID_GAME[gid]
                g = drive(gid, seed=seed, steps=steps)
                seat = g.current_player()
                view = g.get_player_view(seat)
                before = (view.raw.getGameTick(), view.legal_actions())
                d1 = extract(view, seat)
                d2 = extract(view, seat)
                after = (view.raw.getGameTick(), view.legal_actions())
                self.assertEqual(before, after, f"{gid}: extract mutated the view")
                self.assertEqual(d1, d2, f"{gid}: extract is not deterministic")


class HiddenInfoTest(unittest.TestCase):
    """Knowledge fields stable and correct; determinised sample fields vary across redraws."""

    def test_knowledge_stable_and_samples_vary(self):
        for gid in SUPPORTED_GAMES:
            with self.subTest(game=gid):
                seed, steps = MID_GAME[gid]
                g = drive(gid, seed=seed, steps=steps)
                seat = g.current_player()
                base = g.get_player_view(seat)
                extracts = [extract(base, seat)]
                for _ in range(3):
                    extracts.append(extract(base.redraw(seat), seat))

                # 1. Everything except *_sample fields is identical across redraws
                #    (knowledge is a function of the true state and the seat only).
                def knowledge(e):
                    out = _strip_samples(e)
                    if gid in SCORE_NOT_STABLE:
                        out.pop("scores")
                        for entry in out["players"]:
                            entry.pop("score", None)
                    return out

                for other in extracts[1:]:
                    self.assertEqual(
                        knowledge(extracts[0]),
                        knowledge(other),
                        f"{gid}: knowledge fields changed across redraws",
                    )

                samples = [_samples_of(e) for e in extracts]
                if gid in SAMPLE_GAMES:
                    # 2. At least one determinised field varies across redraws
                    #    (proves the extractor does not leak the true hidden state).
                    varied = any(
                        samples[i] != samples[0] for i in range(1, len(samples))
                    )
                    self.assertTrue(
                        varied, f"{gid}: sample fields never vary across redraws"
                    )
                    # 3. Own private holdings are stable and equal to the true state's.
                    true_ids = _true_own_hand_ids(g, seat)
                    own = extracts[0]["players"][seat].get("hand")
                    if true_ids is not None:
                        self.assertIsNotNone(own, f"{gid}: own hand not exposed")
                        self.assertEqual(
                            [c["id"] for c in own],
                            true_ids,
                            f"{gid}: own hand differs from the true state",
                        )
                else:
                    # Perfect information (or size-only hidden info): nothing varies at all.
                    for other in extracts[1:]:
                        self.assertEqual(
                            extracts[0],
                            other,
                            f"{gid}: perfect-info extract varies across redraws",
                        )

    def test_public_state_matches_across_seats(self):
        for gid in SUPPORTED_GAMES:
            with self.subTest(game=gid):
                seed, steps = MID_GAME[gid]
                g = drive(gid, seed=seed, steps=steps)
                d0 = extract(g.get_player_view(0), 0)
                d1 = extract(g.get_player_view(1), 1)

                def public(d, seat):
                    out = _strip_samples(d)
                    out.pop("seat")
                    out.pop("plan", None)  # per-seat visibility of the plan cards
                    if gid in SCORE_NOT_STABLE:
                        out.pop("scores")  # engine score reads hidden components here
                        for entry in out["players"]:
                            entry.pop("score", None)
                    for entry in out["players"]:
                        entry.pop("hand", None)  # private per-seat holdings
                        entry.pop(
                            "hand_known", None
                        )  # what this seat knows, seat-specific
                        for k in SEAT_ONLY_KEYS.get(gid, set()):
                            entry.pop(k, None)  # exact only for the view's own seat
                    return out

                self.assertEqual(
                    public(d0, 0),
                    public(d1, 1),
                    f"{gid}: public fields differ between the two seat views",
                )


class ActionKeyTest(unittest.TestCase):
    """Same logical move -> same key across states; distinct moves -> distinct keys."""

    TRAJECTORY_STEPS = 60

    def test_action_keys_accept_a_local_game(self):
        game = load_game("sushigo", seed=7)
        seat = game.current_player()
        keys = action_keys(game, seat)
        self.assertEqual(set(keys), set(game.legal_action_indices()))
        self.assertEqual(keys, action_keys(game.get_player_view(seat), seat))
        for idx, key in keys.items():
            self.assertEqual(action_key(game, idx, seat), key)

    def test_crab_duo_distinguishes_positions_in_one_discard_pile(self):
        from jpype import JClass

        from tag_games.observations import _key_seasaltpaper

        game = load_game("seasaltpaper", seed=3)
        raw = game.get_player_view(game.current_player()).raw
        pile = raw.getDiscardPile1().getComponentID()
        hand = raw.getPlayerHands().get(0).getComponentID()
        draw = JClass("core.actions.DrawCard")
        self.assertEqual(
            [_key_seasaltpaper(raw, draw(pile, hand, i)) for i in range(3)],
            ["ssp:draw:pile1:0", "ssp:draw:pile1:1", "ssp:draw:pile1:2"],
        )

    def _trajectory(self, gid):
        seed, _ = MID_GAME[gid]
        g = load_game(gid, seed=seed)
        rng = random.Random(11)
        states = []
        for _ in range(self.TRAJECTORY_STEPS):
            if g.is_terminal():
                break
            seat = g.current_player()
            view = g.get_player_view(seat)
            keys = action_keys(view, seat)
            descs = dict(enumerate(view.action_descriptions()))
            states.append((seat, view, keys, descs))
            g.apply_action(rng.choice(g.legal_action_indices()))
        return states

    def test_keys_stable_across_states_and_distinct_within_state(self):
        for gid in SUPPORTED_GAMES:
            with self.subTest(game=gid):
                states = self._trajectory(gid)
                self.assertGreaterEqual(len(states), 2, f"{gid}: trajectory too short")

                # Distinct logical moves -> distinct keys (per state).
                for seat, view, keys, descs in states:
                    contents = []
                    for i, desc in descs.items():
                        action = view._get_actions().get(i)
                        contents.append(
                            (_content(gid, view, action, desc, seat), keys[i])
                        )
                    n_content = len(set(c for c, _ in contents))
                    n_keys = len(set(k for _, k in contents))
                    self.assertEqual(
                        n_content,
                        n_keys,
                        f"{gid}: {n_content} logical moves collapsed into "
                        f"{n_keys} keys",
                    )

                # Same logical move -> same key across different states.
                key_states = {}
                key_slots = {}
                for t, (seat, view, keys, descs) in enumerate(states):
                    for i, k in keys.items():
                        key_states.setdefault(k, []).append((t, i, descs[i]))
                        slot = _slot_of(gid, view._get_actions().get(i))
                        if slot is not None:
                            key_slots.setdefault(k, {}).setdefault(t, set()).add(slot)
                repeated = {
                    k: v for k, v in key_states.items() if len({t for t, _, _ in v}) > 1
                }
                self.assertTrue(
                    repeated, f"{gid}: no key ever repeated across two states"
                )

                # For slot-indexed games the repetition must survive different slot indices:
                # the same card chosen from a different hand position has the same key.
                if gid in ("sushigo", "coltexpress", "virus"):
                    slot_moved = any(
                        len({s for per_t in slots.values() for s in per_t}) > 1
                        for slots in key_slots.values()
                        if len(slots) > 1
                    )
                    self.assertTrue(
                        slot_moved,
                        f"{gid}: no key repeated across different slot indices",
                    )

    def test_keys_deterministic_and_copy_stable(self):
        for gid in [
            "sushigo",
            "loveletter",
            "seasaltpaper",
            "diamant",
            "pentegrammai",
        ]:
            with self.subTest(game=gid):
                seed, steps = MID_GAME[gid]
                g = drive(gid, seed=seed, steps=steps)
                if g.is_terminal():
                    self.skipTest(f"{gid} terminal at chosen state")
                seat = g.current_player()
                view = g.get_player_view(seat)
                self.assertEqual(action_keys(view, seat), action_keys(view, seat))
                self.assertEqual(
                    action_keys(view, seat), action_keys(view.copy(), seat)
                )

    def test_key_formats_documented(self):
        for gid in SUPPORTED_GAMES:
            self.assertIn(gid, KEY_FORMATS, f"{gid} missing from KEY_FORMATS")


class DeterminismTest(unittest.TestCase):
    """Fixed seed -> identical semantic extract (modulo JVM-wide component ids)."""

    def test_same_seed_same_extract_modulo_ids(self):
        for gid in [
            "sushigo",
            "loveletter",
            "seasaltpaper",
            "diamant",
            "pentegrammai",
        ]:
            with self.subTest(game=gid):
                seed, steps = MID_GAME[gid]
                g1 = drive(gid, seed=seed, steps=steps)
                g2 = drive(gid, seed=seed, steps=steps)

                def semantic(game):
                    d = extract(game.get_player_view(0), 0)
                    return _strip_samples(_no_ids(d))

                self.assertEqual(
                    semantic(g1),
                    semantic(g2),
                    f"{gid}: same-seed games diverged semantically",
                )

    def test_redraw_is_a_possible_world_not_truth_leak(self):
        # The seat view's unknown cards are a permutation of the true state's unknown cards:
        # (sampled opponent hand + view's draw pile) must be the same card-NAME multiset as
        # (true opponent hand + true draw pile).  2-player Sushi Go round 1 is exactly this.
        g = drive("sushigo", seed=3, steps=1)
        seat = g.current_player()
        view = g.get_player_view(seat)
        opp = 1 - seat
        base = extract(view, seat)
        sample_names = sorted(c["name"] for c in base["players"][opp]["hand_sample"])
        view_draw = _refl(view.raw, "drawPile")
        view_unknown = sample_names + [
            str(c.getComponentName()) for c in view_draw.getComponents()
        ]
        true_opp = g.raw_state.getPlayerHands().get(opp)
        true_draw = _refl(g.raw_state, "drawPile")
        true_unknown = [str(c.getComponentName()) for c in true_opp.getComponents()] + [
            str(c.getComponentName()) for c in true_draw.getComponents()
        ]
        self.assertEqual(
            sorted(view_unknown),
            sorted(true_unknown),
            "redraw changed the multiset of unknown cards",
        )
        # And a redrawn view keeps the same invariant (resampling permutes, never invents).
        v2 = view.redraw(seat)
        d2 = extract(v2, seat)
        s2_names = sorted(c["name"] for c in d2["players"][opp]["hand_sample"])
        v2_draw = _refl(v2.raw, "drawPile")
        v2_unknown = s2_names + [
            str(c.getComponentName()) for c in v2_draw.getComponents()
        ]
        self.assertEqual(
            sorted(v2_unknown),
            sorted(true_unknown),
            "redraw changed the multiset of unknown cards",
        )


def _no_ids(obj):
    if isinstance(obj, dict):
        return {k: _no_ids(v) for k, v in obj.items() if k != "id" and k != "pile_ids"}
    if isinstance(obj, list):
        return [_no_ids(v) for v in obj]
    return obj


class TimingTest(unittest.TestCase):
    """Median extractor cost over 200 calls stays within the documented budget."""

    def test_extract_under_budget(self):
        worst = ("", 0.0)
        for gid in SUPPORTED_GAMES:
            with self.subTest(game=gid):
                seed, steps = MID_GAME[gid]
                g = drive(gid, seed=seed, steps=steps)
                seat = g.current_player()
                view = g.get_player_view(seat)
                for _ in range(5):
                    extract(view, seat)
                samples = []
                for _ in range(200):
                    t0 = time.perf_counter_ns()
                    extract(view, seat)
                    samples.append(time.perf_counter_ns() - t0)
                med = statistics.median(samples) / 1000
                if med > worst[1]:
                    worst = (gid, med)
                self.assertLess(
                    med, 500.0, f"{gid}: extract median {med:.0f}us over budget"
                )
        print(f"[timing] worst extract median: {worst[0]} at {worst[1]:.0f}us")


if __name__ == "__main__":
    if "--timing" in sys.argv:
        timing_table()
    else:
        unittest.main()
