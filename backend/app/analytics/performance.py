"""Pure portfolio performance calculations."""

from __future__ import annotations

from datetime import date

import numpy as np


def xirr(cashflows: list[tuple[date, float]]) -> float:
    cleaned = [(dt, float(val)) for dt, val in cashflows if abs(val) > 1e-12]
    if len(cleaned) < 2:
        return 0.0

    values = np.array([cf[1] for cf in cleaned], dtype=np.float64)
    if not (np.any(values > 0) and np.any(values < 0)):
        return 0.0

    t0 = cleaned[0][0]
    years = np.array([(cf[0] - t0).days / 365.25 for cf in cleaned], dtype=np.float64)

    def npv(rate: float) -> float:
        return float(np.sum(values / np.power(1.0 + rate, years)))

    low_candidates = [-0.5, -0.9, -0.99, -0.999, -0.9999, -0.99999, -0.999999, -0.9999999]
    high_candidates = [0.0, 0.1, 0.25, 0.5, 1.0, 2.0, 5.0, 10.0, 25.0, 50.0]

    low = None
    high = None
    f_low = None
    f_high = None

    for candidate in low_candidates:
        f_candidate = npv(candidate)
        if np.isnan(f_candidate):
            continue
        low = candidate
        f_low = f_candidate
        break

    if low is None or f_low is None:
        return 0.0

    for candidate in high_candidates:
        f_candidate = npv(candidate)
        if np.isnan(f_candidate):
            continue
        high = candidate
        f_high = f_candidate
        if f_low * f_high <= 0:
            break

    if high is None or f_high is None or f_low * f_high > 0:
        prev_rate = low_candidates[-1]
        prev_value = npv(prev_rate)
        for candidate in reversed(low_candidates[:-1]):
            f_candidate = npv(candidate)
            if np.isnan(f_candidate):
                continue
            if f_candidate * prev_value <= 0:
                low = candidate
                high = prev_rate
                f_low = f_candidate
                f_high = prev_value
                break
            prev_rate = candidate
            prev_value = f_candidate
        else:
            return 0.0

    for _ in range(200):
        mid = (low + high) / 2.0
        f_mid = npv(mid)
        if abs(f_mid) < 1e-10:
            return mid
        if f_low * f_mid < 0:
            high = mid
            f_high = f_mid
        else:
            low = mid
            f_low = f_mid
    return (low + high) / 2.0
