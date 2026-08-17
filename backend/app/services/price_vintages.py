from __future__ import annotations

from datetime import date, datetime, timezone
import hashlib
import json
import os
from pathlib import Path
from typing import Callable
from uuid import uuid4

import polars as pl


class FrozenPriceHistoryCache:
    """Seal the first provider response for a historical request."""

    def __init__(self, root: Path) -> None:
        self.root = root.resolve()

    def resolve(
        self,
        *,
        provider: str,
        symbols: list[str],
        start: date,
        end: date,
        fetch: Callable[[], pl.DataFrame],
    ) -> pl.DataFrame:
        request = {
            "provider": str(provider),
            "symbols": sorted({str(symbol).upper() for symbol in symbols}),
            "start": start.isoformat(),
            "end": end.isoformat(),
        }
        request_id = _json_sha256(request)
        manifest_path = self.root / f"{request_id}.json"
        if manifest_path.is_file():
            return self._load(manifest_path, expected_request=request)

        frame = fetch()
        if frame.is_empty():
            return frame
        self.root.mkdir(parents=True, exist_ok=True)
        data_path = self.root / f"{request_id}.parquet"
        if data_path.exists() or manifest_path.exists():
            return self._load(manifest_path, expected_request=request)
        temporary_data = self.root / f".{request_id}.{uuid4().hex}.parquet"
        temporary_manifest = self.root / f".{request_id}.{uuid4().hex}.json"
        try:
            frame.write_parquet(temporary_data)
            manifest = {
                "contract_version": 1,
                "request_id": request_id,
                "request": request,
                "ingested_at_utc": datetime.now(timezone.utc).isoformat(),
                "data_file": data_path.name,
                "data_sha256": _sha256(temporary_data),
                "row_count": frame.height,
            }
            temporary_manifest.write_text(
                json.dumps(manifest, indent=2, sort_keys=True) + "\n",
                encoding="utf-8",
            )
            os.replace(temporary_data, data_path)
            os.replace(temporary_manifest, manifest_path)
        finally:
            temporary_data.unlink(missing_ok=True)
            temporary_manifest.unlink(missing_ok=True)
        return frame

    def _load(self, manifest_path: Path, *, expected_request: dict[str, object]) -> pl.DataFrame:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if manifest.get("request") != expected_request:
            raise RuntimeError("Frozen price vintage request mismatch")
        data_path = manifest_path.parent / str(manifest["data_file"])
        if _sha256(data_path) != manifest.get("data_sha256"):
            raise RuntimeError("Frozen price vintage hash mismatch")
        frame = pl.read_parquet(data_path)
        if frame.height != manifest.get("row_count"):
            raise RuntimeError("Frozen price vintage row-count mismatch")
        return frame


def _json_sha256(value: object) -> str:
    payload = json.dumps(value, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()
