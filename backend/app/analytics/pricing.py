"""Pure price-series helpers."""

from __future__ import annotations

from datetime import date

import numpy as np
import polars as pl


def date_range(start: date, end: date) -> pl.DataFrame:
    return pl.DataFrame({"date": pl.date_range(start, end, interval="1d", eager=True)})


def safe_float(value: float | None) -> float:
    if value is None or np.isnan(value):
        return 0.0
    return float(value)
