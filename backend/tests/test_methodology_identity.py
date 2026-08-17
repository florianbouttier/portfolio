from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.services.methodology_identity import MethodologyIdentityError, load_methodology_identity


def test_report_exposes_methodology_identity(tmp_path: Path) -> None:
    manifest = tmp_path / "methodology_identity.json"
    identity = {
        "methodology_version": "v2-causal",
        "data_vintage": "snapshot-20260818",
        "commit": "a" * 40,
        "status": "provisional",
        "warnings": ["promotion pending"],
    }
    manifest.write_text(json.dumps(identity), encoding="utf-8")

    assert load_methodology_identity(manifest) == identity

    incomplete = dict(identity)
    incomplete.pop("data_vintage")
    manifest.write_text(json.dumps(incomplete), encoding="utf-8")
    with pytest.raises(MethodologyIdentityError, match="data_vintage"):
        load_methodology_identity(manifest)

    manifest.unlink()
    with pytest.raises(MethodologyIdentityError, match="missing"):
        load_methodology_identity(manifest)

    repository_root = Path(__file__).resolve().parents[2]
    published = load_methodology_identity(repository_root / "methodology_identity.json")
    app_source = (repository_root / "frontend/src/App.tsx").read_text(encoding="utf-8")
    for field in ("methodology_version", "data_vintage", "commit", "status", "warnings"):
        assert field in published
        assert f"methodologyIdentity.{field}" in app_source
