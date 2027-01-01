"""Offline recovery of missed closes, independent of the current civil report."""

from datetime import date, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest
from app.closing_report import __main__ as cli
from app.closing_report import flex, market, period, recovery
from PIL import Image

EVENING = datetime.fromisoformat("2026-12-31T22:37:00+01:00")
FRIDAY = datetime.fromisoformat("2027-01-01T07:15:00+01:00")
MORNING = ["--mode", "matin"]
RETRY = ["--mode", "soir", "--replay", "2026-12-31", "--missing-only"]
CLOSES = [
    "alpharank-cloture-2026-12-30_2026-12-31.png",
    "alpharank-semaine-cloture-2026-12-24_2026-12-31.png",
    "alpharank-mois-cloture-2026-11-30_2026-12-31.png",
]
CIVIL = ["alpharank-2026-12-31.png", "alpharank-mois-2026-12-01_2027-01-01.png"]


@pytest.fixture
def run(tmp_path, monkeypatch, capsys):
    def invoke(when, args=MORNING, *, missing=(), invalid=(), status=0):
        calls = []

        def build(t1, t2, now, capture, *, quotes, supplement):
            assert now == when and t2 <= now and capture is None
            calls.append((t1, t2))
            if t1.date() in missing:
                raise flex.PendingStatement("Relevé de test absent.")
            if t1.date() in invalid:
                raise ValueError("private response")
            return SimpleNamespace(t1=t1, t2=t2, provisional=False)

        monkeypatch.setattr(period, "build", build)
        monkeypatch.setattr(cli, "render", lambda *_: Image.new("RGB", (4, 4)))
        monkeypatch.setattr(cli, "read_capture", lambda: pytest.fail("No MCP replay"))
        code = cli.main([*args, "--output-dir", str(tmp_path)], now=when)
        logs = capsys.readouterr()
        assert code == status, logs.err
        assert "private" not in logs.err
        paths = [Path(p) for p in logs.out.splitlines() if p != "PAS_DE_SEANCE"]
        assert all(p.parent == tmp_path and recovery.produced(p) for p in paths)
        return [p.name for p in paths], calls

    return invoke


def test_first_morning_recovers_year_end_and_keeps_civil_windows(run):
    paths, calls = run(FRIDAY)
    assert paths == CLOSES + CIVIL
    assert calls[:3] == [
        (market.close_time(start), market.close_time(EVENING.date()))
        for start in [date(2026, 12, 30), date(2026, 12, 24), date(2026, 11, 30)]
    ]
    assert all(t2 == period.midnight(FRIDAY.date()) for _, t2 in calls[3:])
    assert run(FRIDAY)[0] == []
    assert run(FRIDAY, RETRY) == ([], [])


def test_partial_results_survive_delayed_flex_errors_and_weekend(run, tmp_path):
    week, month = date(2026, 12, 24), date(2026, 11, 30)
    assert run(EVENING, ["--mode", "soir"], missing=[week, month], status=3)[0] == CLOSES[:1]
    assert run(FRIDAY, missing=[month], invalid=[week], status=2)[0] == CIVIL
    assert run(FRIDAY, missing=[month], status=3)[0] == CLOSES[1:2]
    # The Saturday run was missed and the Sunday has no scheduled report of its own.
    paths, calls = run(FRIDAY + 2 * period.DAY)
    assert paths == [CLOSES[2], "alpharank-2027-01-01.png", "alpharank-semaine-2026-12-26_2027-01-02.png"]
    assert calls[0] == (market.close_time(month), market.close_time(EVENING.date()))
    assert run(FRIDAY + 2 * period.DAY) == ([], [])
    assert (tmp_path / ".next-morning").stat().st_mode & 0o077 == 0


def test_provisional_is_not_resent_and_corrupt_file_is_rebuilt(run, tmp_path):
    Image.new("RGB", (4, 4)).save(tmp_path / CLOSES[0].replace(".png", "-provisoire.png"))
    (tmp_path / CLOSES[1]).write_bytes(b"truncated")
    paths, calls = run(FRIDAY, RETRY)
    assert paths == CLOSES[1:]
    assert len(calls) == 2
    assert run(FRIDAY)[0] == CIVIL
    # Owner-requested full replay remains possible, without replaying the morning.
    assert run(FRIDAY, RETRY[:-1])[0] == CLOSES


def test_retry_of_missing_year_end_never_retimes_to_next_trading_day(run):
    missing = [date(2026, 12, 30), date(2026, 12, 24), date(2026, 11, 30)]
    assert run(FRIDAY, RETRY, missing=missing, status=3)[0] == []
    paths, calls = run(FRIDAY + period.DAY)
    assert paths[:5] == CLOSES + CIVIL
    assert all(t2 == market.close_time(EVENING.date()) for _, t2 in calls[:3])


def test_recovery_does_not_write_to_repository(tmp_path, monkeypatch):
    monkeypatch.setattr(cli, "REPO", tmp_path)
    assert cli.main([*MORNING, "--output-dir", str(tmp_path)], now=FRIDAY) == 2
    assert not list(tmp_path.iterdir())


def test_read_only_request_does_not_import_or_change_the_time_zone(monkeypatch, tmp_path):
    from scripts import sync_ibkr

    # Synthetic configuration in an isolated tree, never the owner's settings.
    monkeypatch.setattr(sync_ibkr, "__file__", str(tmp_path / "backend/scripts/sync_ibkr.py"))
    env = {}
    monkeypatch.setattr(sync_ibkr, "os", SimpleNamespace(environ=env, getenv=env.get))
    (tmp_path / ".env").write_text(
        "IBKR_FLEX_TOKEN=fixture\nIBKR_FLEX_QUERY_ID=fixture\nIBKR_FLEX_TIMEZONE=UTC\n"
    )
    monkeypatch.setattr(sync_ibkr, "fetch_flex_statement_xml", lambda _: "<FlexStatements/>")
    monkeypatch.setattr(sync_ibkr, "persist_ibkr_sync", lambda *a, **k: pytest.fail("No import"))
    assert sync_ibkr.read_configured_statement() == "<FlexStatements/>"
    assert "IBKR_FLEX_TIMEZONE" not in env
