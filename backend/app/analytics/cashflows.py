"""Cash-flow return conventions."""

from __future__ import annotations

from datetime import date


def modified_dietz(
    start_date: date,
    end_date: date,
    initial_value: float,
    final_value: float,
    external_flows: list[tuple[date, float]],
    internal_flows: list[tuple[date, float]],
) -> float:
    total_days = max((end_date - start_date).days, 1)
    weighted_capital = initial_value
    net_external = 0.0
    net_internal = 0.0

    for flow_date, amount in external_flows:
        weight = max((end_date - flow_date).days, 0) / total_days
        weighted_capital += amount * weight
        net_external += amount

    for _, amount in internal_flows:
        net_internal += amount

    if abs(weighted_capital) < 1e-12:
        return 0.0

    return (final_value - initial_value - net_external + net_internal) / weighted_capital
