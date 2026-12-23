"""Statistical confidence intervals (Wilson score and normal-approximation intervals).

Score convention
----------------
A league game scores 1 (win), 0.5 (draw) and 0 (loss).  ``wilson_score_interval`` is a binomial
proportion interval, so it is applied to that *score* as if it were a count of successes out of
``n``: a draw contributes half a success.  This is conservative, never anti-conservative.  If
``p`` is the mean score and ``p_d`` the draw probability, the true variance of one game's score is
``p (1 - p) - 0.25 * p_d``, while the binomial formula assumes ``p (1 - p)``.  The Wilson interval
therefore overstates the variance by ``0.25 * p_d`` (about 28% too wide at 40% draws).  Read a
Wilson interval on a 1/0.5/0 score as an upper bound on the uncertainty.

Both interval functions honour their ``confidence`` argument (two-sided, normal quantile).
"""

import math
import warnings
from statistics import NormalDist


def _z_value(confidence: float) -> float:
    """Two-sided normal critical value for a confidence level in (0, 1)."""
    if not 0.0 < confidence < 1.0:
        raise ValueError(f"confidence must be in (0, 1), got {confidence!r}")
    return NormalDist().inv_cdf(0.5 + confidence / 2.0)


def wilson_score_interval(
    wins: float, n: int, confidence: float = 0.95
) -> tuple[float, float]:
    """Wilson score interval for a binomial proportion or a mean 1/0.5/0 score.

    ``wins`` may be fractional (draws count 0.5), see the module docstring.  The interval is
    non-degenerate for ``n == 1``; for ``n <= 0`` it returns ``(0.0, 0.0)``.
    """
    if n <= 0:
        return (0.0, 0.0)
    z = _z_value(confidence)
    p = wins / n
    denominator = 1.0 + (z * z) / n
    centre_adjusted_probability_estimate = (p + (z * z) / (2.0 * n)) / denominator
    adjusted_standard_deviation = (
        math.sqrt((p * (1.0 - p) + (z * z) / (4.0 * n)) / n) / denominator
    )
    lower_bound = max(
        0.0, centre_adjusted_probability_estimate - z * adjusted_standard_deviation
    )
    upper_bound = min(
        1.0, centre_adjusted_probability_estimate + z * adjusted_standard_deviation
    )
    return (lower_bound, upper_bound)


def mean_confidence_interval(
    values: list[float], confidence: float = 0.95
) -> tuple[float, float, float]:
    """Sample mean and two-sided normal-approximation confidence interval at ``confidence``.

    ``n == 1``: the sample variance is undefined, so the interval is not identified.  Return
    ``(mean, nan, nan)`` and emit a ``RuntimeWarning`` instead of the old zero-width
    ``(mean, mean, mean)``, which silently claimed perfect certainty from one observation.
    ``n == 0``: return ``(nan, nan, nan)`` with the same warning.
    """
    n = len(values)
    if n == 0:
        warnings.warn(
            "mean_confidence_interval: empty sample; returning NaN bounds",
            RuntimeWarning,
            stacklevel=2,
        )
        nan = float("nan")
        return (nan, nan, nan)
    mean = sum(values) / n
    if n == 1:
        warnings.warn(
            "mean_confidence_interval: n == 1, the interval is undefined; returning NaN bounds",
            RuntimeWarning,
            stacklevel=2,
        )
        return (mean, float("nan"), float("nan"))
    variance = sum((x - mean) ** 2 for x in values) / (n - 1)
    std_err = math.sqrt(variance / n)
    z = _z_value(confidence)
    return (mean, mean - z * std_err, mean + z * std_err)
