from __future__ import annotations

from pathlib import Path

import polars as pl
import pytest

from app.core.config import settings
from app.services.ibkr_flex import (
    UnknownCashTransactionError,
    parse_flex_positions,
    parse_flex_transactions,
    persist_ibkr_sync,
)
from app.services.ingest import normalize_transactions
from app.services.portfolio_data import read_latest_position_diffs


SAMPLE_FLEX_XML = """
<FlexQueryResponse>
  <FlexStatements>
    <FlexStatement>
      <Trades>
        <Trade accountId="U123" symbol="AAPL" tradeDate="2026-03-01" buySell="BUY" quantity="10" tradePrice="200" currency="USD" ibCommission="-1.2" netCash="-2001.2" />
        <Trade accountId="U123" symbol="MSFT" tradeDate="2026-03-02" buySell="SELL" quantity="2" tradePrice="400" currency="USD" ibCommission="-1.0" netCash="799.0" />
      </Trades>
      <CashTransactions>
        <CashTransaction accountId="U123" reportDate="2026-03-02" amount="500" currency="EUR" description="Bank deposit" />
        <CashTransaction accountId="U123" reportDate="2026-03-03" amount="-12.5" currency="USD" description="Withholding tax" />
        <CashTransaction accountId="U123" reportDate="2026-03-03" amount="5" currency="USD" description="Dividend payment" />
      </CashTransactions>
      <OpenPositions>
        <OpenPosition accountId="U123" reportDate="2026-03-03" symbol="AAPL" position="8" markPrice="210" positionValue="1680" currency="USD" />
      </OpenPositions>
    </FlexStatement>
  </FlexStatements>
</FlexQueryResponse>
"""


MULTI_DAY_FLEX_XML = """
<FlexQueryResponse>
  <FlexStatements>
    <FlexStatement>
      <Trades>
        <Trade accountId="U123" symbol="AAPL" tradeDate="2026-03-04" buySell="BUY" quantity="2" tradePrice="205" currency="USD" ibCommission="0" netCash="-410" />
        <Trade accountId="U123" symbol="MSFT" tradeDate="2026-03-04" buySell="BUY" quantity="5" tradePrice="400" currency="USD" ibCommission="0" netCash="-2000" />
      </Trades>
      <OpenPositions>
        <OpenPosition accountId="U123" reportDate="2026-03-03" symbol="AAPL" position="10" markPrice="200" positionValue="2000" currency="USD" />
        <OpenPosition accountId="U123" reportDate="2026-03-04" symbol="AAPL" position="12" markPrice="205" positionValue="2460" currency="USD" />
        <OpenPosition accountId="U123" reportDate="2026-03-04" symbol="MSFT" position="5" markPrice="400" positionValue="2000" currency="USD" />
      </OpenPositions>
    </FlexStatement>
  </FlexStatements>
</FlexQueryResponse>
"""


def test_parse_flex_transactions_actions() -> None:
    df = parse_flex_transactions(
        SAMPLE_FLEX_XML,
        account_map={"U123": "CTO"},
        default_account="PEA",
    )

    assert df.height == 5
    actions = sorted(df.get_column("action").to_list())
    assert actions == ["BUY", "DEPOSIT", "DIVIDEND", "SELL", "TAX"]
    assert set(df.get_column("account").to_list()) == {"CTO"}


def test_interest_cash_is_not_external_flow() -> None:
    xml = """
    <FlexQueryResponse><FlexStatements><FlexStatement><CashTransactions>
      <CashTransaction accountId="U123" reportDate="2026-01-02" amount="10.00" currency="EUR" description="Broker interest paid" />
      <CashTransaction accountId="U123" reportDate="2026-02-02" amount="11.45" currency="EUR" description="Credit interest" />
      <CashTransaction accountId="U123" reportDate="2026-03-02" amount="20.00" currency="EUR" description="USD credit int" />
    </CashTransactions></FlexStatement></FlexStatements></FlexQueryResponse>
    """
    normalized = normalize_transactions(parse_flex_transactions(xml))

    assert normalized["action"].to_list() == ["INTEREST"] * 3
    assert normalized["amount"].sum() == pytest.approx(41.45)
    assert normalized["external_flow"].sum() == 0.0
    assert normalized["internal_flow"].sum() == pytest.approx(41.45)


def test_unknown_cash_description_fails_closed() -> None:
    xml = """
    <FlexQueryResponse><FlexStatements><FlexStatement><CashTransactions>
      <CashTransaction accountId="U123" reportDate="2026-01-02" amount="15" currency="EUR" description="Mystery adjustment" />
    </CashTransactions></FlexStatement></FlexStatements></FlexQueryResponse>
    """
    with pytest.raises(UnknownCashTransactionError, match="Mystery adjustment"):
        parse_flex_transactions(xml)


def test_parse_flex_positions() -> None:
    positions = parse_flex_positions(SAMPLE_FLEX_XML, account_map={"U123": "PEA"}, default_account="CTO")
    assert positions.height == 1
    row = positions.to_dicts()[0]
    assert row["account"] == "PEA"
    assert row["symbol"] == "AAPL"
    assert row["quantity"] == 8.0


@pytest.fixture()
def isolated_paths(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "transactions_parquet", tmp_path / "transactions.parquet")
    monkeypatch.setattr(settings, "sample_transactions_parquet", tmp_path / "transactions_sample.parquet")
    monkeypatch.setattr(settings, "ibkr_transactions_parquet", tmp_path / "transactions_ibkr.parquet")
    monkeypatch.setattr(settings, "positions_parquet", tmp_path / "positions_history.parquet")
    monkeypatch.setattr(settings, "positions_current_parquet", tmp_path / "positions_current.parquet")
    monkeypatch.setattr(settings, "positions_daily_diffs_parquet", tmp_path / "positions_daily_diffs.parquet")
    monkeypatch.setattr(settings, "ibkr_dir", tmp_path / "ibkr")


def test_persist_ibkr_sync_writes_files(isolated_paths: None) -> None:
    result = persist_ibkr_sync(
        SAMPLE_FLEX_XML,
        account_map={"U123": "CTO"},
        default_account="CTO",
    )

    assert result["transactions_upserted"] >= 5
    assert result["positions_saved"] == 1
    assert result["positions_history_upserted"] == 1
    assert settings.ibkr_transactions_parquet.exists()
    assert settings.positions_parquet.exists()
    assert settings.positions_current_parquet.exists()
    assert settings.positions_daily_diffs_parquet.exists()

    tx = pl.read_parquet(settings.ibkr_transactions_parquet)
    assert tx.height >= 5


def test_latest_position_diffs_empty_with_single_snapshot(isolated_paths: None) -> None:
    persist_ibkr_sync(
        SAMPLE_FLEX_XML,
        account_map={"U123": "CTO"},
        default_account="CTO",
    )

    diffs = read_latest_position_diffs(account="CTO")
    assert diffs.is_empty()


def test_persist_ibkr_sync_builds_daily_position_diffs(isolated_paths: None) -> None:
    persist_ibkr_sync(
        MULTI_DAY_FLEX_XML,
        account_map={"U123": "CTO"},
        default_account="CTO",
    )

    diffs = read_latest_position_diffs(account="CTO").sort("symbol")
    rows = diffs.to_dicts()

    assert [row["symbol"] for row in rows] == ["AAPL", "MSFT"]
    assert rows[0]["status"] == "INCREASED"
    assert rows[0]["quantity_delta"] == 2.0
    assert rows[1]["status"] == "OPENED"
    assert rows[1]["quantity_delta"] == 5.0
