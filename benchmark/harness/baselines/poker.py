"""Public baselines for Heads-Up No-Limit Texas Hold'em (`poker`).

- random: uniform legal action.
- call_station: always checks or calls (never folds, never raises).
- tight_aggressive: deterministic hand-strength + pot-odds TAG heuristic bot.
"""

from __future__ import annotations

import json
import random
from collections import Counter
from typing import Any

ACTION_FOLD = 0
ACTION_CHECK_CALL = 1


def _snap_bet(legal: list[int], target_chips: int) -> int | None:
    """Closest legal bet/raise action ID to `target_chips`, or None if no raise is legal."""
    raises = [a for a in legal if a >= 2]
    if not raises:
        return None
    desired = target_chips + 1
    return min(raises, key=lambda a: (abs(a - desired), a))


def _preflop_strength(hole_ids: list[int]) -> float:
    """Rough preflop hand strength in [0.0, 1.0] (Chen-inspired)."""
    if len(hole_ids) != 2:
        return 0.4
    r0, s0 = hole_ids[0] >> 2, hole_ids[0] & 3
    r1, s1 = hole_ids[1] >> 2, hole_ids[1] & 3
    hi, lo = (r0, r1) if r0 >= r1 else (r1, r0)
    suited = s0 == s1
    gap = hi - lo

    # High card base (2=0 .. A=12)
    base_map = [1.0, 1.5, 2.0, 2.5, 3.0, 3.5, 4.0, 4.5, 5.0, 6.0, 7.0, 8.0, 10.0]
    score = base_map[hi]
    if hi == lo:
        score = max(5.0, score * 2.0)
    else:
        if suited:
            score += 2.0
        if gap == 1:
            score += 0.5
        elif gap == 2:
            score -= 1.0
        elif gap == 3:
            score -= 2.0
        elif gap == 4:
            score -= 4.0
        else:
            score -= 5.0
        if gap <= 2 and hi < 10:
            score += 1.0
    # Normalize roughly into [0.0, 1.0] (typical range -3..20)
    return max(0.0, min(1.0, (score + 2.0) / 20.0))


def _postflop_strength(hole_ids: list[int], board_ids: list[int]) -> float:
    """Fast heuristic postflop hand strength in [0.0, 1.0]."""
    cards = hole_ids + board_ids
    ranks = sorted([c >> 2 for c in cards], reverse=True)
    suits = [c & 3 for c in cards]
    board_ranks = sorted([c >> 2 for c in board_ids], reverse=True)
    hole_ranks = sorted([c >> 2 for c in hole_ids], reverse=True)

    rc = Counter(ranks)
    brc = Counter(board_ranks)
    sc = Counter(suits)

    counts = sorted(rc.values(), reverse=True)
    max_suit = max(sc.values()) if sc else 0

    # Straight / draw detection
    unique_r = set(ranks)
    if 12 in unique_r:
        unique_r.add(-1)  # wheel ace
    max_run = 0
    for low in range(-1, 9):
        hit = sum(1 for r in range(low, low + 5) if r in unique_r)
        if hit > max_run:
            max_run = hit

    # Made hand categories
    if max_suit >= 5 and max_run >= 5:
        return 0.99
    if counts[0] == 4:
        return 0.97
    if counts[0] == 3 and len(counts) > 1 and counts[1] >= 2:
        return 0.94
    if max_suit >= 5:
        # Check if hole cards contribute to flush
        flush_suit = max(sc.items(), key=lambda kv: kv[1])[0]
        hole_flush = [c >> 2 for c in hole_ids if (c & 3) == flush_suit]
        if hole_flush:
            return 0.85 + 0.006 * max(hole_flush)
        return 0.72
    if max_run >= 5:
        return 0.82
    if counts[0] == 3:
        trip_r = max(r for r, cnt in rc.items() if cnt == 3)
        # Trips on board without hole contribution is weaker
        if brc.get(trip_r, 0) == 3:
            return 0.45 + 0.015 * hole_ranks[0]
        return 0.74 + 0.005 * trip_r
    if counts[0] == 2 and len(counts) > 1 and counts[1] == 2:
        pairs = sorted([r for r, cnt in rc.items() if cnt == 2], reverse=True)
        # Check whether hole cards actually improved the board
        board_pairs = [r for r, cnt in brc.items() if cnt >= 2]
        if len(board_pairs) >= 2 and not any(hr in pairs for hr in hole_ranks):
            return 0.42 + 0.01 * hole_ranks[0]
        return 0.65 + 0.006 * pairs[0]
    if counts[0] == 2:
        pair_r = max(r for r, cnt in rc.items() if cnt == 2)
        if brc.get(pair_r, 0) == 2:
            # Board pair only
            base = 0.28 + 0.012 * hole_ranks[0]
        else:
            top_board = board_ranks[0] if board_ranks else 0
            if pair_r > top_board:
                base = 0.62  # overpair
            elif pair_r == top_board:
                base = 0.56 + 0.004 * hole_ranks[0]  # top pair
            else:
                base = 0.42 + 0.006 * pair_r  # mid/low pair
    else:
        base = 0.14 + 0.012 * hole_ranks[0] + 0.005 * hole_ranks[1]

    # Add draw equity on flop / turn
    if len(board_ids) < 5:
        if max_suit == 4:
            base += 0.14 if len(board_ids) == 3 else 0.08
        if max_run == 4:
            base += 0.10 if len(board_ids) == 3 else 0.05
    return max(0.0, min(0.95, base))


class PokerCallStationBot:
    def __init__(self, game_name: str, player_id: int, seed: int, data_dir: str = ""):
        self.me = int(player_id)

    def act(self, obs: dict[str, Any]) -> int:
        legal = obs["legal_actions"]
        return ACTION_CHECK_CALL if ACTION_CHECK_CALL in legal else legal[0]


class PokerTAGBot:
    def __init__(self, game_name: str, player_id: int, seed: int, data_dir: str = ""):
        self.me = int(player_id)
        self.rng = random.Random(seed)

    def act(self, obs: dict[str, Any]) -> int:
        legal = obs["legal_actions"]
        if len(legal) == 1:
            return legal[0]
        view = json.loads(obs["state"].observation(self.me))
        street = int(view["street_index"])
        hole_ids = view["hole_card_ids"]
        board_ids = view["board_ids"]
        pot = max(1, int(view["pot"]))
        to_call = int(view["to_call"])
        current_bet = int(view["current_bet"])
        bb = max(1, int(view["bb"]))

        strength = (
            _preflop_strength(hole_ids)
            if street == 0
            else _postflop_strength(hole_ids, board_ids)
        )
        # Small deterministic jitter for mild mixed play
        jitter = (self.rng.random() - 0.5) * 0.06
        eff = strength + jitter

        if to_call == 0:
            # First to act or option to check
            if eff >= 0.72:
                target = max(current_bet + bb, int(round(current_bet + 0.75 * pot)))
                a = _snap_bet(legal, target)
                if a is not None:
                    return a
            elif eff >= 0.54 and (street == 0 or self.rng.random() < 0.55):
                target = (
                    3 * bb
                    if street == 0
                    else max(current_bet + bb, int(round(current_bet + 0.5 * pot)))
                )
                a = _snap_bet(legal, target)
                if a is not None:
                    return a
            return ACTION_CHECK_CALL

        # Facing a bet
        pot_odds = to_call / float(pot + to_call)
        if eff >= 0.80:
            # Value raise / 3-bet
            target = max(
                int(view["min_raise_to"]),
                int(round(current_bet + max(to_call, int(0.75 * pot)))),
            )
            a = _snap_bet(legal, target)
            if a is not None:
                return a
            return ACTION_CHECK_CALL
        if eff >= pot_odds + 0.06 or (street == 0 and to_call <= bb and eff >= 0.30):
            return ACTION_CHECK_CALL
        return ACTION_FOLD if ACTION_FOLD in legal else ACTION_CHECK_CALL


POKER_BASELINES = {
    "call_station": PokerCallStationBot,
    "tight_aggressive": PokerTAGBot,
}
