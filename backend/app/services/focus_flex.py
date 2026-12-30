"""Dated executions, listing exchanges and EUR conversion rates for Today Focus."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from math import isfinite
import os
import re
import xml.etree.ElementTree as ET
from zoneinfo import ZoneInfo

from app.core.config import settings
from app.services.portfolio_data import read_current_positions


@dataclass
class FocusFlex:
    trades: list[dict[str, object]] = field(default_factory=list)
    listings: dict[str, str] = field(default_factory=dict)
    previous_fx: dict[str, float] = field(default_factory=dict)
    closing_fx: dict[str, float] = field(default_factory=dict)
    previous_day: date | None = None
    closing_day: date | None = None


def _execution_time(raw: str) -> datetime:
    # Flex dateTime uses the report's local clock unless an offset is supplied.
    # Keep seconds until the valuation engine places the trade on its timeline.
    raw = raw.strip()
    if len(raw) <= 10:
        raise ValueError("Execution time missing")
    stamp = datetime.fromisoformat(raw)
    if stamp.tzinfo is None:
        zone = ZoneInfo(os.getenv("IBKR_FLEX_TIMEZONE", "America/New_York"))
        stamp = stamp.replace(tzinfo=zone)
    return stamp.astimezone(timezone.utc)


def _account_ids(account: str) -> set[str]:
    positions = read_current_positions()
    if positions.is_empty() or not {"account_id", "account"} <= set(positions.columns):
        return set()
    labels = {}
    for key, label in positions.select("account_id", "account").unique().iter_rows():
        if not key or not label or labels.setdefault(key, label) != label:
            return set()
    scope = {"CTO", "PEA"} if account == "TOTAL" else {account}
    return {key for key, label in labels.items() if label in scope}


def _statements(ids: set[str], day: date) -> dict[date, dict[str, ET.Element]]:
    # A new report may omit a whole account. Look back at most one archive,
    # retaining the newest statement for each account and reporting date.
    by_day: dict[date, dict[str, ET.Element]] = {}
    for path in sorted(settings.ibkr_dir.glob("flex_statement_*.xml"), reverse=True)[:2]:
        seen = set()
        for statement in ET.parse(path).iter("FlexStatement"):
            owner = statement.get("accountId")
            if owner not in ids:
                continue
            stamp = date.fromisoformat(statement.attrib["toDate"])
            if stamp > day:
                continue
            if (owner, stamp) in seen:
                raise ValueError("Ambiguous daily Flex statement")
            seen.add((owner, stamp))
            by_day.setdefault(stamp, {}).setdefault(owner, statement)
        if by_day.get(day, {}).keys() == ids and any(d < day and rows.keys() == ids for d, rows in by_day.items()):
            break
    return by_day


def _rates(statements: dict[str, ET.Element], day: date) -> dict[str, float]:
    rates = {"EUR": 1.0}
    for statement in statements.values():
        for row in statement.findall("ConversionRates/ConversionRate"):
            if row.get("toCurrency") != "EUR" or date.fromisoformat(row.attrib["reportDate"]) != day:
                continue
            currency = row.attrib["fromCurrency"]
            rate = float(row.attrib["rate"])
            if not isfinite(rate) or rate <= 0 or rates.setdefault(currency, rate) != rate:
                raise ValueError("Inconsistent Flex conversion rate")
    return rates


def _trade(row: ET.Element) -> dict[str, object] | None:
    symbol = row.get("symbol", "").strip().upper()
    if not symbol or row.get("assetCategory") == "CASH" or re.fullmatch(r"[A-Z]{3}\.[A-Z]{3}", symbol):
        return None
    if row.get("levelOfDetail", "EXECUTION") != "EXECUTION":
        return None
    currency = row.attrib["currency"].upper()
    fee_ccy = (row.get("ibCommissionCurrency") or currency).upper()
    fees = abs(float(row.get("ibCommission") or 0))
    quantity = abs(float(row.attrib["quantity"]))
    price = float(row.attrib["tradePrice"])
    action = row.attrib["buySell"].upper()
    if action not in {"BUY", "SELL"} or not all(isfinite(x) and x > 0 for x in (quantity, price)):
        raise ValueError("Invalid execution in Flex statement")
    if not isfinite(fees):
        raise ValueError("Invalid commission in Flex statement")
    return {
        "timestamp": _execution_time(row.attrib["dateTime"]),
        "symbol": symbol,
        "action": action,
        "quantity": quantity,
        "price": price,
        "currency": currency,
        "fees": fees,
        "fee_currency": fee_ccy,
    }


def read_focus_flex(account: str, day: date) -> FocusFlex:
    """Dates certify full coverage. Executions and FX can be available before then."""
    ids = _account_ids(account.upper())
    if not ids:
        return FocusFlex()

    try:
        by_day = _statements(ids, day)
        complete = {d for d, group in by_day.items() if group.keys() == ids}
        previous = max((d for d in complete if d < day), default=None)
        closing = day if day in complete else None
        result = FocusFlex(previous_day=previous, closing_day=closing)
        seen = set()
        for stamp in (previous, day):
            if stamp is None or stamp not in by_day:
                continue
            statements = by_day[stamp]
            rates = _rates(statements, stamp)
            if stamp == previous:
                result.previous_fx = rates
            else:
                result.closing_fx = rates

            for owner, statement in statements.items():
                for row in statement.findall("OpenPositions/OpenPosition"):
                    if row.get("accountId", owner) == owner and row.get("listingExchange"):
                        result.listings[row.attrib["symbol"].upper()] = row.attrib["listingExchange"].upper()
                if stamp != day:
                    continue
                for row in statement.findall("Trades/Trade"):
                    if row.get("accountId", owner) != owner:
                        continue
                    trade = _trade(row)
                    if not trade:
                        continue
                    external_id = row.get("tradeID") or row.get("transactionID") or row.get("ibExecID")
                    key = (owner, external_id or tuple(trade.values()))
                    if key in seen:
                        continue
                    seen.add(key)
                    result.trades.append(trade)
                    if row.get("listingExchange"):
                        result.listings.setdefault(str(trade["symbol"]), row.attrib["listingExchange"].upper())
        result.trades.sort(key=lambda t: t["timestamp"])
        return result
    except (OSError, ET.ParseError, KeyError, ValueError):
        return FocusFlex()
