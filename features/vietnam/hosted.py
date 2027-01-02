"""Render entry point. Refuse startup without the disk or platform hostname."""
import os
import re
from pathlib import Path

from server import create_app


def hosted():
    os.umask(0o077)
    host = os.environ["RENDER_EXTERNAL_HOSTNAME"]
    if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*\.onrender\.com", host):
        raise RuntimeError("Nom de service Render invalide")
    disk = Path("/var/data")
    if not disk.is_mount():
        raise RuntimeError("Volume persistant /var/data manquant")
    return create_app(disk / "journal.sqlite", origin="https://" + host)
