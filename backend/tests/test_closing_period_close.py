"""Offline close-to-close reconciliation. All prices and holdings are synthetic."""

from datetime import date, timedelta
from decimal import Decimal as D
from xml.etree import ElementTree as ET

import pytest
from app.closing_report import flex, market, period


def statement(day, cash, qty=0, mark=100):
    doc = ET.fromstring(f"""
    <FlexStatement fromDate="{day}" toDate="{day}">
      <ConversionRates>
        <ConversionRate reportDate="{day}" fromCurrency="USD" toCurrency="EUR" rate="1"/>
      </ConversionRates>
      <CashReport>
        <CashReportCurrency toDate="{day}" currency="BASE_SUMMARY" endingCash="{cash}"/>
        <CashReportCurrency toDate="{day}" currency="USD" endingCash="{cash}"/>
      </CashReport>
      <OpenPositions/><Trades/><CorporateActions/><CashTransactions/>
    </FlexStatement>""")
    if qty:
        doc.find("OpenPositions").append(
            ET.fromstring(f"""
            <OpenPosition assetCategory="STK" levelOfDetail="SUMMARY" symbol="AAA" conid="1"
                currency="USD" position="{qty}" markPrice="{mark}"
                positionValue="{qty * mark}" reportDate="{day}"/>""")
        )
    return doc


def fill(doc, when, quantity, price, fee=0):
    doc.find("Trades").append(
        ET.fromstring(f"""
        <Trade tradeID="{when.isoformat()}" tradeDate="{doc.get("toDate")}"
            dateTime="{when.isoformat()}" levelOfDetail="EXECUTION"
            buySell="{"BUY" if quantity > 0 else "SELL"}" assetCategory="STK"
            symbol="AAA" currency="USD" conid="1" quantity="{quantity}"
            proceeds="{-quantity * price}" ibCommission="{-fee}"/>""")
    )


@pytest.fixture
def archive(monkeypatch):
    docs = {}
    monkeypatch.setattr(flex, "statements", lambda start, end: docs.copy())
    monkeypatch.setattr(period.fx, "eur_per_usd", lambda times: {t: D(1) for t in times})
    monkeypatch.setattr(market, "sp500_at", lambda t1, t2: (D(100), D(102)))
    monkeypatch.setattr(market, "stock_closes", lambda *_: pytest.fail("Unexpected price lookup"))
    return docs


def test_flex_auctions_belong_to_ending_period_and_late_activity_rolls_over(archive, monkeypatch):
    # US switches to DST between the two sessions, Paris does not.
    t1 = period.boundary("2025-03-07T22:00:00+01:00")
    t2 = period.boundary("2025-03-10T21:00:00+01:00")
    a = archive[t1.date()] = statement(t1.date(), 101, 1)
    b = archive[t2.date()] = statement(t2.date(), 85, 1, 106)
    fill(a, t1, 1, 100)
    ET.SubElement(
        a.find("CashTransactions"),
        "CashTransaction",
        currency="USD",
        dateTime=(t1 + timedelta(seconds=1)).isoformat(),
        type="Broker Interest Received",
        amount="1",
    )
    fill(b, t2, -1, 105)
    fill(b, t2 + timedelta(seconds=1), 1, 120, fee=1)

    def get_rates(times):
        assert times == {t1, t2}
        return {t: D(1) for t in times}

    def index(start, end):
        assert (start, end) == (t1, t2)
        return D(100), D(102)

    monkeypatch.setattr(period.fx, "eur_per_usd", get_rates)
    monkeypatch.setattr(market, "sp500_at", index)
    result = period.build(t1, t2, t2)
    assert period.build(t1, t2, t2 + period.DAY * 400) == result
    assert (result.t1, result.t2, result.provisional) == (t1, t2, False)
    assert (result.initial, result.final, result.fixed) == (200, 206, D("0.03"))
    assert (result.rows[0].gain, result.usd_cash.income, result.usd_cash.closing) == (5, 1, 206)


def test_opening_after_hours_sale_is_restored_and_counted_in_next_period(archive, monkeypatch):
    start, end = date(2025, 3, 10), date(2025, 3, 11)
    t1, t2 = map(market.close_time, (start, end))
    archive[start] = statement(start, 210)
    fill(archive[start], t1 + timedelta(seconds=1), -1, 110)
    archive[end] = statement(end, 210)
    monkeypatch.setattr(market, "stock_closes", lambda *_: {})
    with pytest.raises(ValueError, match="Cours"):
        period.build(t1, t2, t2)
    monkeypatch.setattr(market, "stock_closes", lambda *_: {"AAA": D(100)})
    r = period.build(t1, t2, t2)
    assert (r.initial, r.final, r.rows[0].gain) == (200, 210, 10)


def test_month_uses_flex_until_previous_day_and_only_fills_final_gap_with_mcp(archive, monkeypatch):
    start, end = date(2025, 2, 28), date(2025, 3, 31)
    t1, t2 = map(market.close_time, (start, end))
    early, recent = date(2025, 3, 7), date(2025, 3, 28)
    for i in range((end - start).days):
        day = start + i * period.DAY
        if day.weekday() < 5:
            qty = 0 if day < early else 2 if day < recent else 3
            archive[day] = statement(day, {0: 500, 2: 290, 3: 190}[qty], qty)
    fill(archive[early], market.close_time(early), 2, 105)
    fill(archive[recent], market.close_time(recent), 1, 100)

    def trade(when, price, side="SELL", fee=1):
        return {
            "trade_id": when.isoformat(),
            "symbol": "AAA",
            "currency": "USD",
            "sec_type": "STK",
            "side": side,
            "trade_time": when.isoformat(),
            "size": 1,
            "price": price,
            "commission": fee,
        }

    observed = t2 + timedelta(minutes=5)
    payload = {
        "observed_at": observed.isoformat(),
        "positions": [
            {
                "asset_class": "STK",
                "contract_description": "AAA",
                "contract_id": 1,
                "currency": "USD",
                "position": 1,
                "market_price": 140,
                "market_value": 140,
            }
        ],
        "balances": [
            {
                "currency": c,
                "exchange_rate": 1,
                "cash_balance": 0 if c == "EUR" else 438,
                "stock_market_value": 0 if c == "EUR" else 140,
            }
            for c in ("BASE", "EUR", "USD")
        ],
        "trades": [
            trade(market.close_time(recent), 100, "BUY", 0),
            trade(t2, 120),
            trade(t2 + timedelta(seconds=1), 130),
        ],
    }

    def closes(day, currencies):
        assert day == end and currencies == {"AAA": "USD"}
        return {"AAA": D(125)}

    monkeypatch.setattr(market, "stock_closes", closes)
    with pytest.raises(flex.PendingStatement, match="clôture"):
        period.build(t1, t2, observed)
    result = period.build(t1, t2, observed, payload)
    # Only the sale at the auction is in this period. Rewind the later sale,
    # its fee and the live price to the regular close of the two remaining shares.
    assert result.provisional and result.t2 == t2 and result.t1 == t1
    assert (result.initial, result.final, result.usd_cash.closing) == (500, 559, 309)
    assert result.rows[0].local_return == D(59) / 310
    payload["observed_at"] = (observed + timedelta(minutes=1)).isoformat()
    assert period.build(t1, t2, observed + timedelta(minutes=3), payload) == result
    payload["trades"].pop()
    with pytest.raises(ValueError, match="trésorerie"):
        period.build(t1, t2, observed + timedelta(minutes=3), payload)
    del archive[early]
    with pytest.raises(flex.PendingStatement, match="intermédiaire"):
        period.build(t1, t2, observed + timedelta(minutes=3), payload)


def test_only_exact_closes_or_midnights(archive):
    t1 = period.boundary("2025-11-26T21:00:00Z")
    t2 = period.boundary("2025-11-28T18:00:00Z")  # shortened Friday
    with pytest.raises(ValueError):
        period.boundary("2025-11-28T21:00:00Z")
    with pytest.raises(ValueError):
        period.boundary("2025-11-27T21:00:00Z")  # Thanksgiving
    with pytest.raises(ValueError, match="T1"):
        period.build(period.midnight(t1.date()), t2, t2)
    with pytest.raises(ValueError, match="T2"):
        period.build(t1, t2 + timedelta(minutes=1), t2 + period.DAY)
    with pytest.raises(ValueError, match="futures"):
        period.build(t1, t2, t2 - timedelta(seconds=1))
    with pytest.raises(ValueError, match="capture"):
        period.build(period.midnight(t1.date()), period.midnight(t2.date()), t2, {})
