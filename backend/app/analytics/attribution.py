"""Return-linking helpers for attribution."""

from __future__ import annotations


def future_link_factors(daily_returns: list[float]) -> list[float]:
    factors = [1.0] * len(daily_returns)
    future_growth = 1.0
    for index in range(len(daily_returns) - 1, -1, -1):
        factors[index] = future_growth
        future_growth *= 1.0 + float(daily_returns[index])
    return factors
