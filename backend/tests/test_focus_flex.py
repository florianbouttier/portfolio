from datetime import date, datetime, timezone
from pathlib import Path

import polars as pl
import pytest

from app.services import focus_flex
from app.services.focus_flex import FocusFlex, read_focus_flex


DAY = date(2025, 1, 14)
PREVIOUS = date(2025, 1, 13)


@pytest.fixture(autouse=True)
def synthetic_accounts(monkeypatch, tmp_path: Path):
    monkeypatch.delenv("IBKR_FLEX_TIMEZONE", raising=False)
    monkeypatch.setattr(focus_flex.settings, "ibkr_dir", tmp_path)
    positions = pl.DataFrame({"account_id": ["one", "two"], "account": ["CTO", "PEA"]})
    monkeypatch.setattr(focus_flex, "read_current_positions", lambda: positions)


def statement(owner, day, symbol, rate, trades=""):
    return f"""
    <FlexStatement accountId="{owner}" toDate="{day}">
      <OpenPositions>
        <OpenPosition symbol="{symbol}" listingExchange="AEB"/>
      </OpenPositions>
      <ConversionRates>
        <ConversionRate reportDate="{day}" fromCurrency="USD" toCurrency="EUR" rate="{rate}"/>
      </ConversionRates>
      <Trades>{trades}</Trades>
    </FlexStatement>
    """


def archive(tmp_path, stamp, body):
    (tmp_path / f"flex_statement_{stamp}.xml").write_text(f"<FlexStatements>{body}</FlexStatements>")


def test_latest_execution_and_previous_inventory_are_kept_for_partial_total(tmp_path):
    trade = """
      <Trade symbol="NEW" currency="EUR" tradeID="123" buySell="BUY" quantity="2"
             dateTime="20250114;033021" tradePrice="50" ibCommission="-1.25" />
    """
    archive(tmp_path, "01", statement("two", "20250114", "OUTDATED", 0.9))
    archive(tmp_path, "02", statement("two", "20250113", "PEAONLY", 0.8))
    archive(tmp_path, "03", statement("one", "20250113", "SOLD", 0.8)
            + statement("one", "20250114", "NEW", 0.9, trade + trade)
            + statement("one", "20250115", "FUTURE", 1.1))

    cto = read_focus_flex("CTO", DAY)
    assert (cto.previous_day, cto.closing_day) == (PREVIOUS, DAY)
    assert cto.listings == {"SOLD": "AEB", "NEW": "AEB"}
    assert cto.trades == [{
        "timestamp": datetime(2025, 1, 14, 8, 30, 21, tzinfo=timezone.utc),
        "symbol": "NEW", "quantity": 2, "currency": "EUR", "price": 50, "action": "BUY", "fees": 1.25,
        "fee_currency": "EUR",
    }]
    pea = read_focus_flex("PEA", DAY)
    assert pea.previous_day == PREVIOUS and pea.closing_day is None
    assert not pea.trades and not pea.closing_fx
    total = read_focus_flex("TOTAL", DAY)
    assert total.previous_day == PREVIOUS and total.closing_day is None
    assert total.trades == cto.trades
    assert total.listings == {"SOLD": "AEB", "NEW": "AEB", "PEAONLY": "AEB"}
    assert total.previous_fx == {"EUR": 1.0, "USD": 0.8}
    assert total.closing_fx == {"EUR": 1.0, "USD": 0.9}


def test_total_keeps_distinct_fills_and_native_fees_without_fx_trades(tmp_path):
    trade = """
        <Trade symbol="SOLD" listingExchange="IBIS2" exchange="SMART" tradeID="x"
               dateTime="20250114;043025" currency="USD" buySell="SELL" quantity="-1"
               tradePrice="42" ibCommission="-2" ibCommissionCurrency="EUR" />
        <Trade symbol="EUR.USD" assetCategory="CASH" />
        <Trade symbol="SOLD" levelOfDetail="ORDER" />
        <Trade symbol="OTHER" accountId="another" />
    """
    archive(tmp_path, "01", statement("one", "20250114", "AAA", 1, trade))
    archive(tmp_path, "02", statement("one", "20250114", "AAA", 0.8, trade)
            + statement("two", "20250114", "BBB", 0.8, trade))
    total = read_focus_flex("TOTAL", DAY)
    assert total.closing_day == DAY
    assert total.closing_fx["USD"] == 0.8
    assert total.listings["SOLD"] == "IBIS2"
    assert len(total.trades) == 2
    assert all(t["action"] == "SELL" and t["quantity"] == 1 for t in total.trades)
    assert all(t["fees"] == 2 and t["fee_currency"] == "EUR" for t in total.trades)


@pytest.mark.parametrize(("stamp", "zone", "utc_hour"), [
    ("20250702;031234", "America/New_York", 7),
    ("2025-07-02 03:12:34", "Europe/Paris", 1),
    ("2025-07-02T03:12:34+01:00", "America/New_York", 2),
    ("20250702;031234Z", "Europe/Paris", 3),
])
def test_execution_preserves_seconds_dst_and_explicit_offset(monkeypatch, stamp, zone, utc_hour):
    monkeypatch.setenv("IBKR_FLEX_TIMEZONE", zone)
    assert focus_flex._execution_time(stamp) == datetime(2025, 7, 2, utc_hour, 12, 34, tzinfo=timezone.utc)


def test_no_trustworthy_statement_or_account_returns_empty(tmp_path, monkeypatch):
    assert read_focus_flex("TOTAL", DAY) == FocusFlex()
    archive(tmp_path, "01", "<broken>")
    assert read_focus_flex("TOTAL", DAY) == FocusFlex()
    archive(tmp_path, "01", statement("one", "20250114", "TEST", 1))
    assert read_focus_flex("PEA", DAY) == FocusFlex()
    conflict = pl.DataFrame({"account_id": ["one", "one"], "account": ["CTO", "PEA"]})
    monkeypatch.setattr(focus_flex, "read_current_positions", lambda: conflict)
    assert read_focus_flex("CTO", DAY) == FocusFlex()
