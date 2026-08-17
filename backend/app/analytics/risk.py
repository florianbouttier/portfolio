"""Risk-distribution calculations independent of data ingestion."""

from __future__ import annotations

from statistics import NormalDist

import numpy as np

STANDARD_NORMAL = NormalDist()


def distribution_stats(
    name: str,
    returns: list[float],
    confidence_levels: list[float],
) -> dict[str, object]:
    clean = [float(value) for value in returns if np.isfinite(value)]
    if not clean:
        return {
            "name": name,
            "sample_size": 0,
            "mean_return": 0.0,
            "std_dev": 0.0,
            "min_return": 0.0,
            "max_return": 0.0,
            "skewness": 0.0,
            "tail": [],
        }

    values = np.array(clean, dtype=np.float64)
    mean = float(np.mean(values))
    std_dev = float(np.std(values, ddof=1)) if len(clean) > 1 else 0.0
    centered = values - mean
    skewness = (
        float(np.mean(np.power(centered / std_dev, 3)))
        if std_dev > 1e-12 and len(clean) > 2
        else 0.0
    )
    losses = -values

    tail_rows: list[dict[str, float]] = []
    for confidence in confidence_levels:
        clamped = min(max(float(confidence), 0.500001), 0.999999)
        z_score = STANDARD_NORMAL.inv_cdf(clamped)
        pdf = STANDARD_NORMAL.pdf(z_score)
        normal_var = -mean + std_dev * z_score
        normal_tvar = -mean + std_dev * pdf / (1.0 - clamped) if std_dev > 0 else -mean
        historical_var = float(np.quantile(losses, clamped))
        tail_losses = losses[losses >= historical_var]
        historical_tvar = float(np.mean(tail_losses)) if tail_losses.size > 0 else historical_var
        tail_rows.append(
            {
                "confidence": clamped,
                "z_score": z_score,
                "normal_var": normal_var,
                "normal_tvar": normal_tvar,
                "historical_var": historical_var,
                "historical_tvar": historical_tvar,
            }
        )

    return {
        "name": name,
        "sample_size": len(clean),
        "mean_return": mean,
        "std_dev": std_dev,
        "min_return": float(np.min(values)),
        "max_return": float(np.max(values)),
        "skewness": skewness,
        "tail": tail_rows,
    }


def histogram(
    portfolio_returns: list[float],
    benchmark_returns: list[float],
    bins: int,
) -> list[dict[str, float | int]]:
    portfolio = np.array([value for value in portfolio_returns if np.isfinite(value)], dtype=np.float64)
    benchmark = np.array([value for value in benchmark_returns if np.isfinite(value)], dtype=np.float64)
    combined = np.concatenate([portfolio, benchmark])
    if combined.size == 0:
        return []

    bin_count = min(max(int(bins), 8), 60)
    low = float(np.min(combined))
    high = float(np.max(combined))
    if abs(high - low) < 1e-12:
        span = max(abs(low) * 0.5, 0.005)
        low -= span
        high += span

    edges = np.linspace(low, high, bin_count + 1)
    portfolio_counts, _ = np.histogram(portfolio, bins=edges)
    benchmark_counts, _ = np.histogram(benchmark, bins=edges)

    return [
        {
            "bin_low": float(edges[index]),
            "bin_high": float(edges[index + 1]),
            "bin_mid": float((edges[index] + edges[index + 1]) / 2.0),
            "portfolio_count": int(portfolio_counts[index]),
            "benchmark_count": int(benchmark_counts[index]),
        }
        for index in range(bin_count)
    ]
