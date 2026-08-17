from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path
import time
from typing import Iterable
from urllib.parse import urlencode
from urllib.request import Request, urlopen
import xml.etree.ElementTree as ET

import polars as pl

from app.core.config import settings
from app.services.ingest import normalize_transactions
from app.services.portfolio_data import (
    build_current_positions_frame,
    build_position_daily_diffs_frame,
    read_positions_history,
    read_transaction_ledger,
)
from app.services.position_reconciliation import (
    PositionReconciliationError,
    reconcile_ledger_to_position_snapshots,
)
from app.services.storage import upsert_parquet

SEND_REQUEST_URL = "https://gdcdyn.interactivebrokers.com/Universal/servlet/FlexStatementService.SendRequest"
GET_STATEMENT_URL = "https://gdcdyn.interactivebrokers.com/Universal/servlet/FlexStatementService.GetStatement"


@dataclass
class FlexCredentials:
    token: str
    query_id: str


def _parse_date(raw: str | None) -> date | None:
    if not raw:
        return None
    value = raw.strip()
    if not value:
        return None

    candidates = [
        "%Y-%m-%d",
        "%Y%m%d",
        "%Y%m%d;%H%M%S",
        "%Y-%m-%d;%H%M%S",
        "%Y-%m-%d %H:%M:%S",
        "%Y%m%d %H:%M:%S",
    ]

    for fmt in candidates:
        try:
            return datetime.strptime(value, fmt).date()
        except ValueError:
            continue

    if ";" in value:
        return _parse_date(value.split(";", 1)[0])
    if " " in value:
        return _parse_date(value.split(" ", 1)[0])

    return None


def _to_float(raw: str | None, default: float = 0.0) -> float:
    if raw is None:
        return default
    value = raw.strip().replace(",", "")
    if not value:
        return default
    try:
        return float(value)
    except ValueError:
        return default


def _account_label(account_id: str, account_map: dict[str, str], default_account: str) -> str:
    label = account_map.get(account_id, default_account)
    return label.upper()


def _pick(attrs: dict[str, str], *keys: str) -> str:
    for key in keys:
        val = attrs.get(key)
        if val:
            return val
    return ""


def _ibkr_row_id(prefix: str, attrs: dict[str, str], *fallback_parts: object) -> str:
    external_id = _pick(attrs, "transactionID", "tradeID", "ibExecID", "extExecID", "serialNumber")
    if external_id:
        return f"{prefix}:{external_id}"
    joined = ":".join(str(part) for part in fallback_parts)
    return f"{prefix}:{joined}"


def fetch_flex_statement_xml(
    credentials: FlexCredentials,
    timeout_seconds: int = 120,
    poll_seconds: float = 2.0,
) -> str:
    params = urlencode({"t": credentials.token, "q": credentials.query_id, "v": "3"})
    send_req = Request(f"{SEND_REQUEST_URL}?{params}", headers={"User-Agent": "Mozilla/5.0", "Accept": "application/xml"})

    with urlopen(send_req, timeout=10) as response:  # nosec B310
        send_xml = response.read().decode("utf-8")

    send_root = ET.fromstring(send_xml)
    status = send_root.attrib.get("status", "")
    if not status:
        status = (send_root.findtext("Status") or "").strip()

    if status.lower() != "success":
        error = send_root.attrib.get("errorMessage", "")
        if not error:
            error = (send_root.findtext("ErrorMessage") or "unknown error").strip()
        raise ValueError(f"IBKR Flex send request failed: {error}")

    reference_code = send_root.attrib.get("referenceCode", "")
    if not reference_code:
        reference_code = (send_root.findtext("ReferenceCode") or "").strip()
    if not reference_code:
        raise ValueError("IBKR Flex send request did not return referenceCode")

    deadline = time.time() + timeout_seconds
    last_message = ""
    while time.time() < deadline:
        get_params = urlencode({"t": credentials.token, "q": reference_code, "v": "3"})
        get_req = Request(
            f"{GET_STATEMENT_URL}?{get_params}",
            headers={"User-Agent": "Mozilla/5.0", "Accept": "application/xml"},
        )
        with urlopen(get_req, timeout=15) as response:  # nosec B310
            statement_xml = response.read().decode("utf-8")

        if "<code>1019</code>" in statement_xml or "statement generation in progress" in statement_xml.lower():
            last_message = "statement generation in progress"
            time.sleep(poll_seconds)
            continue

        if "FlexStatementResponse" in statement_xml or "FlexQueryResponse" in statement_xml:
            return statement_xml

        last_message = "unexpected response while waiting statement"
        time.sleep(poll_seconds)

    raise TimeoutError(f"Timed out waiting for IBKR Flex statement ({last_message})")


def _iter_statement_elements(root: ET.Element, tag_names: set[str]) -> Iterable[ET.Element]:
    for elem in root.iter():
        if elem.tag in tag_names:
            yield elem


class UnknownCashTransactionError(ValueError):
    """Raised when an IBKR cash description has no approved classification."""


def _action_from_cash(description: str, amount: float) -> str:
    text = description.lower()
    if any(k in text for k in ["deposit", "wire", "bank transfer", "funding", "cash receipt"]):
        return "DEPOSIT" if amount >= 0 else "WITHDRAWAL"
    if any(k in text for k in ["withdraw", "debit card", "cash withdrawal", "cash disbursement"]):
        return "WITHDRAWAL" if amount <= 0 else "DEPOSIT"
    if any(k in text for k in ["withholding", "tax"]):
        return "TAX"
    if any(k in text for k in ["commission", "fee", "interest charge"]):
        return "FEE"
    if any(k in text for k in ["dividend", "distribution"]):
        return "DIVIDEND"
    if any(k in text for k in ["interest", "credit int", "broker interest"]):
        return "INTEREST"
    if any(k in text for k in ["internal transfer", "journal transfer"]):
        return "TRANSFER"
    raise UnknownCashTransactionError(
        f"Unclassified IBKR cash transaction: {description!r}"
    )


def parse_flex_transactions(
    statement_xml: str,
    account_map: dict[str, str] | None = None,
    default_account: str = "CTO",
) -> pl.DataFrame:
    account_map = {k: v.upper() for k, v in (account_map or {}).items()}
    default_account = default_account.upper()
    root = ET.fromstring(statement_xml)

    rows: list[dict[str, object]] = []

    for trade in _iter_statement_elements(root, {"Trade"}):
        attrs = trade.attrib
        symbol = _pick(attrs, "symbol", "underlyingSymbol")
        if not symbol:
            continue

        buy_sell = _pick(attrs, "buySell", "tradeType").upper()
        action = "BUY" if buy_sell.startswith("B") else "SELL"

        qty = abs(_to_float(_pick(attrs, "quantity", "tradeQuantity"), 0.0))
        price = _to_float(_pick(attrs, "tradePrice", "price"), 0.0)
        fees = abs(_to_float(_pick(attrs, "ibCommission", "commission", "commissionAmount"), 0.0))
        amount = _to_float(_pick(attrs, "netCash", "proceeds", "amount"), 0.0)
        currency = _pick(attrs, "currency", "tradeCurrency") or "USD"

        trade_date = _parse_date(_pick(attrs, "tradeDate", "dateTime", "date"))
        if trade_date is None:
            continue

        account_id = _pick(attrs, "accountId", "acctId", "account")
        source_id = _ibkr_row_id(
            "TRADE",
            attrs,
            account_id,
            trade_date.isoformat(),
            symbol.upper(),
            action,
            qty,
            price,
            amount,
        )

        rows.append(
            {
                "date": trade_date,
                "account": _account_label(account_id, account_map, default_account),
                "symbol": symbol.upper(),
                "action": action,
                "quantity": qty,
                "price": price,
                "currency": currency.upper(),
                "fees": fees,
                "fx_rate": 1.0,
                "amount": amount,
                "source": "IBKR_FLEX",
                "source_id": source_id,
            }
        )

    for cash in _iter_statement_elements(root, {"CashTransaction", "CashReportCurrency"}):
        attrs = cash.attrib
        if cash.tag != "CashTransaction":
            continue

        amount = _to_float(_pick(attrs, "amount", "netAmount", "amountInBase"), 0.0)
        if amount == 0:
            continue

        cash_date = _parse_date(_pick(attrs, "reportDate", "settleDate", "date", "dateTime"))
        if cash_date is None:
            continue

        account_id = _pick(attrs, "accountId", "acctId", "account")
        description = _pick(attrs, "description", "type")
        symbol = _pick(attrs, "symbol", "underlyingSymbol")
        currency = _pick(attrs, "currency") or "USD"
        source_id = _ibkr_row_id(
            "CASH",
            attrs,
            account_id,
            cash_date.isoformat(),
            description,
            amount,
            currency.upper(),
        )

        rows.append(
            {
                "date": cash_date,
                "account": _account_label(account_id, account_map, default_account),
                "symbol": symbol.upper(),
                "action": _action_from_cash(description, amount),
                "quantity": 0.0,
                "price": 0.0,
                "currency": currency.upper(),
                "fees": 0.0,
                "fx_rate": 1.0,
                "amount": amount,
                "source": "IBKR_FLEX",
                "source_id": source_id,
            }
        )

    if not rows:
        return pl.DataFrame(
            {
                "date": [],
                "account": [],
                "symbol": [],
                "action": [],
                "quantity": [],
                "price": [],
                "currency": [],
                "fees": [],
                "fx_rate": [],
                "amount": [],
            }
        )

    return pl.from_dicts(rows)


def parse_flex_positions(
    statement_xml: str,
    account_map: dict[str, str] | None = None,
    default_account: str = "CTO",
) -> pl.DataFrame:
    account_map = {k: v.upper() for k, v in (account_map or {}).items()}
    default_account = default_account.upper()
    root = ET.fromstring(statement_xml)

    rows: list[dict[str, object]] = []
    for pos in _iter_statement_elements(root, {"OpenPosition", "FxPosition"}):
        attrs = pos.attrib
        symbol = _pick(attrs, "symbol", "underlyingSymbol")
        if not symbol:
            continue

        qty = _to_float(_pick(attrs, "position", "quantity", "qty"), 0.0)
        if qty == 0:
            continue

        account_id = _pick(attrs, "accountId", "acctId", "account")
        report_date = _parse_date(_pick(attrs, "reportDate", "date", "positionDate")) or date.today()
        currency = _pick(attrs, "currency") or "USD"
        mark_price = _to_float(_pick(attrs, "markPrice", "price"), 0.0)
        market_value = _to_float(_pick(attrs, "positionValue", "marketValue"), 0.0)

        rows.append(
            {
                "date": report_date,
                "account": _account_label(account_id, account_map, default_account),
                "account_id": account_id,
                "symbol": symbol.upper(),
                "quantity": qty,
                "mark_price": mark_price,
                "market_value": market_value,
                "currency": currency.upper(),
            }
        )

    if not rows:
        return pl.DataFrame(
            {
                "date": [],
                "account": [],
                "account_id": [],
                "symbol": [],
                "quantity": [],
                "mark_price": [],
                "market_value": [],
                "currency": [],
            }
        )

    return pl.from_dicts(rows)


def persist_ibkr_sync(
    statement_xml: str,
    account_map: dict[str, str] | None = None,
    default_account: str = "CTO",
    raw_xml_path: Path | None = None,
) -> dict[str, int]:
    raw_tx = parse_flex_transactions(statement_xml, account_map=account_map, default_account=default_account)
    positions = parse_flex_positions(statement_xml, account_map=account_map, default_account=default_account)

    if raw_xml_path is None:
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        raw_xml_path = settings.ibkr_dir / f"flex_statement_{stamp}.xml"

    raw_xml_path.parent.mkdir(parents=True, exist_ok=True)
    raw_xml_path.write_text(statement_xml, encoding="utf-8")

    tx_count = 0
    if raw_tx.height > 0:
        normalized = normalize_transactions(raw_tx)
        upsert_parquet(
            settings.ibkr_transactions_parquet,
            normalized,
            ["date", "account", "symbol", "action"],
            subset=["source", "source_id"],
        )
        tx_count = normalized.height

    history_count = 0
    current_count = 0
    if positions.height > 0:
        upsert_parquet(
            settings.positions_parquet,
            positions,
            ["date", "account", "symbol"],
            subset=["date", "account_id", "symbol"],
        )
        history = read_positions_history()
        reconciliation_path = settings.ibkr_dir / "position_reconciliation_latest.parquet"
        try:
            reconciliation = reconcile_ledger_to_position_snapshots(
                read_transaction_ledger(),
                history,
            )
        except PositionReconciliationError as error:
            reconciliation_path.parent.mkdir(parents=True, exist_ok=True)
            error.report.write_parquet(reconciliation_path)
            raise
        reconciliation_path.parent.mkdir(parents=True, exist_ok=True)
        reconciliation.write_parquet(reconciliation_path)
        current = build_current_positions_frame(history)
        diffs = build_position_daily_diffs_frame(history)

        current.write_parquet(settings.positions_current_parquet)
        diffs.write_parquet(settings.positions_daily_diffs_parquet)

        history_count = positions.height
        current_count = current.height

    latest_snapshot_date = None
    if settings.positions_current_parquet.exists():
        current = pl.read_parquet(settings.positions_current_parquet)
        if not current.is_empty():
            latest_snapshot_date = current.select(pl.col("date").max()).item()

    return {
        "transactions_upserted": tx_count,
        "positions_saved": current_count,
        "positions_history_upserted": history_count,
        "latest_snapshot_date": latest_snapshot_date.isoformat() if latest_snapshot_date else "",
    }
