from __future__ import annotations

import hashlib
import importlib.util
import json
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "sync_alpharank_portal.py"
SPEC = importlib.util.spec_from_file_location("sync_alpharank_portal", SCRIPT)
assert SPEC is not None and SPEC.loader is not None
portal = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(portal)

REPORT = "backtest-0123456789abcdef.html"
INDEX = "accueil-fedcba9876543210.html"
DATA = "donnees-0011223344556677.zip"


def publication(source: Path) -> dict:
    source.mkdir()
    manifest = {"schema_version": 1, "cutoff": "2026-12-24"}
    for key, name, data in (
        ("index", INDEX, f'<a href="{REPORT}">Rapport</a>'.encode()),
        ("report", REPORT, b"public report"),
        ("data", DATA, b"public archive"),
    ):
        (source / name).write_bytes(data)
        manifest[key] = {"file": name, "sha256": hashlib.sha256(data).hexdigest()}
    (source / "private.html").write_bytes(b"private")
    manifest["other"] = {"file": "private.html"}
    (source / "current.json").write_text(json.dumps(manifest))
    return manifest


def test_sync_publishes_only_public_files_and_reuses_version(tmp_path: Path) -> None:
    source, dest = tmp_path / "source", tmp_path / "site"
    publication(source)
    dest.mkdir()
    old = dest / "backtest_performance_report.html"
    old.write_bytes(b"old")
    portal.sync_portal(source, dest)
    inodes = [(dest / name).stat().st_ino for name in (REPORT, DATA)]
    portal.sync_portal(source, dest)
    assert [(dest / name).stat().st_ino for name in (REPORT, DATA)] == inodes
    assert {p.name for p in dest.iterdir()} == {"index.html", REPORT, DATA, old.name}
    assert (dest / DATA).read_bytes() == (source / DATA).read_bytes()
    assert (dest / REPORT).read_bytes() == (source / REPORT).read_bytes()
    assert (dest / "index.html").read_bytes() == (source / INDEX).read_bytes()
    assert old.read_bytes() == b"old"


@pytest.mark.parametrize("issue", ["schema", "date", "private", "traversal", "symlink", "sha256"])
def test_failed_validation_preserves_existing_index(tmp_path: Path, issue: str) -> None:
    source, dest = tmp_path / "source", tmp_path / "site"
    manifest = publication(source)
    dest.mkdir()
    (dest / "index.html").write_bytes(b"previous")
    if issue == "schema":
        manifest["schema_version"] = 2
    elif issue == "date":
        manifest["cutoff"] = "2026-02-31"
    elif issue == "sha256":
        (source / REPORT).write_bytes(b"changed")
    else:
        if issue == "symlink":
            target = source / "accueil-0123456789abcdef.html"
            target.symlink_to(source / "private.html")
            name = target.name
        else:
            name = "private.html" if issue == "private" else "../source/private.html"
        manifest["index"] = {"file": name, "sha256": hashlib.sha256(b"private").hexdigest()}
    (source / "current.json").write_text(json.dumps(manifest))
    with pytest.raises(ValueError):
        portal.sync_portal(source, dest)
    assert list(dest.iterdir()) == [dest / "index.html"]
    assert (dest / "index.html").read_bytes() == b"previous"


@pytest.mark.parametrize("issue", ["missing", "name", "digest", "existing"])
def test_archive_must_be_verified_before_switch(tmp_path: Path, issue: str) -> None:
    source, dest = tmp_path / "source", tmp_path / "site"
    manifest = publication(source)
    dest.mkdir()
    (dest / "index.html").write_bytes(b"previous")
    if issue == "missing":
        del manifest["data"]
    elif issue == "name":
        manifest["data"] = manifest["report"]
    elif issue == "digest":
        (source / DATA).write_bytes(b"corrupt")
    else:
        (dest / DATA).write_bytes(b"conflict")
    (source / "current.json").write_text(json.dumps(manifest))
    with pytest.raises((TypeError, ValueError)):
        portal.sync_portal(source, dest)
    assert (dest / "index.html").read_bytes() == b"previous"
    assert not (dest / REPORT).exists()


def test_missing_publication_never_renames_historical_report(tmp_path: Path, capsys) -> None:
    source, dest = tmp_path / "source", tmp_path / "site"
    dest.mkdir()
    (dest / "backtest_performance_report.html").write_bytes(b"older report")
    portal.sync_portal(source, dest)
    assert "current.json" in capsys.readouterr().err
    assert "indisponible" in (dest / "index.html").read_text()
    assert not list(dest.glob("backtest-*.html"))
    (dest / "index.html").write_bytes(b"previous")
    portal.sync_portal(source, dest)
    assert (dest / "index.html").read_bytes() == b"previous"


def test_darwin_does_not_fall_back_to_copy(tmp_path: Path, monkeypatch) -> None:
    source, dest = tmp_path / "source", tmp_path / "site"
    publication(source)

    def fail_clone(command, *, check):
        assert command[:2] == ["/bin/cp", "-c"]
        assert check is True
        raise subprocess.CalledProcessError(1, command)

    monkeypatch.setattr(portal.sys, "platform", "darwin")
    monkeypatch.setattr(portal.subprocess, "run", fail_clone)
    with pytest.raises(subprocess.CalledProcessError):
        portal.sync_portal(source, dest)
    assert not list(dest.iterdir())
