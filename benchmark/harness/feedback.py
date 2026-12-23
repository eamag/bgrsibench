"""Development-feedback helpers shared by local_eval.py, eval_server.py and score.py .

Why (the benchmark's own evidence, experiments/feedback/): across 64 builds, agents claimed a mean
win rate of 89.7% vs mcts_low while actually scoring 27.0% vs a held-out PlannerAgent. For claims >= 90% the
claimed win rate's Spearman correlation with true strength collapses from 0.785 to 0.449, while the claimed
score MARGIN keeps rho = 0.928. So any win rate at or above SATURATION_RATE gets an explicit warning that
quotes the margin on the same line, steering agents to the informative signal.
"""

from __future__ import annotations

from typing import Any

# Win rates at or above this are saturated: wins are capped, so differences between strong bots compress
# into a few percent of win rate while the margin keeps resolving them.
SATURATION_RATE = 0.90


def saturation_warning(baseline_name: str, summary: dict[str, Any]) -> str | None:
    """The one-line saturation warning for one baseline row, or None when the win rate is below 90%.

    The margin is quoted on the same line: with the win rate capped it is the informative signal."""
    wr = float(summary.get("win_rate_a", 0.0))
    if wr < SATURATION_RATE:
        return None
    margin = float(summary.get("mean_score_margin_a", 0.0))
    return (
        f"SATURATION WARNING: win rate vs {baseline_name} is {wr * 100:.1f}% "
        f"(>= {SATURATION_RATE * 100:.0f}%): win rate is saturated and no longer separates strong bots. "
        f"The informative signal here is the margin: mean score margin vs {baseline_name} is {margin:+.2f}."
    )


def smoke_games_count(config: dict[str, Any] | None = None) -> int:
    """[harness] smoke_games: games of the admission smoke game vs baseline:random (default 2)."""
    if config is None:
        from harness.config import load_config

        try:
            config = load_config()
        except Exception:
            return 2
    try:
        n = int(config.get("harness", {}).get("smoke_games", 2))
    except Exception:
        n = 2
    return max(0, n)
