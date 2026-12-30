"""Read-only, provisional close from one contemporaneous IBKR MCP capture."""

from datetime import date, datetime, timedelta
from decimal import Decimal as D
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from . import flex, market
from .performance import ZERO, Book, Flow, Position


class _Record(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, str_min_length=1, allow_inf_nan=False)


class _Holding(_Record):
    asset_class: Literal["STK"]
    contract_description: str
    contract_id: int = Field(strict=True, gt=0)
    currency: Literal["EUR", "USD"]
    market_price: D = Field(gt=0)
    market_value: D = Field(gt=0)
    position: D = Field(gt=0)


class _Balance(_Record):
    currency: Literal["BASE", "EUR", "USD"]
    exchange_rate: D = Field(gt=0)
    cash_balance: D
    stock_market_value: D = Field(ge=0)


class _Trade(_Record):
    trade_id: str
    symbol: str
    currency: Literal["EUR", "USD"]
    sec_type: Literal["CASH", "STK"]
    side: Literal["BUY", "SELL"]
    trade_time: str
    size: D = Field(gt=0)
    price: D = Field(gt=0)
    commission: D


class _Capture(_Record):
    observed_at: str
    positions: list[_Holding]
    balances: list[_Balance]
    trades: list[_Trade]


def _time(value: str) -> datetime:
    try:
        instant = datetime.fromisoformat(value)
    except ValueError:
        raise ValueError("Horodatage IBKR invalide.") from None
    if instant.utcoffset() is None:
        raise ValueError("Fuseau horaire IBKR absent.")
    return instant


def _book(data: _Capture, day: date) -> Book:
    balances = {b.currency: b for b in data.balances}
    if len(data.balances) != 3 or balances.keys() != {"BASE", "EUR", "USD"}:
        raise ValueError("Soldes IBKR incomplets ou dupliqués.")
    base = balances.pop("BASE")
    fx = {c: b.exchange_rate for c, b in balances.items()}
    cash = {c: b.cash_balance for c, b in balances.items()}
    if fx["EUR"] != 1 or base.exchange_rate != 1:
        raise ValueError("Devise de référence IBKR incohérente.")
    for field in ("cash_balance", "stock_market_value"):
        total = sum(getattr(b, field) * fx[c] for c, b in balances.items())
        if abs(total - getattr(base, field)) > D("0.02"):
            raise ValueError("Soldes par devise incompatibles avec le total IBKR.")

    positions = {}
    for p in data.positions:
        key = str(p.contract_id)
        symbol = p.contract_description.split("@", 1)[0].strip().upper()
        # A quoted price may be rounded to cents while the market value is not.
        error = abs(p.position * p.market_price - p.market_value)
        if key in positions or not symbol or error > D("0.01") + D("0.005") * p.position:
            raise ValueError("Position IBKR dupliquée ou incohérente.")
        positions[key] = Position(symbol, p.currency, p.position, p.market_value)
    for c, balance in balances.items():
        value = sum((p.value for p in positions.values() if p.currency == c), ZERO)
        # Balances and holdings are separate calls and may have different marks.
        if abs(value - balance.stock_market_value) > max(D("0.02"), value * D("0.0025")):
            raise ValueError("Valorisation des titres incompatible avec les soldes IBKR.")
    return Book(day, positions, cash, fx)


def snapshot(
    payload: dict, start: Book, end: date, now: datetime, *, since: datetime | None = None
) -> tuple[Book, list[Flow]]:
    """Return observed holdings and fills since the last complete Flex day.

    With an explicit start, include late trades so the caller can unwind them
    from cash and quantities before applying the regular-session prices.
    """
    try:
        data = _Capture.model_validate(payload)
    except ValidationError:
        raise ValueError("Capture IBKR incomplète ou invalide.") from None
    observed, close = _time(data.observed_at), market.close_time(end)
    if (
        (since is None and market.sessions(end, now)[0] != start.day)
        or not close <= observed <= close + timedelta(minutes=60)
        or not observed <= now <= observed + timedelta(minutes=15)
    ):
        raise ValueError("Capture IBKR hors de la fenêtre de clôture.")

    book = _book(data, end)
    flows = []
    seen = set()
    for trade in data.trades:
        timestamp = _time(trade.trade_time)
        if since is not None:
            if timestamp > observed:
                raise ValueError("Exécution IBKR postérieure à la capture.")
            if timestamp < since:
                continue
        elif timestamp.astimezone(market.NEW_YORK).date() <= start.day or timestamp > close:
            continue
        if trade.trade_id in seen:
            raise ValueError("Exécution IBKR dupliquée.")
        seen.add(trade.trade_id)
        symbol, currency = trade.symbol.upper(), trade.currency
        contract = None
        if trade.sec_type == "CASH":
            if symbol not in book.fx or symbol == currency:
                raise ValueError("Paire de devises IBKR ambiguë.")
            symbol = f"{symbol}.{currency}"
        else:
            matches = {
                k
                for b in (start, book)
                for k, p in b.positions.items()
                if p.symbol == symbol and p.currency == currency
            }
            if len(matches) != 1:
                raise ValueError("Exécution IBKR sans contrat unique.")
            contract = matches.pop()
        qty = trade.size if trade.side == "BUY" else -trade.size
        flows.extend(
            flex.execution(
                trade.sec_type,
                symbol,
                currency,
                contract,
                qty,
                -qty * trade.price,
                -abs(trade.commission),
                currency,
                at=timestamp,
            )
        )
    return book, flows
