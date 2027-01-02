"""Installer utilisateur et origine loopback du carnet personnel."""
import argparse
import os
import plistlib
import re
import shutil
import subprocess
import sys
from pathlib import Path

import uvicorn

from server import PUBLIC_ASSETS, create_app

LABEL = "io.florianbouttier.vietnam"
STATE = Path.home() / "Library/Application Support/FlorianHub/Vietnam"
PLIST = Path.home() / "Library/LaunchAgents" / (LABEL + ".plist")
DOMAIN = f"gui/{os.getuid()}"
TARGET = DOMAIN + "/" + LABEL
PORT = 17645


def install(host):
    if not re.fullmatch(r"(?:[a-z0-9-]+\.)+[a-z]{2,}", host):
        raise ValueError("Nom d’hôte invalide")
    STATE.mkdir(mode=0o700, parents=True, exist_ok=True)
    folder = STATE / "app"
    folder.mkdir(exist_ok=True)
    for name in ("server.py", "access.py", "activation.html", "activation.js", "mac_service.py", "index.html", "programme.html", *PUBLIC_ASSETS, "journal.css", "journal.js"):
        source = Path(__file__).resolve().parent / name
        staged = folder / (name + ".new")
        shutil.copyfile(source, staged)
        staged.replace(folder / name)
    spec = dict(Label=LABEL, RunAtLoad=True, KeepAlive=True, ThrottleInterval=10,
                ProgramArguments=[sys.executable, str(folder / "mac_service.py"), "serve", host])
    PLIST.parent.mkdir(exist_ok=True)
    # Same executable and arguments: restart this service without unloading its job.
    if PLIST.exists() and plistlib.loads(PLIST.read_bytes()) == spec:
        if subprocess.run(["launchctl", "print", TARGET], stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL).returncode == 0:
            subprocess.run(["launchctl", "kickstart", "-k", TARGET], check=True)
            return
    tmp = PLIST.with_suffix(".new")
    tmp.write_bytes(plistlib.dumps(spec))
    tmp.replace(PLIST)
    active = subprocess.run(["launchctl","print",TARGET],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    if active.returncode == 0:
        subprocess.run(["launchctl","bootout",TARGET],check=True)
    subprocess.run(["launchctl","bootstrap",DOMAIN,str(PLIST)],check=True)


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument("action",choices=["install","serve"])
    parser.add_argument("host")
    args = parser.parse_args()
    if args.action == "install":
        install(args.host)
    else:
        app = create_app(STATE / "journal.sqlite", origin="https://" + args.host)
        uvicorn.run(app,host="127.0.0.1",port=PORT,access_log=False)
