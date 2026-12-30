"""Offline close-to-close checks with fictitious books only."""

from dataclasses import replace
from datetime import date, datetime
from decimal import Decimal as D
from xml.etree import ElementTree as ET

import pytest
from app.closing_report import __main__ as cli
from app.closing_report import flex, market
from app.closing_report.performance import Book, Flow, Position, calculate
from PIL import Image

START, END = date(2025, 3, 7), date(2025, 3, 10)
EVENING = datetime.fromisoformat("2025-03-10T16:30:00-04:00")
MORNING = datetime.fromisoformat("2025-03-11T07:15:00+01:00")
INDEX = D(100), D(102)


def statement(day, price=10, rate="0.8", cash=50, qty=5):
    return ET.fromstring(f"""
    <FlexStatement fromDate="{day}" toDate="{day}">
      <ConversionRates>
        <ConversionRate reportDate="{day}" fromCurrency="USD" toCurrency="EUR" rate="{rate}"/>
      </ConversionRates>
      <CashReport>
        <CashReportCurrency toDate="{day}" currency="BASE_SUMMARY" endingCash="{cash}"/>
        <CashReportCurrency toDate="{day}" currency="EUR" endingCash="{cash}"/>
      </CashReport>
      <OpenPositions>
        <OpenPosition assetCategory="STK" levelOfDetail="SUMMARY" symbol="AAA" conid="a"
                      currency="USD" position="{qty}" markPrice="{price}"
                      positionValue="{qty * price}" reportDate="{day}"/>
      </OpenPositions>
      <Trades/><CorporateActions/><CashTransactions/>
    </FlexStatement>""")


def test_attribution_with_fx_buys_and_fees():
    # 100 USD invested + 100 USD cash. Buy a EUR stock with converted cash.
    start = Book(
        START, {"a": Position("AAA", "USD", D(10), D(100))}, {"USD": D(100)}, {"EUR": D(1), "USD": D("0.8")}
    )
    end = Book(
        END,
        {"a": Position("AAA", "USD", D(10), D(110)), "b": Position("BBB", "EUR", D(4), D(42))},
        {"USD": D(50), "EUR": D(2)},
        {"EUR": D(1), "USD": D("0.9")},
    )
    flows = flex.execution("CASH", "EUR.USD", "USD", None, D(43), D(-50), D(0), "USD")
    flows += flex.execution("STK", "BBB", "EUR", "b", D(4), D(-40), D(-1), "EUR")
    r = calculate(start, end, flows, INDEX)
    a, b = r.rows
    assert (r.initial, r.final, r.fixed_usd_gain) == (160, 188, D("11.25"))
    assert (a.gain, b.gain, r.cash.gain) == (19, 1, 8)
    assert a.local_return == D("0.1") and a.eur_return == D(19) / 80
    assert b.eur_return == D(1) / 40
    assert r.eur == D(28) / 160 == sum(line.contribution for line in [a, b, r.cash])
    assert r.fixed == D(9) / 160 and r.cash.fixed_contribution == 0
    assert r.index_usd == D("0.02") and r.index_eur == D("0.1475")


def test_sold_security_dividend_and_foreign_commission():
    days = {END: statement(END)}
    trade = ET.SubElement(
        days[END].find("Trades"),
        "Trade",
        tradeID="sale",
        tradeDate=str(END),
        levelOfDetail="EXECUTION",
        buySell="SELL",
        assetCategory="STK",
        symbol="AAA",
        currency="USD",
        conid="a",
        quantity="-5",
        proceeds="52",
        ibCommissionCurrency="EUR",
        ibCommission="-1",
    )
    ET.SubElement(
        days[END].find("CashTransactions"),
        "CashTransaction",
        type="Dividends",
        currency="USD",
        amount="2",
        conid="a",
    )
    start = flex.book(START, statement(START))
    end = Book(END, {}, {"USD": D(54), "EUR": D(49)}, start.fx)
    r = calculate(start, end, flex.movements(days, START), INDEX)
    assert r.rows[0].final_weight == 0 and r.rows[0].gain == D("2.2")
    assert r.cash.gain == 0
    days[END].find("Trades").append(trade)
    with pytest.raises(ValueError, match="dupliqué"):
        flex.movements(days, START)


def test_cash_must_be_accounted_for_even_if_fx_offsets():
    start = flex.book(START, statement(START))
    end = replace(start, day=END, cash={"USD": D(50), "EUR": D(10)})
    with pytest.raises(ValueError, match="trésorerie"):
        calculate(start, end, [], INDEX)
    with pytest.raises(ValueError, match="Quantités"):
        calculate(start, flex.book(END, statement(END, qty=6)), [], INDEX)
    with pytest.raises(ValueError, match="identifiable"):
        calculate(start, replace(start, day=END), [Flow("EUR", D(1), "unknown")], INDEX)


def test_owner_flows_and_corporate_actions_are_not_returns():
    day = statement(END)
    ET.SubElement(day.find("CashTransactions"), "CashTransaction", type="Deposits/Withdrawals")
    with pytest.raises(ValueError, match="externe"):
        flex.movements({END: day}, START)
    ET.SubElement(day.find("CorporateActions"), "CorporateAction")
    with pytest.raises(ValueError, match="titres"):
        flex.movements({END: day}, START)


def test_flex_checks_both_dates_values_and_owner():
    with pytest.raises(ValueError):
        flex.book(START, statement(END))
    for section, key, wrong in [
        ("CashReport/CashReportCurrency", "endingCash", "51"),
        ("OpenPositions/OpenPosition", "positionValue", "NaN"),
        ("OpenPositions/OpenPosition", "accountId", "other"),
        ("OpenPositions/OpenPosition", "reportDate", str(START)),
    ]:
        day = statement(END)
        day.find(section).set(key, wrong)
        with pytest.raises(ValueError):
            flex.book(END, day)


@pytest.fixture
def offline(monkeypatch):
    docs = {START: statement(START), END: statement(END, price=11)}
    monkeypatch.setattr(flex, "_account_ids", lambda _: {"test"})
    monkeypatch.setattr(flex, "_statements", lambda ids, end: {d: {"test": s} for d, s in docs.items()})
    monkeypatch.setattr(market, "sp500_closes", lambda a, b: INDEX)
    return docs


def test_morning_and_evening_agree_and_never_serve_old_files(tmp_path, capsys, offline):
    args = ["--output-dir", str(tmp_path)]
    target = tmp_path / f"alpharank-{END}.png"
    for mode, now in (("soir", EVENING), ("matin", MORNING)):
        assert cli.main([*args, "--mode", mode], now=now) == 0
        assert capsys.readouterr().out.strip() == str(target)
        assert target.stat().st_mode & 0o077 == 0
        with Image.open(target) as im:
            assert im.format == "PNG"
            im.verify()
    original = target.read_bytes()
    del offline[END]
    assert cli.main([*args, "--mode", "matin"], now=MORNING) == 3
    output = capsys.readouterr()
    assert not output.out and "FLEX_EN_ATTENTE" in output.err
    assert target.read_bytes() == original
    assert cli.main([*args, "--mode", "soir"], now=EVENING) == 3
    assert cli.main([*args, "--mode", "matin"], now=EVENING) == 0
    assert capsys.readouterr().out.strip() == "PAS_DE_SEANCE"
    with pytest.raises(SystemExit):
        cli.main([*args, "--mode", "matin", "--mcp-stdin"], now=MORNING)


def test_rejects_repo_output_even_through_symlink_and_redacts_errors(tmp_path, capsys, offline):
    shortcut = tmp_path / "link"
    shortcut.symlink_to(cli.REPO, target_is_directory=True)
    args = ["--date", str(END), "--output-dir"]
    assert cli.main([*args, str(shortcut)], now=MORNING) == 2
    offline[END].find("OpenPositions/OpenPosition").set("positionValue", "not-for-output")
    assert cli.main([*args, str(tmp_path)], now=MORNING) == 2
    output = capsys.readouterr()
    assert not output.out and "not-for-output" not in output.err
    assert not list(tmp_path.glob("*.png"))


@pytest.mark.parametrize(
    "when, expected",
    [
        ("2025-03-10T13:30:00-04:00", "HORS_CRENEAU"),
        ("2025-11-28T16:30:00-05:00", "HORS_CRENEAU"),
        ("2025-11-27T16:30:00-05:00", "PAS_DE_SEANCE"),
    ],
)
def test_only_one_evening_window(when, expected, capsys, monkeypatch):
    monkeypatch.setattr(cli, "build", lambda *args: pytest.fail("No account access expected"))
    assert cli.main(["--mode", "soir"], now=datetime.fromisoformat(when)) == 0
    assert capsys.readouterr().out.strip() == expected


def test_waterfall_separates_listing_performance_from_cash_and_currency_translation():
    from app.closing_report.image import waterfall

    fx = {"EUR": D(1), "USD": D("0.8")}
    start = Book(START, {"a": Position("AAA", "USD", D(10), D(100))}, {"USD": D(100)}, fx)
    end = Book(
        END,
        {
            "a": Position("AAA", "USD", D(10), D(110)),
            "b": Position("BBB", "EUR", D(4), D(38)),
        },
        {"USD": D(50), "EUR": D(2)},
        {**fx, "USD": D("0.9")},
    )
    flows = flex.execution("CASH", "EUR.USD", "USD", None, D(43), D(-50), D(0), "USD")
    flows += flex.execution("STK", "BBB", "EUR", "b", D(4), D(-40), D(-1), "EUR")
    report = calculate(start, end, flows, INDEX)
    usd, eur, local, fx_step, total = waterfall(report)
    assert (usd.label, usd.currency, usd.local_return) == ("AAA", "USD", D("0.1"))
    assert (eur.label, eur.currency, eur.local_return) == ("BBB", "EUR", -D(3) / 40)
    assert usd.start == local.start == total.start == 0
    assert usd.end == eur.start
    assert eur.end == local.end == fx_step.start
    assert fx_step.end == total.end == report.eur
    assert [s.delta * report.initial for s in (usd, eur, local, fx_step, total)] == [8, -3, 5, 19, 24]
    assert local.is_total and total.is_total and not fx_step.is_total


def test_waterfall_includes_cash_income_and_negative_totals():
    from app.closing_report.image import render, waterfall

    start = flex.book(START, statement(START))
    end = flex.book(END, statement(END, price=8, rate="0.7", cash=51))
    report = calculate(start, end, [Flow("EUR", D(1))], INDEX)
    stock, cash, local, fx, total = waterfall(report)
    assert cash.label == "Liquidités" and cash.start == stock.end
    assert cash.end == local.end == fx.start == report.fixed
    assert total.end == fx.end == report.eur
    assert total.end < local.end < total.start == local.start == 0
    assert render(report).mode == "RGB"


def test_display_rounds_percentages_only_after_computing_steps():
    from app.closing_report.image import pct, render, waterfall

    assert pct(D("0.0065"), 1) == "+0,7 %"
    assert pct(D("-0.0005"), 1) == "−0,1 %"
    assert pct(D("-0.0004"), 1) == "0,0 %"
    book = flex.book(START, statement(START))
    flat = calculate(book, replace(book, day=END), [], INDEX)
    assert all(step.delta == 0 for step in waterfall(flat))
    assert render(flat).mode == "RGB"
