"""Synthetic IBKR MCP capture on the shortened session after Thanksgiving."""

import json
from dataclasses import replace
from datetime import date, datetime, timedelta
from decimal import Decimal as D
from io import StringIO

import pytest
from app.closing_report import __main__ as cli
from app.closing_report.broker import snapshot
from app.closing_report.performance import Book, Flow, Position, calculate

START = Book(
    date(2025, 11, 26),
    {"42": Position("OLD", "USD", D(1), D(100))},
    {"EUR": D(100), "USD": D(200)},
    {"EUR": D(1), "USD": D("0.80")},
)
END = date(2025, 11, 28)
NOW = datetime.fromisoformat("2025-11-28T19:35:00+01:00")


@pytest.fixture
def payload():
    return {
        "observed_at": "2025-11-28T18:31:00Z",
        "positions": [
            {
                "asset_class": "STK",
                "contract_description": "NEW @AEB",
                "contract_id": 99,
                "currency": "EUR",
                "position": 4,
                "market_price": 21,
                "market_value": 84,
            }
        ],
        "balances": [
            {"currency": "BASE", "exchange_rate": 1, "cash_balance": 261.19, "stock_market_value": 84.10},
            {"currency": "EUR", "exchange_rate": 1, "cash_balance": 59.50, "stock_market_value": 84.10},
            {"currency": "USD", "exchange_rate": 0.81, "cash_balance": 249, "stock_market_value": 0},
        ],
        "trades": [
            {
                "trade_id": "a",
                "symbol": "EUR",
                "currency": "USD",
                "sec_type": "CASH",
                "side": "BUY",
                "trade_time": "2025-11-28T10:00:00Z",
                "size": 40,
                "price": 1.25,
                "commission": 1,
            },
            {
                "trade_id": "b",
                "symbol": "NEW",
                "currency": "EUR",
                "sec_type": "STK",
                "side": "BUY",
                "trade_time": "2025-11-28T12:00:00Z",
                "size": 4,
                "price": 20,
                "commission": -0.5,
            },
            {
                "trade_id": "c",
                "symbol": "OLD",
                "currency": "USD",
                "sec_type": "STK",
                "side": "SELL",
                "trade_time": "2025-11-28T18:00:00Z",
                "size": 1,
                "price": 101,
                "commission": 1,
            },
        ],
    }


def test_closed_position_new_security_and_conversion_reconcile(payload):
    for when in ("2025-11-27T01:00:00Z", "2025-11-28T18:00:01Z"):
        payload["trades"].append(dict(payload["trades"][0], trade_id=when, trade_time=when))
    book, flows = snapshot(payload, START, END, NOW)
    assert book.positions == {"99": Position("NEW", "EUR", D(4), D(84))}
    assert all(f.at is not None for f in flows)
    assert flows[3].at == flows[4].at == datetime.fromisoformat(payload["trades"][1]["trade_time"])
    assert [replace(f, at=None, instrument=None) for f in flows] == [
        Flow("EUR", D(40), conversion=True),
        Flow("USD", D(-50), conversion=True),
        Flow("USD", D(-1)),
        Flow("EUR", D(-80), "99", D(4)),
        Flow("EUR", D("-0.5"), "99"),
        Flow("USD", D(101), "42", D(-1)),
        Flow("USD", D(-1), "42"),
    ]
    report = calculate(START, book, flows, (D(100), D(101)), provisional=True)
    assert report.provisional and report.final == D("345.19")


def test_stdin_fallback_reconciles_every_execution(payload, monkeypatch, tmp_path, capsys):
    def statements(start, end):
        return {start + timedelta(days=n): object() for n in range((end - start).days)}

    monkeypatch.setattr(cli.flex, "statements", statements)
    requests = []

    def quotes(day, currencies):
        requests.append((day, currencies))
        return {"NEW": D(21)}

    monkeypatch.setattr(cli.market, "stock_closes", quotes)
    monkeypatch.setattr(cli.flex, "movements", lambda *args, **kwargs: [])
    monkeypatch.setattr(cli.flex, "book", lambda day, doc: replace(START, day=day))
    monkeypatch.setattr(cli.market, "sp500_at", lambda *args: (D(100), D(101)))
    monkeypatch.setattr(cli.period.fx, "eur_per_usd", lambda instants: {i: D("0.81") for i in instants})
    monkeypatch.setattr(cli.sys, "stdin", StringIO(json.dumps(payload)))
    args = ["--mode", "soir", "--mcp-stdin", "--output-dir", str(tmp_path)]
    assert cli.main(args, now=NOW) == 0
    paths = capsys.readouterr().out.splitlines()
    assert requests == [(END, {"NEW": "EUR"})]
    assert len(set(paths)) == 3  # Shortened Friday and final NYSE session of November.
    assert all(path.endswith("-provisoire.png") for path in paths)
    payload["trades"].pop()
    monkeypatch.setattr(cli.sys, "stdin", StringIO(json.dumps(payload)))
    assert cli.main(args, now=NOW) == 2
    assert not capsys.readouterr().out
    with pytest.raises(ValueError, match="T2"):
        cli.period.build(cli.period.midnight(END), NOW, NOW, payload)
    with pytest.raises(ValueError, match="T2"):
        cli.period.build(
            cli.period.midnight(END), datetime.fromisoformat(payload["observed_at"]), NOW, payload
        )
    with pytest.raises(ValueError, match="trésorerie"):
        cli.period.build(cli.market.close_time(START.day), cli.market.close_time(END), NOW, payload)


@pytest.mark.parametrize(
    "when,now",
    [
        ("2025-11-28T17:59:59Z", NOW - timedelta(minutes=35)),
        ("2025-11-28T19:00:01Z", NOW + timedelta(minutes=26)),
        ("2025-11-28T18:36:00Z", NOW),
        ("2025-11-28T18:19:59Z", NOW),
        ("2025-11-28T18:30:00", NOW),
        ("2025-11-28T18:30:00Z", NOW.replace(tzinfo=None)),
    ],
)
def test_reject_out_of_window_or_naive_times(payload, when, now):
    payload["observed_at"] = when
    with pytest.raises(ValueError):
        snapshot(payload, START, END, now)


@pytest.mark.parametrize(
    "section,change",
    [
        ("positions", {"market_price": 17}),
        ("positions", {"market_price": None}),
        ("positions", {"market_value": float("nan")}),
        ("positions", {"market_price": 22, "market_value": 88}),
        ("positions", {"asset_class": "OPT"}),
        ("balances", {"cash_balance": 261.22}),
        ("balances", {"exchange_rate": 0.9}),
        ("trades", {"commission": None}),
        ("trades", {"symbol": "USD"}),
        ("trades", {"trade_time": "2025-11-28T16:00:00"}),
        ("trades", {"trade_id": " "}),
        ("trades", {"side": "private"}),
    ],
)
def test_invalid_capture_never_echoes_payload(payload, section, change):
    payload[section][0].update(change)
    with pytest.raises(ValueError) as error:
        snapshot(payload, START, END, NOW)
    assert "private" not in str(error.value)


@pytest.mark.parametrize("section", ["positions", "balances", "trades"])
def test_duplicate_or_missing_records(payload, section):
    payload[section].append(payload[section][0])
    with pytest.raises(ValueError):
        snapshot(payload, START, END, NOW)
    del payload[section]
    with pytest.raises(ValueError):
        snapshot(payload, START, END, NOW)


def test_symbol_alone_cannot_disambiguate_two_contracts(payload):
    payload["positions"][0].update(position=2, market_value=42)
    payload["positions"].append(dict(payload["positions"][0], contract_id=100))
    with pytest.raises(ValueError, match="contrat unique"):
        snapshot(payload, START, END, NOW)
