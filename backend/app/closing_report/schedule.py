"""Report windows for a given run date, independent of the invocation time."""

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Literal

from . import market
from .period import DAY, midnight


@dataclass(frozen=True)
class Window:
    kind: Literal["daily", "weekly", "monthly", "custom"]
    t1: datetime
    t2: datetime


def _previous_close(day: date) -> datetime:
    """Last US close strictly before a calendar date."""
    day -= DAY
    while not market.is_session(day):
        day -= DAY
    return market.close_time(day)


def _evening(day: date) -> list[Window]:
    if not market.is_session(day):
        return []
    end = market.close_time(day)
    result = [Window("daily", _previous_close(day), end)]
    following = day + DAY
    while not market.is_session(following):
        following += DAY
    # A holiday can move the week's final session to Thursday.
    monday = day - timedelta(days=day.weekday())
    if following >= monday + timedelta(weeks=1):
        result.append(Window("weekly", _previous_close(monday), end))
    if following.month != day.month:
        result.append(Window("monthly", _previous_close(day.replace(day=1)), end))
    return result


def _morning(day: date) -> list[Window]:
    end = midnight(day)
    result = []
    if 1 <= day.weekday() <= 5:
        result.append(Window("daily", midnight(day - DAY), end))
    if day.weekday() == 5:
        result.append(Window("weekly", midnight(day - timedelta(weeks=1)), end))
    if day.day == 1:
        result.append(Window("monthly", midnight((day - DAY).replace(day=1)), end))
    return result


def windows(mode: str, day: date) -> list[Window]:
    """Use the New York run date for 'soir' and the Paris run date for 'matin'."""
    if mode == "soir":
        return _evening(day)
    if mode == "matin":
        return _morning(day)
    raise ValueError("Mode de bilan inconnu.")
