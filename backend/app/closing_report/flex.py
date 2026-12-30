"""Read-only adapter for the accepted daily Flex statements of a single CTO."""

from datetime import date, datetime, time
from decimal import Decimal as D
from xml.etree import ElementTree as ET

from app.services.focus_flex import _account_ids, _execution_time, _statements

from .performance import ZERO, Book, Flow, Position, number


class PendingStatement(ValueError):
    """The requested close is not available in the local archive."""


def statements(start: date, end: date) -> dict[date, ET.Element]:
    ids = _account_ids("CTO")
    if len(ids) != 1:
        raise ValueError("Il faut un seul compte CTO identifié.")
    owner = next(iter(ids))
    days = _statements(ids, end)
    if start not in days:
        raise PendingStatement(f"Relevé initial du {start} absent.")
    return {d: days[d][owner] for d in sorted(days) if start <= d <= end}


def book(day: date, statement: ET.Element) -> Book:
    if any(date.fromisoformat(statement.attrib[k]) != day for k in ("fromDate", "toDate")):
        raise ValueError("Date de relevé incorrecte.")
    if statement.find("OpenPositions") is None:
        raise ValueError("Inventaire manquant.")
    owner = statement.get("accountId")
    if any(row.get("accountId", owner) != owner for row in statement.iter()):
        raise ValueError("Relevé de plusieurs comptes.")
    rates = {"EUR": D(1)}
    for row in statement.findall("ConversionRates/ConversionRate"):
        if row.get("toCurrency") == "EUR" and date.fromisoformat(row.attrib["reportDate"]) == day:
            rate = number(row.attrib["rate"])
            if rates.setdefault(row.attrib["fromCurrency"], rate) != rate:
                raise ValueError("Taux de change contradictoires.")
    positions = {}
    for row in statement.findall("OpenPositions/OpenPosition"):
        if row.get("levelOfDetail") != "SUMMARY" or row.get("assetCategory") != "STK":
            raise ValueError("Seuls les titres et ETF au niveau SUMMARY sont pris en charge.")
        key = row.attrib["conid"]
        qty, mark = number(row.attrib["position"]), number(row.attrib["markPrice"])
        value = number(row.attrib["positionValue"])
        if (
            key in positions
            or not key
            or not row.attrib["symbol"].strip()
            or date.fromisoformat(row.attrib["reportDate"]) != day
            or min(qty, mark, value) <= 0
            or abs(qty * mark - value) > D("0.02")
        ):
            raise ValueError("Position absente, dupliquée ou incohérente.")
        positions[key] = Position(
            row.attrib["symbol"].upper(), row.attrib["currency"], qty, value, row.get("isin") or ""
        )
    cash = {}
    for row in statement.findall("CashReport/CashReportCurrency"):
        ccy = row.attrib["currency"]
        if ccy in cash or date.fromisoformat(row.attrib["toDate"]) != day:
            raise ValueError("Solde dupliqué ou mal daté.")
        cash[ccy] = number(row.attrib["endingCash"])
    control = cash.pop("BASE_SUMMARY")
    if not cash or abs(sum(x * rates[c] for c, x in cash.items()) - control) > D("0.02"):
        raise ValueError("Les soldes par devise divergent du récapitulatif Flex.")
    return Book(day, positions, cash, rates)


def execution(
    kind: str,
    symbol: str,
    currency: str,
    contract: str | None,
    qty: D,
    proceeds: D,
    fee: D,
    fee_currency: str,
    taxes: D = ZERO,
    *,
    at: datetime | None = None,
    isin: str = "",
) -> list[Flow]:
    """Signed quantities and cash proceeds. Fees and taxes are additional signed cash legs."""
    if qty * proceeds >= 0:
        raise ValueError("Sens de transaction incohérent.")
    if kind == "CASH":
        left, right = symbol.split(".")
        if right != currency or not left or left == right:
            raise ValueError("Paire de devises ambiguë.")
        items = [Flow(left, qty, conversion=True, at=at), Flow(right, proceeds, conversion=True, at=at)]
        contract = None
    elif kind == "STK" and contract:
        instrument = Position(symbol, currency, ZERO, ZERO, isin)
        items = [Flow(currency, proceeds, contract, qty, at=at, instrument=instrument)]
    else:
        raise ValueError("Instrument non pris en charge.")
    if fee:
        items.append(Flow(fee_currency, fee, contract, at=at))
    if taxes:
        items.append(Flow(currency, taxes, contract, at=at))
    return items


def movements(days: dict[date, ET.Element], start: date, *, since: datetime | None = None) -> list[Flow]:
    flows = []
    seen = set()
    for day, statement in days.items():
        if day < start or (day == start and since is None):
            continue
        if any(
            statement.find(section) is None for section in ("Trades", "CashTransactions", "CorporateActions")
        ):
            raise ValueError("Rubrique des mouvements manquante.")
        if day > start and statement.find("CorporateActions/CorporateAction") is not None:
            raise ValueError("Opération sur titres à rapprocher avant diffusion.")
        for row in statement.findall("Trades/Trade"):
            t = row.attrib
            stamp = _execution_time(t["dateTime"]) if t.get("dateTime") else None
            if since and not stamp:
                raise ValueError("Heure d’exécution manquante.")
            if since and stamp < since:
                if day > start:
                    raise ValueError("Date comptable incompatible avec l’exécution.")
                continue
            if t["levelOfDetail"] != "EXECUTION" or date.fromisoformat(t["tradeDate"]) != day:
                raise ValueError("Détail des exécutions requis.")
            key = t["tradeID"]
            if not key or key in seen:
                raise ValueError("Identifiant d’exécution manquant ou dupliqué.")
            seen.add(key)
            qty = number(t["quantity"])
            if t["buySell"] != ("BUY" if qty > 0 else "SELL"):
                raise ValueError("Sens de transaction contradictoire.")
            flows.extend(
                execution(
                    t["assetCategory"],
                    t["symbol"],
                    t["currency"],
                    t["conid"],
                    qty,
                    number(t["proceeds"]),
                    number(t["ibCommission"]),
                    t.get("ibCommissionCurrency") or t["currency"],
                    number(t.get("taxes") or 0),
                    at=stamp,
                    isin=t.get("isin") or "",
                )
            )
        for row in statement.findall("CashTransactions/CashTransaction"):
            raw = row.get("dateTime") or day.isoformat()
            # Date-only interest and tax entries belong to the book date.
            stamp = _execution_time(
                raw if len(raw) > 10 else datetime.combine(date.fromisoformat(raw), time.min).isoformat()
            )
            if since and stamp < since:
                if day > start:
                    raise ValueError("Encaissement antérieur au relevé initial.")
                continue
            kind = row.attrib["type"]
            if kind not in {
                "Dividends",
                "Withholding Tax",
                "Broker Interest Received",
                "Broker Interest Paid",
                "Other Fees",
                "Payment In Lieu Of Dividends",
            }:
                raise ValueError("Flux externe ou mouvement de trésorerie à qualifier.")
            flows.append(
                Flow(row.attrib["currency"], number(row.attrib["amount"]), row.get("conid") or None, at=stamp)
            )
    return flows
