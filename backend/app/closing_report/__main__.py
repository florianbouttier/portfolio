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

from . import flex, market, period
from .image import render
from .performance import Report

DEFAULT_DIR = Path.home() / "Library/Application Support/AlphaRank/reports"
REPO = Path(__file__).resolve().parents[3]


def write_image(report: Report, directory: Path) -> Path:
    directory = directory.expanduser().resolve()
    if directory.is_relative_to(REPO):
        raise ValueError("Le bilan doit rester hors du dépôt.")
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    suffix = "-provisoire" if report.provisional else ""
    name = str(report.t1.date())
    if not report.provisional and report.t2.date() != report.t1.date() + period.DAY:
        name += f"_{report.t2.date()}"
    target = directory / f"alpharank-{name}{suffix}.png"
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
    parser = argparse.ArgumentParser(description="Bilan privé du CTO entre deux minuits à Paris.")
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--date", type=date.fromisoformat, help="Journée au format AAAA-MM-JJ")
    target.add_argument("--t1", type=period.boundary, help="Début inclus, date ou minuit ISO")
    parser.add_argument("--t2", type=period.boundary, help="Fin exclue, date ou minuit ISO")
    target.add_argument("--mode", choices=["soir", "matin"])
    parser.add_argument(
        "--mcp-stdin", action="store_true", help="Lecture provisoire du soir sur entrée standard"
    )
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_DIR)
    options = parser.parse_args(args)
    if (options.t1 is None) != (options.t2 is None):
        parser.error("Indiquer --t1 et --t2 ensemble.")
    if options.mcp_stdin and options.mode != "soir":
        parser.error("Le relevé provisoire est réservé au mode soir.")
    now = now or datetime.now(UTC)
    try:
        if options.mode:
            day = (
                now.astimezone(market.NEW_YORK).date()
                if options.mode == "soir"
                else now.astimezone(period.PARIS).date() - timedelta(days=1)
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
        t1 = options.t1 or period.midnight(day)
        capture = json.load(sys.stdin, parse_float=Decimal) if options.mcp_stdin else None
        if options.mode == "soir":
            t2 = datetime.fromisoformat(capture["observed_at"]) if capture is not None else now
        else:
            t2 = options.t2 or period.midnight(day + period.DAY)
        report = period.build(t1, t2, now, capture)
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
