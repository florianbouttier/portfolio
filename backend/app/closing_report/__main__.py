"""Generate every due private report and print only freshly written paths."""

import argparse
import json
import os
import sys
import tempfile
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from http.client import HTTPException
from pathlib import Path
from typing import Literal
from xml.etree import ElementTree

from . import flex, market, period, recovery, schedule
from .image import render
from .performance import Report

DEFAULT_DIR = Path.home() / "Library/Application Support/AlphaRank/reports"
REPO = Path(__file__).resolve().parents[3]


LABELS = {"daily": "Jour", "weekly": "Semaine", "monthly": "Mois"}
ERRORS = (
    OSError,
    HTTPException,
    ValueError,
    KeyError,
    TypeError,
    ArithmeticError,
    AttributeError,
    ElementTree.ParseError,
)


def _directory(directory: Path) -> Path:
    directory = directory.expanduser().resolve()
    if directory.is_relative_to(REPO):
        raise ValueError("Le bilan doit rester hors du dépôt.")
    return directory


def _filename(t1: datetime, t2: datetime, label: str, provisional: bool) -> str:
    suffix = "-provisoire" if provisional else ""
    name = str(t1.date())
    closing = t2.time() != time.min
    if closing or t2.date() != t1.date() + period.DAY:
        name += f"_{t2.date()}"
    if closing:
        name = f"cloture-{name}"
    if label and label != "Jour":
        name = f"{label.lower()}-{name}"
    return f"alpharank-{name}{suffix}.png"


def write_image(report: Report, directory: Path, label: str = "") -> Path:
    directory = _directory(directory)
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    target = directory / _filename(report.t1, report.t2, label, report.provisional)
    image = render(report, label)
    with tempfile.NamedTemporaryFile(dir=directory, delete=False) as out:
        tmp = Path(out.name)
        try:
            image.save(out, format="PNG", optimize=True)
            out.close()
            os.replace(tmp, target)
        finally:
            tmp.unlink(missing_ok=True)
    return target


def read_capture() -> dict:
    """Accept private piped JSON, or one line without echo on a Mac terminal."""
    if sys.stdin.isatty():
        import termios
        import tty

        fd = sys.stdin.fileno()
        previous = termios.tcgetattr(fd)
        try:
            tty.setcbreak(fd)
            print("MCP_PRET", file=sys.stderr, flush=True)
            data = json.loads(sys.stdin.readline(), parse_float=Decimal)
        finally:
            termios.tcsetattr(fd, termios.TCSADRAIN, previous)
    else:
        data = json.load(sys.stdin, parse_float=Decimal)
    if not isinstance(data, dict):
        raise TypeError
    return data


def _run(
    windows: list[schedule.Window],
    now: datetime,
    directory: Path,
    capture: dict | None = None,
    *,
    on_existing: Literal["rebuild", "validate", "skip"] = "rebuild",
    supplement: flex.Supplement | None = None,
) -> int:
    # A missing statement at the start of the month must not hide a valid day.
    status = 0
    quotes: period.ClosingPrices = {}
    for window in windows:
        label = LABELS.get(window.kind, "")
        t1, t2 = window.t1, window.t2
        basis = "minuit" if t2.time() == time.min else "clôture"
        description = f"{label} {basis} du {t1.date()} au {t2.date()}"
        try:
            exists = on_existing != "rebuild" and any(
                recovery.produced(directory / _filename(t1, t2, label, provisional))
                for provisional in (False, True)
            )
            if on_existing == "skip" and exists:
                continue
            # Validate explicit inputs (including a new MCP capture) even on a repeat.
            report = period.build(t1, t2, now, capture, quotes=quotes, supplement=supplement)
            if not exists:
                print(write_image(report, directory, label), flush=True)
        except flex.PendingStatement as error:
            print(f"FLEX_EN_ATTENTE {description} · {error}", file=sys.stderr)
            status = status or 3
        except ERRORS:
            print(
                f"BILAN_INDISPONIBLE {description} · Vérifier relevés IBKR, cours et rapprochement.",
                file=sys.stderr,
            )
            status = 2
    return status


def _morning(day: date, now: datetime, directory: Path, supplement: flex.Supplement | None) -> int:
    first = recovery.first_due(directory, day)
    if first > day:
        # A repeat of the current civil report still validates its sources.
        current = schedule.windows("matin", day)
        if not current:
            print("PAS_DE_SEANCE")
        return _run(
            current, now, directory, on_existing="skip" if supplement else "validate", supplement=supplement
        )
    pending = None
    status = 0
    scheduled = False
    for due, windows in recovery.mornings(first, day):
        if not windows:
            continue
        scheduled = True
        result = _run(windows, now, directory, on_existing="skip", supplement=supplement)
        if result:
            pending = pending or due
            status = 2 if 2 in (status, result) else 3
    recovery.remember(directory, pending or day + period.DAY)
    if not scheduled:
        print("PAS_DE_SEANCE")
    return status


def main(args: list[str] | None = None, *, now: datetime | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Bilans privés du CTO entre deux clôtures US ou deux minuits à Paris."
    )
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--date", type=date.fromisoformat, help="Journée au format AAAA-MM-JJ")
    target.add_argument("--t1", type=period.boundary, help="Début, date ou instant ISO avec fuseau")
    parser.add_argument("--t2", type=period.boundary, help="Fin, date ou instant ISO avec fuseau")
    target.add_argument("--mode", choices=["soir", "matin"])
    parser.add_argument(
        "--replay", type=date.fromisoformat, help="Rejouer les échéances d’une date avec Flex"
    )
    parser.add_argument(
        "--missing-only", action="store_true", help="Rejouer uniquement les images manquantes"
    )
    parser.add_argument("--read-flex", action="store_true", help="Compléter les relevés manquants en mémoire")
    parser.add_argument(
        "--mcp-stdin", action="store_true", help="Lecture provisoire du soir sur entrée standard"
    )
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_DIR)
    options = parser.parse_args(args)
    if (options.t1 is None) != (options.t2 is None):
        parser.error("Indiquer --t1 et --t2 ensemble.")
    if options.mcp_stdin and options.mode != "soir":
        parser.error("Le relevé provisoire est réservé au mode soir.")
    if options.replay and (not options.mode or options.mcp_stdin):
        parser.error("--replay est réservé à un mode avec relevés Flex.")
    if options.missing_only and not options.replay:
        parser.error("--missing-only nécessite --replay.")
    if options.read_flex and not (options.replay or options.mode == "matin"):
        parser.error("--read-flex est réservé au matin ou à un rejeu avec Flex.")
    now = now or datetime.now(UTC)
    try:
        directory = _directory(options.output_dir)
        if options.mode:
            zone = market.NEW_YORK if options.mode == "soir" else period.PARIS
            day = options.replay or now.astimezone(zone).date()
            if day > now.astimezone(zone).date():
                raise ValueError
            supplement = None
            if options.read_flex:
                from scripts.sync_ibkr import read_configured_statement

                supplement = flex.Supplement(read_configured_statement)
            if options.mode == "matin" and not options.replay:
                with recovery.locked(directory):
                    return _morning(day, now, directory, supplement)
            windows = schedule.windows(options.mode, day)
            if not windows:
                print("PAS_DE_SEANCE")
                return 0
            if (
                options.mode == "soir"
                and not options.replay
                and not timedelta(0) <= now - windows[0].t2 < timedelta(hours=1)
            ):
                print("HORS_CRENEAU")
                return 0
            capture = read_capture() if options.mcp_stdin else None
            on_existing = "rebuild" if options.replay else "validate"
            if options.missing_only:
                on_existing = "skip"
            with recovery.locked(directory):
                if options.mode == "soir" and (
                    not options.replay
                    or (options.missing_only and day + period.DAY == now.astimezone(period.PARIS).date())
                ):
                    recovery.first_due(directory, day + period.DAY)
                return _run(
                    windows,
                    now,
                    directory,
                    capture,
                    on_existing=on_existing,
                    supplement=supplement,
                )
        t1 = options.t1 or period.midnight(options.date)
        return _run([schedule.Window("custom", t1, options.t2 or t1 + period.DAY)], now, directory)
    except ERRORS:
        print("BILAN_INDISPONIBLE Vérifier dates et entrée IBKR.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
