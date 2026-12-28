"""Install the public AlphaRank portal in the built website, without account data."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]


def verify(path: Path, digest: str) -> None:
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"Expected a regular AlphaRank file: {path.name}")
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
            raise ValueError(f"AlphaRank checksum mismatch: {path.name}")


def artifact(source: Path, entry: object, prefix: str, suffix: str) -> tuple[Path, str]:
    if not isinstance(entry, dict):
        raise TypeError(f"Missing AlphaRank {prefix} entry")
    name, digest = entry.get("file"), entry.get("sha256")
    if not isinstance(name, str) or not re.fullmatch(rf"{prefix}-[0-9a-f]{{16}}\.{suffix}", name):
        raise ValueError(f"Unexpected AlphaRank {prefix} filename")
    if not isinstance(digest, str) or not re.fullmatch("[0-9a-f]{64}", digest):
        raise ValueError(f"Missing AlphaRank {prefix} checksum")
    path = source / name
    verify(path, digest)
    return path, digest


def stage(file: tuple[Path, str], target: Path) -> None:
    path, digest = file
    if sys.platform == "darwin":
        # APFS clone to a non-existent path. A failed clone must stop publication.
        subprocess.run(["/bin/cp", "-c", str(path), str(target)], check=True)
    else:
        shutil.copyfile(path, target)
    verify(target, digest)


def missing_publication(index: Path) -> None:
    print("Warning: AlphaRank current.json is missing. No new portfolio published.", file=sys.stderr)
    if index.exists():
        return
    links = [
        ("avant_achat.html", "Simulation archivée"),
        ("backtest_performance_report.html", "Rapport archivé"),
    ]
    content = (
        '<!doctype html><html lang="fr"><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        "<title>AlphaRank</title><h1>AlphaRank</h1>"
        "<p>La publication du portefeuille est temporairement indisponible.</p>"
        + "".join(
            f'<p><a href="{name}">{label}</a></p>'
            for name, label in links if (index.parent / name).is_file()
        )
        + '<p><a target="_top" href="/#portfolio">Portfolio</a></p></html>'
    )
    with TemporaryDirectory(dir=index.parent) as tmp:
        staged = Path(tmp) / index.name
        staged.write_text(content, encoding="utf-8")
        staged.replace(index)


def sync_portal(source: Path, destination: Path) -> None:
    pointer = source / "current.json"
    index = destination / "index.html"
    if pointer.is_symlink() or destination.is_symlink() or index.is_symlink():
        raise ValueError("AlphaRank publication paths cannot be symbolic links")
    destination.mkdir(parents=True, exist_ok=True)
    if not pointer.exists():
        missing_publication(index)
        return
    manifest = json.loads(pointer.read_text(encoding="utf-8"))
    version = manifest.get("schema_version") if isinstance(manifest, dict) else None
    if type(version) is not int or version != 1:
        raise ValueError("Unsupported AlphaRank portal schema")
    cutoff = manifest.get("cutoff")
    if not isinstance(cutoff, str) or date.fromisoformat(cutoff).isoformat() != cutoff:
        raise ValueError("Invalid AlphaRank cutoff")
    landing = artifact(source, manifest.get("index"), "accueil", "html")
    report = artifact(source, manifest.get("report"), "backtest", "html")
    archive = artifact(source, manifest.get("data"), "donnees", "zip")
    # Both immutable files must be ready before switching the public entry point.
    with TemporaryDirectory(dir=destination) as tmp:
        pending = []
        for item in (report, archive):
            path, digest = item
            published = destination / path.name
            if published.exists() or published.is_symlink():
                verify(published, digest)
            else:
                staged = Path(tmp) / path.name
                stage(item, staged)
                pending.append((staged, published))
        staged_index = Path(tmp) / index.name
        stage(landing, staged_index)
        for staged, published in pending:
            staged.replace(published)
        staged_index.replace(index)
    print(f"AlphaRank portal synchronized for {cutoff} ({report[0].name}, {archive[0].name})")


if __name__ == "__main__":
    repo = Path(os.environ.get("ALPHARANK_REPO", ROOT.parent / "alpharank"))
    sync_portal(repo / "outputs/alpharank_portal", ROOT / "frontend/dist/research")
