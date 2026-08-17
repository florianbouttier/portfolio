"""Input-window primitives shared by the analytics facade."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True)
class QueryWindow:
    """Inclusive analytics query bounds."""

    start: date
    end: date
