"""Alpha-Beta baseline ladder for Breakthrough (5x5, 6x6, 8x8).

Implements iterative deepening, move ordering (TT move, winning moves, captures, advancement),
transposition table, seeded root tie-breaking, and a fixed node budget per move.
"""

import random
from typing import Any


class BreakthroughFastEngine:
    def __init__(self, rows: int, cols: int):
        self.R = rows
        self.C = cols
        self.WIN_MASK_B = ((1 << cols) - 1) << ((rows - 1) * cols)
        self.WIN_MASK_W = (1 << cols) - 1
        self.RANK_MASKS = [((1 << cols) - 1) << (r * cols) for r in range(rows)]
        self.ADV_B = [r for r in range(rows) for _ in range(cols)]
        self.ADV_W = [rows - 1 - r for r in range(rows) for _ in range(cols)]

        self.moves_b = [[] for _ in range(rows * cols)]
        self.moves_w = [[] for _ in range(rows * cols)]
        self._init_moves()

    def _init_moves(self):
        R, C = self.R, self.C
        for r in range(R):
            for c in range(C):
                idx = r * C + c
                # Black (p0)
                if r + 1 < R:
                    # dl (dir 0)
                    if c > 0:
                        to_idx = (r + 1) * C + (c - 1)
                        self.moves_b[idx].append(
                            (
                                to_idx,
                                ((idx * 6 + 0) * 2 + 0),
                                ((idx * 6 + 0) * 2 + 1),
                                True,
                            )
                        )
                    # d (dir 1)
                    to_idx = (r + 1) * C + c
                    self.moves_b[idx].append(
                        (to_idx, ((idx * 6 + 1) * 2 + 0), None, False)
                    )
                    # dr (dir 2)
                    if c + 1 < C:
                        to_idx = (r + 1) * C + (c + 1)
                        self.moves_b[idx].append(
                            (
                                to_idx,
                                ((idx * 6 + 2) * 2 + 0),
                                ((idx * 6 + 2) * 2 + 1),
                                True,
                            )
                        )
                # White (p1)
                if r - 1 >= 0:
                    # ul (dir 3)
                    if c > 0:
                        to_idx = (r - 1) * C + (c - 1)
                        self.moves_w[idx].append(
                            (
                                to_idx,
                                ((idx * 6 + 3) * 2 + 0),
                                ((idx * 6 + 3) * 2 + 1),
                                True,
                            )
                        )
                    # u (dir 4)
                    to_idx = (r - 1) * C + c
                    self.moves_w[idx].append(
                        (to_idx, ((idx * 6 + 4) * 2 + 0), None, False)
                    )
                    # ur (dir 5)
                    if c + 1 < C:
                        to_idx = (r - 1) * C + (c + 1)
                        self.moves_w[idx].append(
                            (
                                to_idx,
                                ((idx * 6 + 5) * 2 + 0),
                                ((idx * 6 + 5) * 2 + 1),
                                True,
                            )
                        )

    def initial_board(self) -> tuple[int, int]:
        b = 0
        w = 0
        R, C = self.R, self.C
        for r in range(R):
            for c in range(C):
                idx = r * C + c
                if r == 0 or (R >= 6 and r == 1):
                    b |= 1 << idx
                elif r == (R - 1) or (R >= 6 and r == (R - 2)):
                    w |= 1 << idx
        return b, w

    def replay_history(self, history: list[int]) -> tuple[int, int]:
        b, w = self.initial_board()
        row_offsets = [1, 1, 1, -1, -1, -1]
        col_offsets = [-1, 0, 1, -1, 0, 1]
        C = self.C
        for p, act in enumerate(history):
            player = p % 2
            cap = act & 1
            tmp = act >> 1
            d = tmp % 6
            f_idx = tmp // 6
            fr, fc = f_idx // C, f_idx % C
            tr = fr + row_offsets[d]
            tc = fc + col_offsets[d]
            t_idx = tr * C + tc
            if player == 0:
                b = (b ^ (1 << f_idx)) | (1 << t_idx)
                if cap:
                    w &= ~(1 << t_idx)
            else:
                w = (w ^ (1 << f_idx)) | (1 << t_idx)
                if cap:
                    b &= ~(1 << t_idx)
        return b, w

    def evaluate(self, b: int, w: int, player: int) -> float:
        mat_b = b.bit_count()
        mat_w = w.bit_count()
        adv_b = sum(r * (b & self.RANK_MASKS[r]).bit_count() for r in range(self.R))
        adv_w = sum(
            (self.R - 1 - r) * (w & self.RANK_MASKS[r]).bit_count()
            for r in range(self.R)
        )
        diff = (mat_b - mat_w) * 10.0 + (adv_b - adv_w)
        return diff if player == 0 else -diff

    def generate_moves(self, b: int, w: int, player: int):
        occ = b | w
        moves = []
        if player == 0:
            for idx in range(self.R * self.C):
                if b & (1 << idx):
                    for to_idx, a_reg, a_cap, is_diag in self.moves_b[idx]:
                        if not (occ & (1 << to_idx)):
                            win = 1 if (1 << to_idx) & self.WIN_MASK_B else 0
                            moves.append(
                                (win, 0, self.ADV_B[to_idx], a_reg, idx, to_idx, 0)
                            )
                        elif is_diag and (w & (1 << to_idx)):
                            win = 1 if (1 << to_idx) & self.WIN_MASK_B else 0
                            moves.append(
                                (win, 2, self.ADV_B[to_idx], a_cap, idx, to_idx, 1)
                            )
        else:
            for idx in range(self.R * self.C):
                if w & (1 << idx):
                    for to_idx, a_reg, a_cap, is_diag in self.moves_w[idx]:
                        if not (occ & (1 << to_idx)):
                            win = 1 if (1 << to_idx) & self.WIN_MASK_W else 0
                            moves.append(
                                (win, 0, self.ADV_W[to_idx], a_reg, idx, to_idx, 0)
                            )
                        elif is_diag and (b & (1 << to_idx)):
                            win = 1 if (1 << to_idx) & self.WIN_MASK_W else 0
                            moves.append(
                                (win, 2, self.ADV_W[to_idx], a_cap, idx, to_idx, 1)
                            )
        return moves


class BreakthroughABBot:
    """Alpha-beta baseline for Breakthrough with fixed node budget."""

    def __init__(
        self,
        game_name: str,
        player_id: int,
        seed: int,
        data_dir: str = "",
        node_budget: int = 100,
    ):
        self.game_name = game_name
        self.player_id = player_id
        self.seed = seed
        self.node_budget = node_budget

        if game_name == "breakthrough5":
            rows, cols = 5, 5
        elif game_name == "breakthrough6":
            rows, cols = 6, 6
        else:
            rows, cols = 8, 8

        self.engine = BreakthroughFastEngine(rows, cols)
        self.rng = random.Random(seed)
        self.tt: dict[tuple[int, int, int], tuple[int, int, float, int]] = {}
        self.nodes = 0

    def search_root(self, b: int, w: int, player: int, legal_actions: list[int]) -> int:
        if len(legal_actions) == 1:
            return legal_actions[0]

        self.nodes = 0
        best_overall_action = legal_actions[0]

        # Initial move ordering with deterministic seed tie-breaking
        raw_moves = self.engine.generate_moves(b, w, player)
        self.rng.shuffle(raw_moves)
        raw_moves.sort(key=lambda m: (m[0], m[1], m[2]), reverse=True)

        for depth in range(1, 25):
            try:
                score, action = self._negamax_root(b, w, player, depth, raw_moves)
                if action is not None:
                    best_overall_action = action
                if score >= 90000.0 or score <= -90000.0:
                    break
            except Exception:
                break
            if self.nodes >= self.node_budget:
                break

        return best_overall_action

    def _negamax_root(self, b: int, w: int, player: int, depth: int, raw_moves):
        self.nodes += 1
        if self.nodes >= self.node_budget:
            raise Exception("BudgetExceeded")

        best_score = -999999.0
        best_moves = []
        alpha = -999999.0
        beta = 999999.0

        for win, cap_flag, adv, act, f_idx, t_idx, cap in raw_moves:
            if player == 0:
                nb = (b ^ (1 << f_idx)) | (1 << t_idx)
                nw = (w & ~(1 << t_idx)) if cap else w
                if (nb & self.engine.WIN_MASK_B) or nw == 0:
                    val = 100000.0
                else:
                    val = -self._negamax(nb, nw, 1, depth - 1, -beta, -alpha)
            else:
                nw = (w ^ (1 << f_idx)) | (1 << t_idx)
                nb = (b & ~(1 << t_idx)) if cap else b
                if (nw & self.engine.WIN_MASK_W) or nb == 0:
                    val = 100000.0
                else:
                    val = -self._negamax(nb, nw, 0, depth - 1, -beta, -alpha)

            if val > best_score:
                best_score = val
                best_moves = [act]
            elif val == best_score:
                best_moves.append(act)
            alpha = max(alpha, val)

        chosen = self.rng.choice(best_moves) if best_moves else raw_moves[0][3]
        return best_score, chosen

    def _negamax(
        self, b: int, w: int, player: int, depth: int, alpha: float, beta: float
    ) -> float:
        self.nodes += 1
        if self.nodes >= self.node_budget:
            raise Exception("BudgetExceeded")

        tt_key = (b, w, player)
        tt_entry = self.tt.get(tt_key)
        tt_move = None
        if tt_entry is not None:
            tt_depth, tt_flag, tt_score, tt_move = tt_entry
            if tt_depth >= depth:
                if tt_flag == 0:
                    return tt_score
                elif tt_flag == 1:
                    if tt_score >= beta:
                        return tt_score
                    alpha = max(alpha, tt_score)
                elif tt_flag == 2:
                    if tt_score <= alpha:
                        return tt_score
                    beta = min(beta, tt_score)
                if alpha >= beta:
                    return tt_score

        if depth == 0:
            return self.engine.evaluate(b, w, player)

        raw_moves = self.engine.generate_moves(b, w, player)
        if not raw_moves:
            return -100000.0

        for m in raw_moves:
            if m[0]:  # Win
                return 100000.0

        def sort_key(m):
            act = m[3]
            is_tt = 10 if act == tt_move else 0
            return (is_tt, m[0], m[1], m[2])

        raw_moves.sort(key=sort_key, reverse=True)
        best_score = -999999.0
        best_action = raw_moves[0][3]
        orig_alpha = alpha

        for win, cap_flag, adv, act, f_idx, t_idx, cap in raw_moves:
            if player == 0:
                nb = (b ^ (1 << f_idx)) | (1 << t_idx)
                nw = (w & ~(1 << t_idx)) if cap else w
                if (nb & self.engine.WIN_MASK_B) or nw == 0:
                    val = 100000.0
                else:
                    val = -self._negamax(nb, nw, 1, depth - 1, -beta, -alpha)
            else:
                nw = (w ^ (1 << f_idx)) | (1 << t_idx)
                nb = (b & ~(1 << t_idx)) if cap else b
                if (nw & self.engine.WIN_MASK_W) or nb == 0:
                    val = 100000.0
                else:
                    val = -self._negamax(nb, nw, 0, depth - 1, -beta, -alpha)

            if val > best_score:
                best_score = val
                best_action = act
            alpha = max(alpha, val)
            if alpha >= beta:
                break

        flag = 2 if best_score <= orig_alpha else (1 if best_score >= beta else 0)
        self.tt[tt_key] = (depth, flag, best_score, best_action)
        return best_score

    def act(self, obs: dict[str, Any]) -> int:
        legal = obs["legal_actions"]
        if not legal:
            return 0
        if len(legal) == 1:
            return legal[0]
        history = obs.get("history", [])
        b, w = self.engine.replay_history(history)
        cur_player = obs.get("player_id", 0)
        return self.search_root(b, w, cur_player, legal)

    def action_probs(self, obs: dict[str, Any]) -> dict[int, float]:
        raise NotImplementedError("Breakthrough uses act()")


class BreakthroughABLowBot(BreakthroughABBot):
    """Alpha-beta baseline with 100 node budget."""

    def __init__(self, game_name: str, player_id: int, seed: int, data_dir: str = ""):
        super().__init__(game_name, player_id, seed, data_dir=data_dir, node_budget=100)
