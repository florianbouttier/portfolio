"""Position and investable-symbol rules."""

from __future__ import annotations

import polars as pl


def investable_symbol_expr() -> pl.Expr:
    """Exclude cash and IBKR FX funding legs from investable holdings."""

    return (
        (pl.col("symbol") != "")
        & (~pl.col("symbol").str.contains(r"^[A-Z]{3}\.[A-Z]{3}$"))
    )
