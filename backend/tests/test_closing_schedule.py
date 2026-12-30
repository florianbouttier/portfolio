"""Calendar-only checks for the private report, without market or account data."""

from datetime import date, datetime

import pytest
from app.closing_report.schedule import Window, windows


def expected(kind, start, end):
    return Window(kind, datetime.fromisoformat(start), datetime.fromisoformat(end))


def test_daily_close_follows_new_york_when_paris_has_not_changed_clocks():
    assert windows("soir", date(2026, 3, 9)) == [
        expected("daily", "2026-03-06T22:00+01:00", "2026-03-09T21:00+01:00")
    ]


def test_friday_holidays_short_session_and_year_end():
    assert windows("soir", date(2026, 12, 24)) == [
        expected("daily", "2026-12-23T21:00Z", "2026-12-24T18:00Z"),
        expected("weekly", "2026-12-18T21:00Z", "2026-12-24T18:00Z"),
    ]
    assert windows("soir", date(2026, 12, 25)) == []
    assert windows("soir", date(2026, 12, 26)) == []
    assert windows("soir", date(2026, 12, 31)) == [
        expected("daily", "2026-12-30T21:00Z", "2026-12-31T21:00Z"),
        expected("weekly", "2026-12-24T18:00Z", "2026-12-31T21:00Z"),
        expected("monthly", "2026-11-30T21:00Z", "2026-12-31T21:00Z"),
    ]
    assert windows("soir", date(2027, 1, 1)) == []


def test_month_ending_on_a_weekend_uses_last_session_of_each_month():
    assert windows("soir", date(2026, 2, 27)) == [
        expected("daily", "2026-02-26T21:00Z", "2026-02-27T21:00Z"),
        expected("weekly", "2026-02-20T21:00Z", "2026-02-27T21:00Z"),
        expected("monthly", "2026-01-30T21:00Z", "2026-02-27T21:00Z"),
    ]


def test_saturday_first_day_produces_three_midnight_windows():
    assert windows("matin", date(2026, 8, 1)) == [
        expected("daily", "2026-07-31T00:00+02:00", "2026-08-01T00:00+02:00"),
        expected("weekly", "2026-07-25T00:00+02:00", "2026-08-01T00:00+02:00"),
        expected("monthly", "2026-07-01T00:00+02:00", "2026-08-01T00:00+02:00"),
    ]


def test_morning_counts_civil_days_including_us_holidays_and_paris_clock_change():
    assert windows("matin", date(2026, 4, 1)) == [
        expected("daily", "2026-03-31T00:00+02:00", "2026-04-01T00:00+02:00"),
        expected("monthly", "2026-03-01T00:00+01:00", "2026-04-01T00:00+02:00"),
    ]
    assert windows("matin", date(2026, 4, 4))[-1] == expected(
        "weekly", "2026-03-28T00:00+01:00", "2026-04-04T00:00+02:00"
    )
    assert windows("matin", date(2026, 7, 4))[0] == expected(
        "daily", "2026-07-03T00:00+02:00", "2026-07-04T00:00+02:00"
    )


@pytest.mark.parametrize("month", [3, 6])
def test_sunday_and_monday_only_run_on_first_of_month(month):
    assert [w.kind for w in windows("matin", date(2026, month, 1))] == ["monthly"]
    assert windows("matin", date(2026, month, 8)) == []


def test_unknown_mode_is_not_a_daily_report():
    with pytest.raises(ValueError):
        windows("daily", date(2026, 12, 30))
