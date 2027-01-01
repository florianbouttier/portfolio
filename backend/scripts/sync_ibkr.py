from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from app.core.config import settings
from app.services.ibkr_flex import (
    FlexCredentials,
    fetch_flex_statement_xml,
    persist_ibkr_sync,
)
from app.services.live_valuation import live_portfolio_value


def _load_dotenv_if_present(*, only: set[str] | None = None) -> None:
    root = Path(__file__).resolve().parents[2]
    env_path = root / ".env"
    if not env_path.exists():
        return

    for line in env_path.read_text(encoding="utf-8").splitlines():
        raw = line.strip()
        if not raw or raw.startswith("#") or "=" not in raw:
            continue
        key, value = raw.split("=", 1)
        key = key.strip()
        value = value.strip().strip("\"").strip("'")
        if key and key not in os.environ and (only is None or key in only):
            os.environ[key] = value


def _resolve_path_from_repo(file_path: str) -> Path:
    path = Path(file_path)
    if path.is_absolute():
        return path

    if path.exists():
        return path

    repo_root = Path(__file__).resolve().parents[2]
    candidate = repo_root / path
    return candidate


def _parse_account_map(raw: str | None, file_path: str | None) -> dict[str, str]:
    mapping: dict[str, str] = {}

    if file_path:
        resolved = _resolve_path_from_repo(file_path)
        payload = json.loads(resolved.read_text(encoding="utf-8"))
        if not isinstance(payload, dict):
            raise ValueError("account map file must contain a JSON object")
        mapping.update({str(k): str(v).upper() for k, v in payload.items()})

    if raw:
        for pair in raw.split(","):
            item = pair.strip()
            if not item:
                continue
            if "=" not in item:
                raise ValueError("Invalid --account-map format. Use: U12345=CTO,U67890=PEA")
            key, value = item.split("=", 1)
            mapping[key.strip()] = value.strip().upper()

    return mapping


def fetch_statement(args: argparse.Namespace) -> str:
    creds = FlexCredentials(token=args.token, query_id=args.query_id)
    if not creds.token or not creds.query_id:
        raise ValueError("--token and --query-id are required for sync modes")
    return fetch_flex_statement_xml(creds)


def read_configured_statement() -> str:
    """Fetch the configured report without running an import or writing an archive."""
    # A missing statement must never change the running report's time zone.
    _load_dotenv_if_present(only={"IBKR_FLEX_TOKEN", "IBKR_FLEX_QUERY_ID"})
    return fetch_statement(build_parser().parse_args([]))


def cmd_sync(args: argparse.Namespace) -> None:
    statement_xml = fetch_statement(args)

    account_map = _parse_account_map(args.account_map, args.account_map_file)

    raw_xml_path = Path(args.raw_xml_path) if args.raw_xml_path else None
    result = persist_ibkr_sync(
        statement_xml,
        account_map=account_map,
        default_account=args.default_account,
        raw_xml_path=raw_xml_path,
    )

    print(json.dumps(result, indent=2))
    print(f"ibkr transactions parquet: {settings.ibkr_transactions_parquet}")
    print(f"positions history parquet: {settings.positions_parquet}")
    print(f"positions current parquet: {settings.positions_current_parquet}")
    print(f"positions daily diffs parquet: {settings.positions_daily_diffs_parquet}")


def cmd_live_value(args: argparse.Namespace) -> None:
    rows, total = live_portfolio_value(base_currency=args.base_currency, account=args.account)

    if args.json:
        payload = {
            "base_currency": args.base_currency.upper(),
            "account": args.account,
            "total": total,
            "rows": [row.__dict__ for row in rows],
        }
        print(json.dumps(payload, indent=2))
        return

    print(f"Live portfolio value in {args.base_currency.upper()}: {total:,.2f}\n")
    print("account | symbol | quantity | ccy | price | fx_to_base | value_base")
    for row in rows:
        print(
            f"{row.account:7} | {row.symbol:8} | {row.quantity:8.4f} | {row.currency:3} | "
            f"{row.price:10.4f} | {row.fx_to_base:10.6f} | {row.value_base:12.2f}"
        )


def cmd_sync_live(args: argparse.Namespace) -> None:
    cmd_sync(args)
    print()
    cmd_live_value(args)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "IBKR production sync (Flex Web Service) + live valuation via yfinance. "
            "No IBKR market-data API needed for real-time pricing."
        )
    )

    parser.add_argument("--token", type=str, default=os.getenv("IBKR_FLEX_TOKEN"), help="IBKR Flex token")
    parser.add_argument("--query-id", type=str, default=os.getenv("IBKR_FLEX_QUERY_ID"), help="IBKR Flex query id")
    parser.add_argument(
        "--account-map",
        type=str,
        default=os.getenv("IBKR_ACCOUNT_MAP"),
        help="Optional mapping inline: U123456=CTO,U999999=PEA",
    )
    parser.add_argument(
        "--account-map-file",
        type=str,
        default=os.getenv("IBKR_ACCOUNT_MAP_FILE"),
        help="Optional JSON mapping file {\"U123\":\"CTO\",\"U456\":\"PEA\"}",
    )
    parser.add_argument(
        "--default-account",
        type=str,
        default=os.getenv("IBKR_DEFAULT_ACCOUNT", "CTO"),
        help="Fallback account label",
    )
    parser.add_argument("--raw-xml-path", type=str, default=None, help="Optional output path for raw Flex XML")

    parser.add_argument(
        "--mode",
        type=str,
        default="sync-live",
        choices=["sync", "live-value", "sync-live"],
        help="Operation mode",
    )
    parser.add_argument(
        "--base-currency",
        type=str,
        default=os.getenv("LIVE_BASE_CURRENCY", "EUR"),
        help="Base currency for live valuation",
    )
    parser.add_argument(
        "--account",
        type=str,
        default=os.getenv("LIVE_ACCOUNT"),
        help="Optional account filter (CTO/PEA)",
    )
    parser.add_argument("--json", action="store_true", help="JSON output for live-value mode")

    return parser


def main() -> None:
    _load_dotenv_if_present()
    parser = build_parser()
    args = parser.parse_args()

    if args.mode == "sync":
        cmd_sync(args)
        return

    if args.mode == "live-value":
        cmd_live_value(args)
        return

    cmd_sync_live(args)


if __name__ == "__main__":
    main()
