"""Two-snapshot attribution. Decimal amounts are not rounded until display."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal as D

ZERO = D(0)


def number(value: object) -> D:
    n = D(str(value))
    if not n.is_finite():
        raise ValueError("Montant non fini.")
    return n


@dataclass(frozen=True)
class Position:
    symbol: str
    currency: str
    quantity: D
    value: D  # signed market value in the instrument's currency
    isin: str = ""

    @property
    def sp500(self) -> bool:
        # MCP may only expose the trading symbol, whereas Flex supplies the ISIN.
        return self.isin == "IE00B5BMR087" if self.isin else self.symbol == "SXR8"


@dataclass(frozen=True)
class Book:
    day: date
    positions: dict[str, Position]  # IBKR contract ID, never displayed
    cash: dict[str, D]
    fx: dict[str, D]  # EUR per currency unit

    def total(self) -> D:
        if self.fx.get("EUR") != 1 or "USD" not in self.fx or any(x <= 0 for x in self.fx.values()):
            raise ValueError("Taux de conversion invalides.")
        try:
            cash_value = sum(v * self.fx[c] for c, v in self.cash.items())
            return cash_value + sum(p.value * self.fx[p.currency] for p in self.positions.values())
        except KeyError:
            raise ValueError("Taux de change absent pour une devise du compte.") from None


@dataclass(frozen=True)
class Flow:
    currency: str
    amount: D  # signed cash leg, excluding the principal of any external transfer
    contract: str | None = None
    quantity: D = ZERO
    conversion: bool = False
    at: datetime | None = None
    instrument: Position | None = None  # also identifies round trips inside a period


@dataclass(frozen=True)
class Row:
    symbol: str
    currency: str | None  # Attribution currency, which can differ from the listing.
    initial_weight: D
    final_weight: D
    local_return: D | None
    eur_return: D | None
    gain: D
    contribution: D
    fixed_contribution: D
    sp500: bool = False


@dataclass(frozen=True)
class UsdCash:
    opening: D
    closing: D
    opening_weight: D
    closing_weight: D
    income: D  # Signed credits and fees, excluding trades and currency conversions.


@dataclass(frozen=True)
class Report:
    start: date
    end: date
    initial: D
    final: D
    fixed_usd_gain: D
    index_start: D
    index_end: D
    index_eur: D
    index_usd: D
    rows: list[Row]
    cash: Row
    usd_cash: UsdCash | None
    provisional: bool
    opening_rate: D
    closing_rate: D
    change: D  # Additive FX contribution relative to initial EUR equity.
    t1: datetime | None
    t2: datetime | None

    @property
    def eur(self) -> D:
        return (self.final - self.initial) / self.initial

    @property
    def fixed(self) -> D:
        return sum(row.fixed_contribution for row in self.rows) + self.cash.fixed_contribution


def calculate(
    start: Book,
    end: Book,
    flows: Iterable[Flow],
    index: tuple[D, D],
    *,
    provisional: bool = False,
    t1: datetime | None = None,
    t2: datetime | None = None,
    rates: dict[datetime, D] | None = None,
    close_to_close: bool = False,
) -> Report:
    """Attribute security P&L, cash FX and conversions exactly once.

    No owner flows are allowed. Each return contribution is a fraction of
    opening equity, including cash. FX conversions are internal transfers.
    Closing auctions belong to the session that just ended, whereas an
    entry at midnight belongs to the new civil day.
    """
    initial, final = start.total(), end.total()
    if (
        (close_to_close and t1 is None)
        or (t1 is None) != (t2 is None)
        or (t1 and (t1.utcoffset() is None or t2.utcoffset() is None or t1 >= t2))
    ):
        raise ValueError("Bornes temporelles invalides.")
    if start.day > end.day or (start.day == end.day and not t1) or min(initial, final, *index) <= 0:
        raise ValueError("Dates ou valeurs de référence invalides.")
    flows = list(flows)
    instruments = {f.contract: f.instrument for f in flows if f.contract and f.instrument}
    instruments.update(start.positions)
    instruments.update(end.positions)
    by_contract = defaultdict(list)
    cash_delta = defaultdict(D)
    for flow in flows:
        if t1 and (
            flow.at is None
            or flow.at.utcoffset() is None
            or not (t1 < flow.at <= t2 if close_to_close else t1 <= flow.at < t2)
        ):
            raise ValueError("Opération en dehors de la période.")
        if flow.currency not in start.fx or flow.currency not in end.fx:
            raise ValueError("Change manquant pour une opération.")
        if flow.contract is not None and flow.contract not in instruments:
            raise ValueError("Opération sans position identifiable aux deux bornes.")
        cash_delta[flow.currency] += flow.amount
        by_contract[flow.contract].append(flow)

    # Catch missing conversions, fees and owner flows before computing a return.
    for c in start.cash.keys() | end.cash.keys() | cash_delta.keys():
        if c not in start.fx or c not in end.fx:
            raise ValueError("Taux manquant pour les liquidités.")
        delta = end.cash.get(c, ZERO) - start.cash.get(c, ZERO)
        if abs(delta - cash_delta[c]) > D("0.02"):
            raise ValueError("Mouvements de trésorerie incomplets ou flux externe à vérifier.")

    rows = []
    reclassification = ZERO
    q0_usd, q1_usd = start.fx["USD"], end.fx["USD"]
    for key in sorted(instruments):
        old, new = start.positions.get(key), end.positions.get(key)
        p = instruments[key]
        code = p.currency
        if code not in {"USD", "EUR"}:
            raise ValueError("Devise sans règle d’attribution.")
        if old and new and old.currency != new.currency:
            raise ValueError("Changement de devise sur une position.")
        if code not in start.fx or code not in end.fx:
            raise ValueError("Cours de change absent pour une ligne.")
        q0, q1 = old.quantity if old else ZERO, new.quantity if new else ZERO
        items = by_contract[key]
        if any(f.instrument and f.instrument.currency != code for f in items):
            raise ValueError("Devise de transaction différente de la cotation.")
        if t1:
            inventory = q0
            for item in sorted(items, key=lambda f: f.at):
                inventory += item.quantity
                if inventory < 0:
                    raise ValueError("Vente supérieure à la quantité détenue.")
        if min(q0, q1) < 0 or abs(q1 - q0 - sum(f.quantity for f in items)) > D("0.00000001"):
            raise ValueError("Quantités non rapprochées ou vente à découvert.")
        v0 = old.value * start.fx[code] if old else ZERO
        v1 = new.value * end.fx[code] if new else ZERO
        # The opening position bears the FX move. Cash legs are marked at the
        # closing rate for actual EUR and the opening rate for constant USD.
        gain = v1 - v0 + sum(f.amount * end.fx[f.currency] for f in items)
        fixed = (
            (new.value * start.fx[code] if new else ZERO)
            - v0
            + sum(f.amount * start.fx[f.currency] for f in items)
        )
        purchases = [f for f in items if f.quantity > 0]
        capital = v0 - sum(f.amount * start.fx[f.currency] for f in purchases)
        capital_eur = v0 - sum(f.amount * end.fx[f.currency] for f in purchases)
        if p.sp500 and code == "EUR":
            # Use the ETF actually held. Each fill and fee has its own FX timestamp.
            def to_usd(flow: Flow) -> D:
                if flow.currency == "USD":
                    return flow.amount
                if flow.currency != "EUR" or not rates or flow.at not in rates or rates[flow.at] <= 0:
                    raise ValueError("Taux d’exécution manquant pour le fonds S&P 500.")
                return flow.amount / rates[flow.at]

            usd_gain = v1 / q1_usd - v0 / q0_usd + sum(map(to_usd, items))
            capital = v0 - sum(map(to_usd, purchases)) * q0_usd
            reclassification += usd_gain * q0_usd - fixed
            fixed = usd_gain * q0_usd
        if min(capital, capital_eur) <= 0:
            raise ValueError("Capital exposé inconnu.")
        rows.append(
            Row(
                p.symbol,
                "USD" if p.sp500 else code,
                v0 / initial,
                v1 / final,
                fixed / capital,
                gain / capital_eur,
                gain,
                gain / initial,
                fixed / initial,
                p.sp500,
            )
        )

    cash0 = sum(v * start.fx[c] for c, v in start.cash.items())
    cash1 = sum(v * end.fx[c] for c, v in end.cash.items())
    cash_gain = sum(v * (end.fx[c] - start.fx[c]) for c, v in start.cash.items())
    cash_gain += sum(f.amount * end.fx[f.currency] for f in by_contract[None])
    cash_fixed = sum(f.amount * start.fx[f.currency] for f in by_contract[None] if not f.conversion)
    cash_currencies = {f.currency for f in by_contract[None] if not f.conversion}
    usd_cash = None
    if "USD" in start.cash or "USD" in end.cash:
        opening, closing = start.cash.get("USD", ZERO), end.cash.get("USD", ZERO)
        usd_cash = UsdCash(
            opening,
            closing,
            opening * q0_usd / initial,
            closing * q1_usd / final,
            sum((f.amount for f in by_contract[None] if f.currency == "USD" and not f.conversion), ZERO),
        )
    cash = Row(
        "Liquidités",
        "USD" if cash_currencies == {"USD"} else "EUR",
        cash0 / initial,
        cash1 / final,
        ZERO if not cash_currencies and (cash0 or cash1) else None,
        None,
        cash_gain,
        cash_gain / initial,
        cash_fixed / initial,
    )

    total_gain = sum(r.gain for r in rows) + cash.gain
    if abs(total_gain - (final - initial)) > D("0.005"):
        raise ValueError("Écart de rapprochement supérieur au demi-centime.")
    for field in ("initial_weight", "final_weight"):
        if abs(sum(getattr(r, field) for r in [*rows, cash]) - 1) > D("1e-12"):
            raise ValueError("Les poids ne totalisent pas 100 %.")
    # Reprice the whole account separately to check constant-currency attribution.
    fixed_end = Book(end.day, end.positions, end.cash, start.fx).total()
    exchanged = sum(f.amount * start.fx[f.currency] for f in by_contract[None] if f.conversion)
    fixed_gain = fixed_end - initial - exchanged + reclassification
    attributed = sum(row.fixed_contribution for row in rows) * initial + cash_fixed
    if abs(attributed - fixed_gain) > D("0.005"):
        raise ValueError("Écart de rapprochement à change constant.")
    # Value the FX bridge independently of the waterfall. The EUR-listed fund
    # has already been translated to USD, so unwind that adjustment exactly once.
    final_usd = end.cash.get("USD", ZERO) + sum(
        p.value for p in end.positions.values() if p.currency == "USD"
    )
    fx_gain = final_usd * (q1_usd - q0_usd) + exchanged - reclassification
    if abs(attributed + fx_gain - (final - initial)) > D("0.005"):
        raise ValueError("Le change et les gains locaux divergent de la variation du compte.")
    growth = index[1] / index[0]
    return Report(
        start.day,
        end.day,
        initial,
        final,
        fixed_gain / start.fx["USD"],
        *index,
        growth * end.fx["USD"] / start.fx["USD"] - 1,
        growth - 1,
        sorted(rows, key=lambda x: -x.gain),
        cash,
        usd_cash,
        provisional,
        q0_usd,
        q1_usd,
        fx_gain / initial,
        t1,
        t2,
    )
