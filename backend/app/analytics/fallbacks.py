"""Typed, API-visible lineage for degraded analytics providers."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone


class AnalyticsFallbackError(RuntimeError):
    """Base class for a provider failure that activates a documented fallback."""

    def __init__(self, source: str, cause: BaseException) -> None:
        super().__init__(f"{source}: {type(cause).__name__}: {cause}")
        self.source = source
        self.cause = cause


class PriceProviderUnavailableError(AnalyticsFallbackError):
    """A historical price provider failed or returned an unusable payload."""


@dataclass(frozen=True)
class FallbackEvent:
    source: str
    error_type: str
    cause_type: str
    cause: str
    fallback: str
    degraded: bool
    observed_at: str


class FallbackLineage:
    """Bounded in-memory lineage for the current analytics runtime."""

    def __init__(self, max_events: int = 200) -> None:
        self.max_events = max_events
        self._events: list[FallbackEvent] = []

    def record(self, error: AnalyticsFallbackError, *, fallback: str) -> FallbackEvent:
        event = FallbackEvent(
            source=error.source,
            error_type=type(error).__name__,
            cause_type=type(error.cause).__name__,
            cause=str(error.cause),
            fallback=fallback,
            degraded=True,
            observed_at=datetime.now(timezone.utc).isoformat(),
        )
        self._events.append(event)
        self._events = self._events[-self.max_events :]
        return event

    def clear(self) -> None:
        self._events.clear()

    def contract(self) -> dict[str, object]:
        events = [asdict(event) for event in self._events]
        return {
            "status": "degraded" if events else "nominal",
            "fallback_count": len(events),
            "events": events,
        }


runtime_fallback_lineage = FallbackLineage()
