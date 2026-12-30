"""Generate every due private report and print only freshly written paths."""

import argparse
import json
import os
import sys
import tempfile
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from pathlib import Path
from xml.etree import ElementTree

from . import flex, market, period, schedule
from .image import render
from .performance import Report

DEFAULT_DIR = Path.home() / "Library/Application Support/AlphaRank/reports"
REPO = Path(__file__).resolve().parents[3]


LABELS = {"daily": "Jour", "weekly": "Semaine", "monthly": "Mois"}
ERRORS = (OSError, ValueError, KeyError, TypeError, ArithmeticError, AttributeError, ElementTree.ParseError)


def write_image(report: Report, directory: Path, label: str = "") -> Path:
    directory = directory.expanduser().resolve()
    if directory.is_relative_to(REPO):
        raise ValueError("Le bilan doit rester hors du dépôt.")
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    suffix = "-provisoire" if report.provisional else ""
    name = str(report.t1.date())
    closing = report.t2.time() != time.min
    if closing or report.t2.date() != report.t1.date() + period.DAY:
        name += f"_{report.t2.date()}"
    if closing:
        name = f"cloture-{name}"
    if label and label != "Jour":
        name = f"{label.lower()}-{name}"
    target = directory / f"alpharank-{name}{suffix}.png"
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
    now = now or datetime.now(UTC)
    try:
        if options.mode:
            zone = market.NEW_YORK if options.mode == "soir" else period.PARIS
            day = options.replay or now.astimezone(zone).date()
            if day > now.astimezone(zone).date():
                raise ValueError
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
            jobs = [(LABELS[w.kind], w.t1, w.t2) for w in windows]
        else:
            t1 = options.t1 or period.midnight(options.date)
            jobs = [("", t1, options.t2 or t1 + period.DAY)]
        capture = read_capture() if options.mcp_stdin else None
    except ERRORS:
        print("BILAN_INDISPONIBLE Vérifier dates et entrée IBKR.", file=sys.stderr)
        return 2

    # A missing statement at the start of the month must not hide a valid day.
    status = 0
    quotes: period.ClosingPrices = {}
    for label, t1, t2 in jobs:
        try:
            report = period.build(t1, t2, now, capture, quotes=quotes)
            print(write_image(report, options.output_dir, label))
        except flex.PendingStatement as error:
            print(f"FLEX_EN_ATTENTE {label} {error}", file=sys.stderr)
            status = status or 3
        except ERRORS:
            # Never pass through broker responses, file contents or request details.
            print(
                f"BILAN_INDISPONIBLE {label} {t1.date()} au {t2.date()} · Vérifier relevés IBKR, cours et rapprochement.",
                file=sys.stderr,
            )
            status = 2
    return status


if __name__ == "__main__":
    raise SystemExit(main())
