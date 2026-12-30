from __future__ import annotations

COMBINED_ACCOUNT = "TOTAL"


def normalize_account_scope(account: str | None) -> str | None:
    if account is None:
        return None
    normalized = account.upper().strip()
    if normalized == COMBINED_ACCOUNT:
        return None
    return normalized


def market_symbol_candidates(symbol: str | None) -> list[str]:
    normalized = str(symbol or "").upper().strip()
    if not normalized:
        return []

    candidates = [normalized]
    if "." not in normalized and not normalized.endswith("=X"):
        candidates.append(f"{normalized}.PA")
    return candidates


def listing_symbol(symbol: str, exchange: str | None) -> str:
    """Map the primary IBKR listing, not the execution venue, to a quote ticker."""
    if exchange == "CPH" and symbol.endswith(("AC", "BC")):
        # A Danish class share coded EXAMPLEBc by Flex trades as EXAMPLE-B.CO.
        return f"{symbol[:-2]}-{symbol[-2]}.CO"
    suffix = {
        "AEB": ".AS", "IBIS": ".DE", "IBIS2": ".DE", "XETRA": ".DE",
        "SBF": ".PA", "CPH": ".CO",
    }.get(exchange or "")
    return f"{symbol}{suffix}" if suffix and not symbol.endswith(suffix) else symbol
