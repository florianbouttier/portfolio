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
