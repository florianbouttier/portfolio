"""Read-only adapter for the accepted daily Flex statements of a single CTO."""

from collections.abc import Callable
from datetime import date, datetime, time, timedelta
from decimal import Decimal as D
from http.client import HTTPException
from xml.etree import ElementTree as ET

from app.core.config import settings
from app.services.focus_flex import _account_ids, _execution_time

from .performance import ZERO, Book, Flow, Position, number


class PendingStatement(ValueError):
    """The requested close is not available in the local archive."""


def _statements(ids: set[str], needed: set[date]) -> dict[date, dict[str, ET.Element]]:
    """Keep the newest daily statement for each requested date of the sole CTO."""
    (owner,) = ids
    missing = needed.copy()
    result = {}
    for path in sorted(settings.ibkr_dir.glob("flex_statement_*.xml"), reverse=True):
        if not missing:
            break
        # persist_ibkr_sync names each archive by UTC collection time. An
        # archive collected before every gap cannot contain those NY closes.
        stamp = path.stem.removeprefix("flex_statement_")
        if (
            len(stamp) == 16
            and stamp[8] == "T"
            and stamp.endswith("Z")
            and datetime.strptime(stamp, "%Y%m%dT%H%M%SZ").date() < min(missing)
        ):
            continue
        seen = set()
        for statement in ET.parse(path).iter("FlexStatement"):
            if statement.get("accountId") != owner:
                continue
            day = date.fromisoformat(statement.attrib["toDate"])
            if day not in missing:
                continue
            if day in seen or date.fromisoformat(statement.attrib["fromDate"]) != day:
                raise ValueError("Relevé Flex dupliqué ou non journalier.")
            seen.add(day)
            result[day] = {owner: statement}
        # Only mark dates covered after checking the whole file for duplicates.
        missing.difference_update(seen)
    return result


class Supplement:
    """Fetch at most once per invocation, and only for gaps in local Flex history."""

    def __init__(self, fetch: Callable[[], str]):
        self.fetch = fetch
        self.documents: dict[date, ET.Element] | None = None
        self.owner: str | None = None

    def get(self, owner: str) -> dict[date, ET.Element]:
        if self.owner is None:
            self.owner = owner
            try:
                root = ET.fromstring(self.fetch())
            except (OSError, HTTPException, ValueError, ET.ParseError):
                raise PendingStatement("Lecture directe de Flex indisponible.") from None
            docs = {}
            for doc in root.iter("FlexStatement"):
                if doc.get("accountId") != owner:
                    continue
                day = date.fromisoformat(doc.attrib["toDate"])
                if day in docs or date.fromisoformat(doc.attrib["fromDate"]) != day:
                    raise ValueError("Relevé Flex dupliqué ou non journalier.")
                docs[day] = doc
            self.documents = docs
        if self.owner != owner:
            raise ValueError("Changement de compte pendant la lecture de Flex.")
        if self.documents is None:
            raise PendingStatement("Lecture directe de Flex indisponible.")
        return self.documents


def statements(start: date, end: date, supplement: Supplement | None = None) -> dict[date, ET.Element]:
    ids = _account_ids("CTO")
    if len(ids) != 1:
        raise ValueError("Il faut un seul compte CTO identifié.")
    owner = next(iter(ids))
    if start > end:
        raise ValueError("Dates des relevés inversées.")
    dates = (start + timedelta(days=i) for i in range((end - start).days + 1))
    needed = {d for d in dates if d.weekday() < 5 or d in (start, end)}
    days = _statements(ids, needed)
    if supplement is not None and (missing := needed - days.keys()):
        extra = supplement.get(owner)
        for day in missing & extra.keys():
            days[day] = {owner: extra[day]}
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
    if not cash and not positions and control == ZERO:
        raise ValueError("Valeur du compte nulle à la borne, rendement indéfini.")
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
