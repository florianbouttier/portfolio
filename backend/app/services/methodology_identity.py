"""Fail-closed methodology identity contract for reports and dashboards."""

from __future__ import annotations

import json
from pathlib import Path
import re


ALLOWED_STATUSES = {"provisional", "final", "superseded"}
COMMIT_PATTERN = re.compile(r"^[0-9a-f]{40}$")


class MethodologyIdentityError(RuntimeError):
    """Raised when a publishable view lacks a complete methodology identity."""


def load_methodology_identity(path: Path) -> dict[str, object]:
    if not path.is_file():
        raise MethodologyIdentityError(f"Methodology identity manifest is missing: {path}")
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise MethodologyIdentityError(f"Methodology identity manifest is invalid: {exc}") from exc

    required = ("methodology_version", "data_vintage", "commit", "status", "warnings")
    missing = [field for field in required if field not in payload]
    if missing:
        raise MethodologyIdentityError("Methodology identity fields are missing: " + ", ".join(missing))
    for field in ("methodology_version", "data_vintage"):
        if not isinstance(payload[field], str) or not payload[field].strip():
            raise MethodologyIdentityError(f"Methodology identity {field} must be non-empty.")
    if not isinstance(payload["commit"], str) or not COMMIT_PATTERN.fullmatch(payload["commit"]):
        raise MethodologyIdentityError("Methodology identity commit must be a full Git SHA-1.")
    if payload["status"] not in ALLOWED_STATUSES:
        raise MethodologyIdentityError("Methodology identity status is unsupported.")
    if not isinstance(payload["warnings"], list) or any(
        not isinstance(warning, str) or not warning.strip() for warning in payload["warnings"]
    ):
        raise MethodologyIdentityError("Methodology identity warnings must be a list of non-empty strings.")
    return {field: payload[field] for field in required}
