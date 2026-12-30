"""One Paris time window for holdings, executions, benchmark and currency conversion."""

from dataclasses import replace
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from . import flex, fx, market
from .performance import Book, Flow, Report, calculate

PARIS = ZoneInfo("Europe/Paris")
DAY = timedelta(days=1)


def midnight(day: date) -> datetime:
    return datetime.combine(day, time.min, PARIS)


def boundary(value: str) -> datetime:
    """Accept an ISO date or an offset-aware timestamp resolving to Paris midnight."""
    instant = midnight(date.fromisoformat(value)) if len(value) == 10 else datetime.fromisoformat(value)
    if instant.utcoffset() is None or instant.astimezone(PARIS).time() != time.min:
        raise ValueError("Indiquer une date ou minuit à Paris avec son décalage UTC.")
    return instant.astimezone(PARIS)


def prior_statement(day: date) -> date:
    """Daily Flex, including weekdays without a US session. Weekends carry Friday."""
    stamp = day - DAY
    while stamp.weekday() >= 5:
        stamp -= DAY
    return stamp


def _before(book: Book, late: list[Flow]) -> Book:
    """Remove entries posted on the New York statement after the Paris cutoff."""
    cash = book.cash.copy()
    for flow in late:
        cash[flow.currency] = cash.get(flow.currency, 0) - flow.amount
        if flow.quantity:
            raise ValueError("Exécution après minuit nécessitant un inventaire intermédiaire.")
    return replace(book, cash=cash)


def _translated(book: Book, rate: Decimal) -> Book:
    if (book.cash.keys() | {p.currency for p in book.positions.values()}) - {"USD", "EUR"}:
        raise ValueError("Une devise du compte n’a pas de cours horodaté.")
    return replace(book, fx={"EUR": book.fx["EUR"], "USD": rate})


def build(t1: datetime, t2: datetime, now: datetime, capture: dict | None = None) -> Report:
    """Official periods use two Paris midnights. An evening estimate ends at observation."""
    if any(t.utcoffset() is None for t in (t1, t2, now)):
        raise ValueError("Fuseau manquant.")
    t1, t2 = t1.astimezone(PARIS), t2.astimezone(PARIS)
    if t1 >= t2 or t2 > now.astimezone(PARIS) or t1.time() != time.min:
        raise ValueError("Bornes de période invalides ou futures.")
    evening = t2.time() != time.min
    if evening and t1.date() != t2.date():
        raise ValueError("Estimation du soir hors séance.")
    if capture is not None and (not evening or datetime.fromisoformat(capture["observed_at"]) != t2):
        raise ValueError("L’heure de capture doit correspondre à T2.")
    start = prior_statement(t1.date())
    end = t2.date() if evening else prior_statement(t2.date())
    days = flex.statements(start, end)
    cursor = start + DAY
    while cursor < end:
        if cursor.weekday() < 5 and cursor not in days:
            raise flex.PendingStatement(f"Relevé intermédiaire du {cursor} absent.")
        cursor += DAY
    opening = flex.book(start, days[start])
    # A dividend on the previous US statement can fall after midnight in Paris.
    carry = flex.movements({start: days[start]}, start, since=t1)
    opening = _before(opening, carry)
    if evening:
        if capture is None:
            raise flex.PendingStatement("Relevé de clôture indisponible avant minuit.")
        from .broker import snapshot

        closing, flows = snapshot(capture, opening, end, now, since=t1)
        flows = carry + flows
    else:
        if end not in days:
            raise flex.PendingStatement(f"Relevé de clôture du {end} absent.")
        closing = flex.book(end, days[end])
        entries = flex.movements(days, start, since=t1)
        closing = _before(closing, [f for f in entries if f.at >= t2])
        flows = [f for f in entries if f.at < t2]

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
        provisional=evening,
        t1=t1,
        t2=t2,
        rates=rates,
    )
