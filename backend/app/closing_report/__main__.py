"""Private, read-only report. Only a successful invocation prints an image path."""

import argparse
import json
import os
import sys
import tempfile
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from xml.etree import ElementTree
from zoneinfo import ZoneInfo

from . import flex, market
from .image import render
from .performance import Report, calculate

DEFAULT_DIR = Path.home() / "Library/Application Support/AlphaRank/reports"
REPO = Path(__file__).resolve().parents[3]


def build(start: date, end: date, now: datetime, use_mcp: bool) -> Report:
    days = flex.statements(start, end)
    opening = flex.book(start, days[start])
    provisional = end not in days
    if not provisional:
        closing = flex.book(end, days[end])
        flows = flex.movements(days, start)
    elif use_mcp:
        from .broker import snapshot

        payload = json.load(sys.stdin, parse_float=Decimal)
        closing, flows = snapshot(payload, opening, end, now)
    else:
        raise flex.PendingStatement(f"Relevé de clôture du {end} absent.")
    return calculate(opening, closing, flows, market.sp500_closes(start, end), provisional=provisional)


def write_image(report: Report, directory: Path) -> Path:
    directory = directory.expanduser().resolve()
    if directory.is_relative_to(REPO):
        raise ValueError("Le bilan doit rester hors du dépôt.")
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    suffix = "-provisoire" if report.provisional else ""
    target = directory / f"alpharank-{report.end}{suffix}.png"
    image = render(report)
    with tempfile.NamedTemporaryFile(dir=directory, delete=False) as out:
        tmp = Path(out.name)
        try:
            image.save(out, format="PNG", optimize=True)
            out.close()
            os.replace(tmp, target)
        finally:
            tmp.unlink(missing_ok=True)
    return target


def main(args: list[str] | None = None, *, now: datetime | None = None) -> int:
    parser = argparse.ArgumentParser(description="Bilan privé du CTO, de clôture à clôture.")
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--date", type=date.fromisoformat, help="Séance précise au format AAAA-MM-JJ")
    target.add_argument("--mode", choices=["soir", "matin"])
    parser.add_argument(
        "--mcp-stdin", action="store_true", help="Lecture provisoire du soir sur entrée standard"
    )
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_DIR)
    options = parser.parse_args(args)
    if options.mcp_stdin and options.mode != "soir":
        parser.error("Le relevé provisoire est réservé au mode soir.")
    now = now or datetime.now(UTC)
    try:
        if options.mode:
            day = (
                now.astimezone(market.NEW_YORK).date()
                if options.mode == "soir"
                else now.astimezone(ZoneInfo("Europe/Paris")).date() - timedelta(days=1)
            )
            if not market.is_session(day):
                print("PAS_DE_SEANCE")
                return 0
            if options.mode == "soir" and not timedelta(0) <= now - market.close_time(day) <= timedelta(
                hours=1
            ):
                print("HORS_CRENEAU")
                return 0
        else:
            day = options.date
        start, end = market.sessions(day, now)
        report = build(start, end, now, options.mcp_stdin)
        print(write_image(report, options.output_dir))
        return 0
    except flex.PendingStatement as error:
        print(f"FLEX_EN_ATTENTE {error}", file=sys.stderr)
        return 3
    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
        ArithmeticError,
        AttributeError,
        ElementTree.ParseError,
    ):
        # Never pass through broker responses, file contents or request details.
        print("BILAN_INDISPONIBLE Vérifier séance, relevés IBKR, cours et rapprochement.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
