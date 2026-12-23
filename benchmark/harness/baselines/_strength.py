"""Shared knobs for the stronger public baselines (config.toml [harness])."""

from harness.config import get_harness_config, load_config

DEFAULT_MCTS_HIGH_MULTIPLIER = 5


def mcts_high_multiplier() -> int:
    """[harness] mcts_high_multiplier: mcts_high's simulation budget as a multiple of mcts_low's.

    Clamped to at least 2 so the rung is always clearly stronger than mcts_low."""
    try:
        cfg = get_harness_config(load_config())
        m = float(cfg.get("mcts_high_multiplier", DEFAULT_MCTS_HIGH_MULTIPLIER))
    except Exception:
        m = DEFAULT_MCTS_HIGH_MULTIPLIER
    return max(2, int(round(m)))
