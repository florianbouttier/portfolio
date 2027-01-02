"""Isolated loopback preview. The Finance API is never mounted here."""
import base64
import hashlib
import html
import json
import os
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

import uvicorn
from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field, TypeAdapter, ValidationError

from access import COOKIE, Access

HERE = Path(__file__).resolve().parent
PORT = 17643
ORIGIN = f"http://127.0.0.1:{PORT}"
# Single allowlist for routing, installation on the Mac and anonymous precaching.
OFFLINE_ASSETS = (
    "programme.js", "programme.css", "trajets.js", "trajets.css", "change.js", "change.css", "manifest.webmanifest",
    "icon-180.png", "icon-192.png", "icon-512.png",
    *(f"photo-{place}.jpg" for place in ("saigon", "ben-tre", "hoi-an", "hue", "ninh-binh", "ha-long", "hanoi")),
)
PUBLIC_ASSETS = (*OFFLINE_ASSETS, "sw.js")
PUBLIC_FILES = {"/voyage/": "programme.html", **{"/voyage/" + name: name for name in OFFLINE_ASSETS}}


def worker_script():
    # A changed resource must change the worker bytes, even at a stable URL.
    integrity = {}
    for route, name in PUBLIC_FILES.items():
        digest = hashlib.sha256((HERE / name).read_bytes()).digest()
        integrity[route] = "sha256-" + base64.b64encode(digest).decode("ascii")
    source = f"const FILES = {json.dumps(integrity)};\n" + (HERE / "sw.js").read_text(encoding="utf-8")
    version = hashlib.sha256(source.encode()).hexdigest()[:20]
    return f'const VERSION = "{version}";\n' + source


class Booking(BaseModel, extra="forbid"):
    status: Literal["confirmed", "flight", "pending"]
    title: str = Field(default="", max_length=100)
    note: str = Field(default="", max_length=400)
    address: str = Field(default="", max_length=200)
    hotel: str = Field(default="", pattern=r"^([a-z0-9-]+)?$")


def book_page(database):
    # Private content lives beside the journal, outside the installed web assets.
    # Never return a validation exception containing a travel record to the client.
    source = Path(database).with_name("reservations.local.json")
    try:
        records = TypeAdapter(dict[str, Booking]).validate_json(source.read_bytes())
        payload = {key: record.model_dump() for key, record in records.items()}
    except (OSError, ValidationError):
        payload = {}
    template = (HERE / "index.html").read_text(encoding="utf-8")
    safe = html.escape(json.dumps(payload, ensure_ascii=False), quote=True)
    try:
        notes = json.loads(source.with_name("notes.local.json").read_text(encoding="utf-8"))
        if not isinstance(notes, dict):
            notes = {}
    except (OSError, ValueError):
        notes = {}
    escaped = html.escape(json.dumps(notes, ensure_ascii=False), quote=True)
    return Response(template.replace("{{notes}}", escaped).replace("{{reservations}}", safe),
                    media_type="text/html")


class Proposal(BaseModel):
    day: int = Field(ge=3, le=22)
    text: str = Field(min_length=1, max_length=500)


class Decision(BaseModel):
    state: Literal["À discuter", "Retenue", "Écartée"]


def create_app(database, *, origin=ORIGIN):
    access = Access(database)

    def member(request: Request):
        name = access.member(request.cookies.get(COOKIE, ""))
        if not name:
            raise HTTPException(401)
        return name

    private_routes = APIRouter(dependencies=[Depends(member)])
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    with closing(sqlite3.connect(database)) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS proposals (id INTEGER PRIMARY KEY, day INTEGER, author TEXT, text TEXT, state TEXT)")

    @app.middleware("http")
    async def private(request: Request, call_next):
        if request.headers.get("host") != urlsplit(origin).netloc:
            return Response(status_code=403, headers={"Cache-Control": "private, no-store"})
        if request.method not in ("GET", "HEAD") and request.headers.get("origin") != origin:
            return Response(status_code=403, headers={"Cache-Control": "private, no-store"})
        result = await call_next(request)
        result.headers.update({"Cache-Control": "private, no-store", "Referrer-Policy": "no-referrer", "X-Frame-Options": "DENY", "X-Content-Type-Options": "nosniff"})
        path = request.url.path
        if path.startswith("/voyage/"):
            result.headers["X-Robots-Tag"] = "noindex, nofollow"
            policy = "default-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'"
            if path in ("/voyage/activer", "/voyage/prive"):
                policy += "; form-action 'none'"
            if path == "/voyage/":
                policy += "; connect-src 'self' https://open.er-api.com"
            result.headers["Content-Security-Policy"] = policy
        if (path in PUBLIC_FILES and result.status_code == 200 and request.method == "GET"
                and not request.url.query and "authorization" not in request.headers
                and "cookie" not in request.headers and "set-cookie" not in result.headers):
            result.headers["Cache-Control"] = "public, no-cache"
        return result

    @app.get("/voyage/sw.js")
    def worker():
        return Response(worker_script(), media_type="text/javascript", headers={"Service-Worker-Allowed": "/voyage/"})

    def public_asset(name):
        def serve():
            mime = {".webmanifest": "application/manifest+json", ".js": "text/javascript"}
            return FileResponse(HERE / name, media_type=mime.get(Path(name).suffix))
        return serve

    for route, name in PUBLIC_FILES.items():
        app.add_api_route(route, public_asset(name), methods=["GET"])

    @app.get("/voyage/activer")
    def activation():
        return FileResponse(HERE / "activation.html")

    @app.get("/voyage/activation.js")
    def activation_script():
        return FileResponse(HERE / "activation.js", media_type="text/javascript")

    @app.post("/voyage/activer")
    async def activate(request: Request):
        if (request.url.query or request.headers.get("content-type", "").split(";")[0] != "text/plain"
                or request.headers.get("content-length") not in (None, "43")):
            raise HTTPException(400)
        data = bytearray()
        async for part in request.stream():
            if len(data) + len(part) > 43:
                raise HTTPException(400)
            data.extend(part)
        grant = access.redeem(data.decode("ascii", errors="replace"))
        if not grant:
            raise HTTPException(401)
        value, lifetime = grant
        response = Response(status_code=204)
        response.set_cookie(COOKIE, value, max_age=lifetime, path="/voyage/",
                            secure=True, httponly=True, samesite="lax")
        return response

    @app.get("/voyage/prive")
    def page(request: Request):
        if not access.member(request.cookies.get(COOKIE, "")):
            # An anonymous navigation gets the activation UI, never a Basic challenge.
            return FileResponse(HERE / "activation.html", status_code=401)
        return book_page(database)

    @private_routes.get("/voyage/retours")
    def proposals():
        with closing(sqlite3.connect(database)) as db:
            db.row_factory = sqlite3.Row
            return [dict(r) for r in db.execute("SELECT * FROM proposals ORDER BY id")]

    @private_routes.post("/voyage/retours", status_code=201)
    def propose(item: Proposal, author=Depends(member)):
        if not item.text.strip():
            raise HTTPException(422)
        with closing(sqlite3.connect(database)) as db, db:
            db.execute("INSERT INTO proposals(day,author,text,state) VALUES(?,?,?,?)", (item.day, author, item.text.strip(), "À discuter"))
        return {"saved": True}

    @private_routes.patch("/voyage/retours/{item_id}")
    def decide(item_id: int, item: Decision):
        with closing(sqlite3.connect(database)) as db, db:
            if not db.execute("UPDATE proposals SET state=? WHERE id=?", (item.state, item_id)).rowcount:
                raise HTTPException(404)
        return {"saved": True}

    @private_routes.get("/voyage/{asset}")
    def asset(asset: str):
        if asset not in ("journal.js", "journal.css"):
            raise HTTPException(404)
        return FileResponse(HERE / asset)

    app.include_router(private_routes)
    return app


if __name__ == "__main__":
    os.umask(0o077)
    state = Path.home() / ".local/share/florian-hub/vietnam"
    state.mkdir(parents=True, exist_ok=True, mode=0o700)
    uvicorn.run(create_app(state / "journal.sqlite"), host="127.0.0.1", port=PORT, access_log=False)
