"""One-time invitations for Voyage. Issuance and revocation are local-only."""
import argparse
import hashlib
import os
import re
import secrets
import sqlite3
import time
from contextlib import closing
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

STATE = Path.home() / "Library/Application Support/FlorianHub/Vietnam"
END = int(datetime(2027, 1, 25, tzinfo=ZoneInfo("Europe/Paris")).timestamp())
LIFETIME = 72 * 3600
COOKIE = "__Secure-voyage"
TOKEN = re.compile(r"[A-Za-z0-9_-]{43}")


def digest(value):
    return hashlib.sha256(value.encode("ascii")).digest()


class Access:
    def __init__(self, database, *, clock=time.time):
        self.clock = clock
        self.path = Path(database).with_name("devices.sqlite")
        self.path.touch(mode=0o600, exist_ok=True)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS devices (
                member TEXT PRIMARY KEY, invitation BLOB UNIQUE, invite_until INTEGER,
                session BLOB UNIQUE, session_until INTEGER)""")

    def issue(self, name):
        now = int(self.clock())
        if now >= END:
            raise ValueError("Le voyage est terminé.")
        value = secrets.token_urlsafe(32)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("""INSERT INTO devices(member, invitation, invite_until)
                VALUES(?,?,?) ON CONFLICT(member) DO UPDATE SET
                invitation=excluded.invitation, invite_until=excluded.invite_until""",
                (name, digest(value), min(now + LIFETIME, END)))
        return value

    def redeem(self, value):
        if not TOKEN.fullmatch(value):
            return None
        now = int(self.clock())
        if now >= END:
            return None
        session = secrets.token_urlsafe(32)
        with closing(sqlite3.connect(self.path)) as db, db:
            # One conditional write even for simultaneous attempts from two phones.
            result = db.execute("""UPDATE devices SET invitation=NULL, invite_until=NULL,
                session=?, session_until=? WHERE invitation=? AND invite_until>?""",
                (digest(session), END, digest(value), now))
            if result.rowcount != 1:
                return None
        return session, END - now

    def member(self, session):
        if not TOKEN.fullmatch(session):
            return None
        now = int(self.clock())
        if now >= END:
            return None
        with closing(sqlite3.connect(self.path)) as db:
            found = db.execute("SELECT member FROM devices WHERE session=? AND session_until>?",
                               (digest(session), now)).fetchone()
        return found[0] if found else None

    def revoke(self, name):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("DELETE FROM devices WHERE member=?", (name,))


def issue_file(access, name, directory):
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,48}", name):
        raise ValueError("Nom de fichier non valide.")
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    directory.chmod(0o700)
    # Never overwrite a file the owner may already have handed off.
    path = directory / (name + "-" + datetime.now().strftime("%Y%m%d-%H%M%S") + ".txt")
    with os.fdopen(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "w") as out:
        out.write("https://alpharank.net/voyage/activer#" + access.issue(name) + "\n")
    return path


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["invite", "revoke"])
    parser.add_argument("name")
    args = parser.parse_args()
    access = Access(STATE / "journal.sqlite")
    if args.action == "invite":
        print(issue_file(access, args.name, STATE / "activations"))
    else:
        access.revoke(args.name)
