"""Offline close-to-close checks with fictitious books only."""

from dataclasses import replace
from datetime import date, datetime, timedelta
from decimal import Decimal as D
from xml.etree import ElementTree as ET

import pytest
from app.closing_report import __main__ as cli
from app.closing_report import flex, market, period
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
    monkeypatch.setattr(market, "sp500_at", lambda a, b: INDEX)
    monkeypatch.setattr(period.fx, "eur_per_usd", lambda instants: {t: D("0.8") for t in instants})
    return docs


def test_morning_and_explicit_day_agree_and_never_serve_old_files(tmp_path, capsys, offline):
    args = ["--output-dir", str(tmp_path)]
    target = tmp_path / f"alpharank-{END}.png"
    assert cli.main([*args, "--mode", "soir"], now=EVENING) == 0
    evening = tmp_path / f"alpharank-cloture-{START}_{END}.png"
    assert capsys.readouterr().out.strip() == str(evening)
    assert evening.exists() and not target.exists()
    for target_args in (
        ["--mode", "matin"],
        ["--date", str(END)],
        ["--t1", "2025-03-10", "--t2", "2025-03-11"],
    ):
        assert cli.main([*args, *target_args], now=MORNING) == 0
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
    monkeypatch.setattr(period, "build", lambda *args: pytest.fail("No account access expected"))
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
    usd, local, fx_step, eur, total = waterfall(report)
    assert (usd.label, usd.currency, usd.local_return) == ("AAA", "USD", D("0.1"))
    assert (eur.label, eur.currency, eur.local_return) == ("BBB", "EUR", -D(3) / 40)
    assert usd.start == local.start == total.start == 0
    assert usd.end == local.end == fx_step.start
    assert fx_step.end == eur.start
    assert eur.end == total.end == report.eur
    assert [s.delta * report.initial for s in (usd, local, fx_step, eur, total)] == [8, 8, 19, -3, 24]
    assert local.is_total and total.is_total and not fx_step.is_total


def test_waterfall_includes_cash_income_and_negative_totals():
    from app.closing_report.image import render, waterfall

    start = flex.book(START, statement(START))
    end = flex.book(END, statement(END, price=8, rate="0.7", cash=51))
    report = calculate(start, end, [Flow("EUR", D(1))], INDEX)
    stock, local, fx, cash, total = waterfall(report)
    assert cash.label == "Liquidités" and cash.start == fx.end
    assert stock.end == local.end == fx.start
    assert local.end + cash.delta == pytest.approx(report.fixed)
    assert total.end == pytest.approx(cash.end) == report.eur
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


def test_sxr8_eur_listing_measured_in_usd_at_fills_and_bounds():
    from app.closing_report.image import waterfall

    t1, t2 = period.midnight(START), period.midnight(END)
    t = t1.replace(hour=9)
    # Buy at EUR 50 = USD 100, pay EUR 1 = USD 2. At T2, EUR 55 = USD 110.
    start = Book(START, {}, {"EUR": D(100)}, {"EUR": D(1), "USD": D("0.8")})
    end = Book(
        END, {"fund": Position("SXR8", "EUR", D(1), D(55))}, {"EUR": D(49)}, {"EUR": D(1), "USD": D("0.5")}
    )
    trades = flex.execution("STK", "SXR8", "EUR", "fund", D(1), D(-50), D(-1), "EUR", at=t)
    with pytest.raises(ValueError, match="exécution"):
        calculate(start, end, trades, INDEX, t1=t1, t2=t2)
    r = calculate(start, end, trades, INDEX, t1=t1, t2=t2, rates={t: D("0.5")})
    assert r.rows[0].local_return == D("0.08") and r.rows[0].eur_return == D("0.08")
    assert r.fixed_usd_gain == 8
    fund, subtotal, change, total = waterfall(r)
    assert fund.currency == "USD" and fund.delta == D(8) / 125
    assert subtotal.end == change.start and change.delta == -D("0.024")
    assert total.end == change.end == D("0.04")
    # Same EUR ledger, a different purchase-time exchange rate only changes attribution.
    other = calculate(start, end, trades, INDEX, t1=t1, t2=t2, rates={t: D(1)})
    assert other.fixed_usd_gain == 59 and other.eur == r.eur


def test_sp500_held_through_period_is_not_converted_twice():
    start = Book(
        START,
        {"fund": Position("ALT", "EUR", D(1), D(80), "IE00B5BMR087")},
        {"EUR": D(20)},
        {"EUR": D(1), "USD": D("0.8")},
    )
    end = Book(
        END,
        {"fund": Position("ALT", "EUR", D(1), D(90), "IE00B5BMR087")},
        {"EUR": D(20)},
        {"EUR": D(1), "USD": D("0.9")},
    )
    r = calculate(start, end, [], INDEX)
    assert r.rows[0].currency == "USD" and r.rows[0].local_return == 0
    assert r.fixed == 0 and r.change == r.eur == D("0.1")


def test_week_with_intra_period_round_trip_and_exact_time_boundaries():
    t1, t2 = period.boundary("2025-03-24"), period.boundary("2025-03-31")
    assert t2.timestamp() - t1.timestamp() == 167 * 3600
    assert period.boundary("2025-03-30T22:00:00Z") == t2
    for invalid in ("2025-03-31T12:00:00+02:00", "2025-03-31T00:00:00"):
        with pytest.raises(ValueError):
            period.boundary(invalid)
    start = Book(t1.date(), {}, {"EUR": D(100)}, {"EUR": D(1), "USD": D("0.8")})
    end = replace(start, day=t2.date(), cash={"EUR": D(110)})
    buy = flex.execution("STK", "EURF", "EUR", "x", D(1), D(-50), D(0), "EUR", at=t1)
    sell = flex.execution("STK", "EURF", "EUR", "x", D(-1), D(60), D(0), "EUR", at=t2 - period.DAY)
    r = calculate(start, end, buy + sell, INDEX, t1=t1, t2=t2)
    assert r.rows[0].local_return == D("0.2") and r.eur == D("0.1")
    with pytest.raises(ValueError, match="dehors"):
        calculate(start, end, [*buy, replace(sell[0], at=t2)], INDEX, t1=t1, t2=t2)
    with pytest.raises(ValueError, match="supérieure"):
        calculate(
            start, end, [replace(buy[0], at=t2 - period.DAY), replace(sell[0], at=t1)], INDEX, t1=t1, t2=t2
        )


def test_period_uses_same_bounds_and_carries_after_midnight_income(monkeypatch, offline):
    # A payment on Friday's NY statement reaches Paris on Saturday.
    t1 = period.boundary("2025-03-08")
    t2 = period.boundary("2025-03-11")
    ET.SubElement(
        offline[START].find("CashTransactions"),
        "CashTransaction",
        type="Broker Interest Received",
        currency="EUR",
        amount="2",
        dateTime="2025-03-07T20:00:00-05:00",
    )
    seen = []

    def index(a, b):
        seen.append((a, b))
        return INDEX

    def rates(times):
        assert times == {t1, t2}
        return {t1: D("0.8"), t2: D("0.9")}

    monkeypatch.setattr(market, "sp500_at", index)
    monkeypatch.setattr(period.fx, "eur_per_usd", rates)
    r = period.build(t1, t2, MORNING)
    assert seen == [(t1, t2)]
    assert r.initial == 88 and r.final == D("99.5") and r.cash.gain == 2
    with pytest.raises(ValueError, match="futures"):
        period.build(t1, t2 + period.DAY, MORNING)


def test_month_requires_intermediate_statements(offline):
    t1 = period.boundary("2025-03-08")
    t2 = period.boundary("2025-04-08")
    offline[t2.date() - period.DAY] = statement(t2.date() - period.DAY)
    with pytest.raises(flex.PendingStatement, match="intermédiaire"):
        period.build(t1, t2, t2)


def test_zero_cash_return_and_full_nav_dilution_on_late_purchase():
    t1 = period.boundary("2025-03-10")
    t2 = period.boundary("2025-03-11")
    rates = {"EUR": D(1), "USD": D("0.8")}
    opening = Book(START, {}, {"USD": D(1000)}, rates)
    final = Book(END, {"a": Position("AAA", "USD", D(2), D(220))}, {"USD": D(800)}, rates)
    buy = flex.execution("STK", "AAA", "USD", "a", D(2), D(-200), D(0), "USD", at=t1.replace(hour=20))
    r = calculate(opening, final, buy, INDEX, t1=t1, t2=t2)
    assert r.cash.local_return == r.cash.fixed_contribution == r.usd_cash.income == 0
    assert (r.usd_cash.opening_weight, r.usd_cash.closing_weight) == (1, D(800) / 1020)
    assert r.rows[0].local_return == D("0.10")
    assert r.fixed == r.eur == D("0.02") and r.fixed_usd_gain == 20
    # Delaying purchases when the fill price does not change never prorates P&L.
    later = [replace(buy[0], at=t2 - timedelta(seconds=1))]
    assert calculate(opening, final, later, INDEX, t1=t1, t2=t2) == r


def test_cash_only_moves_with_fx_and_paid_income_is_explicit():
    opening = Book(START, {}, {"USD": D(200)}, {"EUR": D(1), "USD": D("0.8")})
    final = replace(opening, day=END, fx={"EUR": D(1), "USD": D("0.9")})
    flat = calculate(opening, final, [], INDEX)
    assert flat.cash.local_return == flat.fixed == flat.fixed_usd_gain == 0
    assert flat.change == flat.eur == D("0.125")
    paid = calculate(opening, replace(final, cash={"USD": D(201)}), [Flow("USD", D(1))], INDEX)
    assert paid.usd_cash.income == paid.fixed_usd_gain == 1
    assert paid.fixed == D("0.005")


@pytest.mark.parametrize("end_date", ["2025-01-08", "2025-02-01", "2025-07-01", "2026-01-01"])
def test_periods_replay_identically_at_different_run_dates(end_date, monkeypatch):
    t1, t2 = period.boundary("2025-01-01"), period.boundary(end_date)

    def statements(begin, end):
        days = {}
        day = begin
        while day <= end:
            if day.weekday() < 5:
                days[day] = statement(day, price=11 if day == end else 10)
            day += period.DAY
        return days

    monkeypatch.setattr(flex, "statements", statements)
    monkeypatch.setattr(market, "sp500_at", lambda a, b: INDEX)
    monkeypatch.setattr(period.fx, "eur_per_usd", lambda instants: {i: D("0.8") for i in instants})
    now = period.build(t1, t2, t2)
    later = period.build(t1, t2, t2 + period.DAY * 730)
    assert now == later and now.t1 == t1 and now.t2 == t2
    assert now.fixed_usd_gain == 5 and now.eur == D(4) / 90
    with pytest.raises(ValueError, match="futures"):
        period.build(t1, t2, t2 - timedelta(seconds=1))


def test_replay_does_not_hide_valid_daily_if_start_of_month_is_missing(tmp_path, capsys, offline):
    day = date(2026, 12, 31)
    offline.clear()
    for i in range(2):
        stamp = day - timedelta(days=i)
        offline[stamp] = statement(stamp)
    args = ["--mode", "soir", "--replay", str(day), "--output-dir", str(tmp_path)]
    now = datetime.fromisoformat("2027-01-02T07:15+01:00")
    assert cli.main(args, now=now) == 3
    output = capsys.readouterr()
    assert output.out.strip() == str(tmp_path / "alpharank-cloture-2026-12-30_2026-12-31.png")
    assert "FLEX_EN_ATTENTE Semaine" in output.err and "FLEX_EN_ATTENTE Mois" in output.err
    with pytest.raises(SystemExit):
        cli.main([*args, "--mcp-stdin"], now=now)
    assert cli.main(args, now=EVENING) == 2  # A replay cannot anticipate tomorrow.


def test_morning_month_start_can_fall_on_a_sunday(tmp_path, offline, capsys):
    start = date(2026, 1, 30)
    for i in range(29):
        day = start + timedelta(days=i)
        if day.weekday() < 5:
            offline[day] = statement(day)
    now = datetime.fromisoformat("2026-03-01T07:15+01:00")
    assert cli.main(["--mode", "matin", "--output-dir", str(tmp_path)], now=now) == 0
    assert capsys.readouterr().out.strip() == str(tmp_path / "alpharank-mois-2026-02-01_2026-03-01.png")


def test_year_end_recovery_uses_one_read_only_statement_for_all_five_images(tmp_path, offline, monkeypatch, capsys):
    from scripts import sync_ibkr

    first, end = date(2026, 11, 30), date(2026, 12, 31)
    now = datetime.fromisoformat("2027-01-01T07:15:00+01:00")
    offline.clear()
    for i in range((end - first).days):
        day = first + timedelta(days=i)
        if day.weekday() < 5:
            offline[day] = statement(day)
    calls = []

    def available():
        calls.append(True)
        doc = statement(end, price=11)
        doc.set("accountId", "test")
        return ET.tostring(doc, encoding="unicode")

    monkeypatch.setattr(sync_ibkr, "read_configured_statement", available)
    monkeypatch.setattr(sync_ibkr, "persist_ibkr_sync", lambda *a, **k: pytest.fail("No import"))
    args = ["--output-dir", str(tmp_path), "--mode", "matin"]
    assert cli.main(args, now=now) == 3
    assert not capsys.readouterr().out and not calls
    assert cli.main([*args, "--read-flex"], now=now) == 0
    paths = capsys.readouterr().out.splitlines()
    assert len(paths) == len(set(paths)) == 5
    assert sum("cloture" in p.rsplit("/", 1)[-1] for p in paths) == 3
    for path in paths:
        with Image.open(path) as im:
            im.verify()
    retry = ["--mode", "soir", "--replay", str(end), "--missing-only", "--read-flex"]
    assert cli.main([*retry, "--output-dir", str(tmp_path)], now=now) == 0
    assert cli.main([*args, "--read-flex"], now=now) == 0
    assert not capsys.readouterr().out and len(calls) == 1
    assert end not in offline
