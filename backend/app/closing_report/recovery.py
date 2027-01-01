"""Private, restartable catch-up of scheduled reports. No account data in state."""

import fcntl
import os
import tempfile
from contextlib import contextmanager
from datetime import date
from pathlib import Path

from PIL import Image

from . import schedule
from .period import DAY


@contextmanager
def locked(directory: Path):
    """Serialize retries and the normal run, including the final PNG rename."""
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd = os.open(directory / ".reports.lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


def produced(path: Path) -> bool:
    """Check only the exact expected output. Never return an old PNG for delivery."""
    if path.is_symlink() or not path.is_file():
        return False
    try:
        with Image.open(path, formats=["PNG"]) as image:
            image.verify()
        return True
    except (OSError, ValueError, SyntaxError):
        return False


def first_due(directory: Path, default: date) -> date:
    path = directory / ".next-morning"
    if not path.exists():
        remember(directory, default)
        return default
    return date.fromisoformat(path.read_text(encoding="ascii").strip())


def remember(directory: Path, day: date) -> None:
    """Only advance past days whose windows all succeeded or already existed."""
    with tempfile.NamedTemporaryFile(mode="w", dir=directory, delete=False) as out:
        tmp = Path(out.name)
        try:
            out.write(day.isoformat() + "\n")
            out.close()
            os.replace(tmp, directory / ".next-morning")
        finally:
            tmp.unlink(missing_ok=True)


def mornings(first: date, today: date):
    """Each service day covers yesterday's NYSE close and today's Paris midnight."""
    day = first
    while day <= today:
        yield day, schedule.windows("soir", day - DAY) + schedule.windows("matin", day)
        day += DAY
