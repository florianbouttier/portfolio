"""One window between two Paris midnights or two actual NYSE closes."""

from dataclasses import replace
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from . import flex, fx, market
from .performance import Book, Flow, Report, calculate

PARIS = ZoneInfo("Europe/Paris")
DAY = timedelta(days=1)
ClosingPrices = dict[tuple[date, str, str], Decimal]


def midnight(day: date) -> datetime:
    return datetime.combine(day, time.min, PARIS)


def _is_close(instant: datetime) -> bool:
    day = instant.astimezone(market.NEW_YORK).date()
    return market.is_session(day) and instant == market.close_time(day)


def boundary(value: str) -> datetime:
    """Dates mean Paris midnight. Explicit instants may also be NYSE closes."""
    instant = midnight(date.fromisoformat(value)) if len(value) == 10 else datetime.fromisoformat(value)
    if instant.utcoffset() is None or (
        instant.astimezone(PARIS).time() != time.min and not _is_close(instant)
    ):
        raise ValueError("Indiquer une date, minuit à Paris ou une clôture NYSE avec son décalage UTC.")
    return instant.astimezone(PARIS)


def prior_statement(day: date) -> date:
    """Daily Flex, including weekdays without a US session. Weekends carry Friday."""
    stamp = day - DAY
    while stamp.weekday() >= 5:
        stamp -= DAY
    return stamp


def _before(
    book: Book,
    late: list[Flow],
    *,
    at_close: bool = False,
    live: bool = False,
    quotes: ClosingPrices | None = None,
) -> Book:
    """Reverse late cash and inventory changes before marking the positions at the cutoff."""
    cash = book.cash.copy()
    positions = book.positions.copy()
    reprice = set(positions) if live else set()
    for flow in sorted(late, key=lambda f: f.at, reverse=True):
        cash[flow.currency] = cash.get(flow.currency, 0) - flow.amount
        if not flow.quantity:
            continue
        if not at_close:
            raise ValueError("Exécution après minuit nécessitant un inventaire intermédiaire.")
        key = flow.contract
        position = positions.get(key, flow.instrument)
        if not key or not position or position.currency != flow.currency:
            raise ValueError("Contrat après clôture ambigu.")
        quantity = position.quantity - flow.quantity
        if quantity < 0:
            raise ValueError("Quantité négative à la clôture.")
        if quantity:
            positions[key] = replace(position, quantity=quantity)
            reprice.add(key)
        else:
            positions.pop(key, None)
            reprice.discard(key)
    if reprice:
        currencies = {positions[k].symbol: positions[k].currency for k in reprice}
        if len(currencies) != len(reprice):
            raise ValueError("Symbole ambigu à la clôture.")
        # A single run can produce three images from the same broker capture.
        # Keep the same closing marks across those images, never across runs.
        if quotes is None:
            quotes = {}
        missing = {s: c for s, c in currencies.items() if (book.day, s, c) not in quotes}
        if missing:
            prices = market.stock_closes(book.day, missing)
            for symbol, price in prices.items():
                quotes[book.day, symbol, missing[symbol]] = price
        for key in reprice:
            position = positions[key]
            price = quotes.get((book.day, position.symbol, position.currency))
            if price is None or not price.is_finite() or price <= 0:
                raise ValueError("Cours de clôture manquant.")
            positions[key] = replace(position, value=position.quantity * price)
    return replace(book, positions=positions, cash=cash)


def _translated(book: Book, rate: Decimal) -> Book:
    if (book.cash.keys() | {p.currency for p in book.positions.values()}) - {"USD", "EUR"}:
        raise ValueError("Une devise du compte n’a pas de cours horodaté.")
    return replace(book, fx={"EUR": book.fx["EUR"], "USD": rate})


def build(
    t1: datetime,
    t2: datetime,
    now: datetime,
    capture: dict | None = None,
    *,
    quotes: ClosingPrices | None = None,
    supplement: flex.Supplement | None = None,
) -> Report:
    """Use [T1,T2) at midnight and (T1,T2] at the close, including closing auctions."""
    if any(t.utcoffset() is None for t in (t1, t2, now)):
        raise ValueError("Fuseau manquant.")
    t1, t2 = t1.astimezone(PARIS), t2.astimezone(PARIS)
    if t1 >= t2 or t2 > now.astimezone(PARIS):
        raise ValueError("Bornes de période invalides ou futures.")
    at_close = t1.time() != time.min or t2.time() != time.min
    if at_close and not (_is_close(t1) and _is_close(t2)):
        raise ValueError("T1 et T2 doivent être deux clôtures NYSE ou deux minuits à Paris.")
    if capture is not None and not at_close:
        raise ValueError("La capture IBKR est réservée aux clôtures NYSE.")
    start = t1.astimezone(market.NEW_YORK).date() if at_close else prior_statement(t1.date())
    end = t2.astimezone(market.NEW_YORK).date() if at_close else prior_statement(t2.date())
    days = flex.statements(start, end) if supplement is None else flex.statements(start, end, supplement)
    cursor = start + DAY
    while cursor < end:
        if cursor.weekday() < 5 and cursor not in days:
            raise flex.PendingStatement(f"Relevé intermédiaire du {cursor} absent.")
        cursor += DAY
    provisional = end not in days
    if provisional and capture is None:
        raise flex.PendingStatement(f"Relevé de clôture du {end} absent.")
    # Flex filters inclusively. An auction already in the opening inventory
    # must not enter the next period a second time.
    since = t1 + timedelta.resolution if at_close else t1
    carry = flex.movements({start: days[start]}, start, since=since)
    opening = _before(flex.book(start, days[start]), carry, at_close=at_close, quotes=quotes)
    entries = flex.movements(days, start, since=since)
    if provisional:
        from .broker import snapshot

        # MCP only fills the last gap, even in a monthly report. Transactions
        # in its rolling 7-day response already in Flex must not be recounted.
        prior = prior_statement(end)
        latest = flex.book(prior, days[prior])
        cutoff = datetime.combine(prior + DAY, time.min, market.NEW_YORK)
        closing, recent = snapshot(capture, latest, end, now, since=cutoff)
        entries.extend(recent)
    else:
        closing = flex.book(end, days[end])
    flows, late = [], []
    for entry in entries:
        included = entry.at <= t2 if at_close else entry.at < t2
        (flows if included else late).append(entry)
    closing = _before(closing, late, at_close=at_close, live=provisional, quotes=quotes)

    usd_funds = {k for book in (opening, closing) for k, p in book.positions.items() if p.sp500}
    usd_funds.update(f.contract for f in flows if f.instrument and f.instrument.sp500)
    instants = {t1, t2}
    instants.update(f.at for f in flows if f.contract in usd_funds and f.currency == "EUR")
    rates = fx.eur_per_usd(instants)
    return calculate(
        _translated(opening, rates[t1]),
        _translated(closing, rates[t2]),
        flows,
        market.sp500_at(t1, t2),
        provisional=provisional,
        close_to_close=at_close,
        t1=t1,
        t2=t2,
        rates=rates,
    )
