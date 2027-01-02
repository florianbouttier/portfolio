import base64
import hashlib
import json
import secrets
import time
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from access import COOKIE, END, LIFETIME, Access, issue_file
from hosted import hosted
from server import HERE, create_app

ORIGIN = "https://test-carnet.onrender.com"


@pytest.fixture(autouse=True)
def active_test_trip(monkeypatch, request):
    if request.node.name not in ("test_expiry_rotation_and_atomic_use", "test_local_invite_permissions"):
        monkeypatch.setattr("access.END", int(time.time()) + 7 * 86400)


def activate(client, access, name):
    token = access.issue(name)
    response = client.post("/voyage/activer", content=token, headers={
        "Origin": ORIGIN, "Content-Type": "text/plain"})
    assert response.status_code == 204
    cookie = response.headers["set-cookie"].lower()
    for part in ["httponly", "secure", "samesite=lax", "path=/voyage/", "max-age="]:
        assert part in cookie
    assert "domain=" not in cookie
    assert response.headers["cache-control"] == "private, no-store"
    assert client.cookies[COOKIE] != token
    return token


def test_restart(tmp_path, monkeypatch):
    monkeypatch.setenv("RENDER_EXTERNAL_HOSTNAME", "test-carnet.onrender.com")
    with patch("hosted.Path", return_value=tmp_path):
        with pytest.raises(RuntimeError, match="Volume"):
            hosted()
        with patch.object(Path, "is_mount", return_value=True):
            first = TestClient(hosted(), base_url=ORIGIN)
            access = Access(tmp_path / "journal.sqlite")
            routes = ["/voyage/prive", "/voyage/retours", "/voyage/journal.js", "/voyage/journal.css"]
            for route in routes:
                response = first.get(route)
                assert response.status_code == 401
                assert "no-store" in response.headers["cache-control"]
                assert "www-authenticate" not in response.headers
            item = {"day":16,"text":"Hoa Lư"}
            headers = {"Origin": ORIGIN}
            assert first.post("/voyage/retours",headers=headers,json=item).status_code == 401
            assert first.patch("/voyage/retours/1",headers=headers,json={"state":"Retenue"}).status_code == 401
            activate(first, access, "test-1")
            for route in routes:
                private = first.get(route)
                assert private.status_code == 200
                assert "no-store" in private.headers["cache-control"]
                assert "open.er-api.com" not in private.headers["content-security-policy"]
            for page in [first.get("/voyage/"), first.get("/voyage/prive")]:
                assert page.status_code == 200
                header = page.text.split("<header", 1)[1].split("</header>", 1)[0]
                assert header.count('href="https://alpharank.net/" aria-label="Accueil">← Accueil</a>') == 1
            assert first.post("/voyage/retours",json=item).status_code == 403
            assert first.get("/voyage/",headers={"Host":"foreign.invalid"}).status_code == 403
            assert first.post("/voyage/retours",headers=headers,json=item).status_code == 201
            jar = dict(first.cookies)
            first.close()
            with TestClient(hosted(),base_url=ORIGIN,cookies=jar) as second:
                assert second.get("/voyage/prive").status_code == 200
                second.cookies.clear()
                activate(second, access, "test-2")
                note = second.get("/voyage/retours").json()[0]
                assert note["text"] == "Hoa Lư" and note["author"] == "test-1"
                assert second.get("/voyage/").status_code == 200
                assert second.get("/api/health").status_code == 404


def test_public_installation(tmp_path):
    accounts = {name: secrets.token_urlsafe(32) for name in ("test-a", "test-b")}
    with TestClient(create_app(tmp_path / "test.sqlite", origin=ORIGIN), base_url=ORIGIN) as client:
        response = client.get("/voyage/manifest.webmanifest")
        assert response.headers["content-type"].startswith("application/manifest+json")
        manifest = response.json()
        assert manifest["id"] == manifest["scope"] == manifest["start_url"] == "/voyage/"
        assert manifest["display"] == "standalone"
        assert {icon["src"] for icon in manifest["icons"]} == {"/voyage/icon-192.png", "/voyage/icon-512.png"}

        worker = client.get("/voyage/sw.js")
        assert worker.headers["service-worker-allowed"] == "/voyage/"
        assert worker.headers["content-type"].startswith("text/javascript")
        assert "no-store" in worker.headers["cache-control"]
        version, listing, _ = worker.text.split("\n", 2)
        assert version.startswith("const VERSION = ")
        files = json.loads(listing.removeprefix("const FILES = ").removesuffix(";"))
        allowed = {
            "", "programme.js", "programme.css", "trajets.js", "trajets.css", "change.js", "change.css", "manifest.webmanifest",
            "icon-180.png", "icon-192.png", "icon-512.png", "photo-saigon.jpg", "photo-ben-tre.jpg",
            "photo-hoi-an.jpg", "photo-hue.jpg", "photo-ninh-binh.jpg", "photo-ha-long.jpg", "photo-hanoi.jpg",
        }
        assert files.keys() == {"/voyage/" + name for name in allowed}
        for path, integrity in files.items():
            public = client.get(path)
            assert public.status_code == 200
            assert public.headers["cache-control"] == "public, no-cache"
            assert "set-cookie" not in public.headers
            assert public.headers["x-robots-tag"] == "noindex, nofollow"
            digest = hashlib.sha256(public.content).digest()
            assert integrity == "sha256-" + base64.b64encode(digest).decode("ascii")

        assert "https://open.er-api.com" in client.get("/voyage/").headers["content-security-policy"]
        assert client.get("/voyage/index.html").status_code == 401
        assert client.get("/sw.js").status_code == 404
        assert client.get("/api/health").status_code == 404
        assert client.post("/voyage/", headers={"Origin": ORIGIN}).status_code == 405
        auth = ("test-a", accounts["test-a"])
        for request in (
            client.get("/voyage/", auth=auth),
            client.get("/voyage/", headers={"cookie": "testing=1"}),
            client.get("/voyage/?test=1"),
        ):
            assert "no-store" in request.headers["cache-control"]

        # A change in one public file triggers an update without changing URLs.
        (tmp_path / "sw.js").write_bytes((HERE / "sw.js").read_bytes())
        for name in allowed:
            name = name or "programme.html"
            (tmp_path / name).write_bytes((HERE / name).read_bytes())
        with patch("server.HERE", tmp_path):
            assert client.get("/voyage/sw.js").text == worker.text
            (tmp_path / "programme.html").write_text("<p>Test</p>")
            assert client.get("/voyage/sw.js").text.split("\n", 1)[0] != version


def test_private_reservations(tmp_path):
    accounts = {name: secrets.token_urlsafe(32) for name in ("test-a", "test-b")}
    records = tmp_path / "reservations.local.json"
    marker = "Hôtel fictif <test>"
    records.write_text(json.dumps({"sejour-sud": {"status": "confirmed", "title": marker}}))
    with TestClient(create_app(tmp_path / "test.sqlite", origin=ORIGIN), base_url=ORIGIN) as client:
        for path in ["/voyage/prive", "/voyage/reservations.local.json"]:
            assert client.get(path).status_code == 401
        for name in accounts:
            activate(client, Access(tmp_path / "test.sqlite"), name)
            result = client.get("/voyage/prive")
            assert result.status_code == 200 and result.headers["cache-control"] == "private, no-store"
            assert "Hôtel fictif &lt;test&gt;" in result.text
            assert client.get("/voyage/reservations.local.json").status_code == 404
        for path in ["/voyage/", "/voyage/sw.js", "/voyage/trajets.js", "/voyage/programme.js"]:
            page = client.get(path).text
            assert all(key not in page for key in ("Hôtel fictif", "booking.com", "TravelCenter", "/checkin", "search-booking"))
        records.write_text('{"unknown":{"status":"confirmed","hotel":"https://unsafe.invalid"}}')
        invalid = client.get("/voyage/prive")
        assert 'data-records="{}"' in invalid.text and "unsafe.invalid" not in invalid.text


def test_activation_is_explicit_and_scoped(tmp_path):
    journal = tmp_path / "test.sqlite"
    access = Access(journal)
    origin = {"Origin": ORIGIN, "Content-Type": "text/plain"}
    with TestClient(create_app(journal, origin=ORIGIN), base_url=ORIGIN) as client:
        for path in ["activer", "activation.js", "prive"]:
            page = client.get("/voyage/" + path)
            assert "no-store" in page.headers["cache-control"]
            assert "set-cookie" not in page.headers
            assert "www-authenticate" not in page.headers
        assert "invitation" in client.get("/voyage/prive").text
        token = access.issue("test")
        for path in ["prive", "retours", "journal.js", "journal.css", "devices.sqlite", "notes.local.json"]:
            assert client.get("/voyage/" + path, auth=("test", token)).status_code == 401
        assert client.post("/voyage/activer", content=token).status_code == 403
        assert client.post("/voyage/activer", content=token, headers={**origin,"Origin":"https://example.org"}).status_code == 403
        assert client.post("/voyage/activer?extra=1",content=token,headers=origin).status_code == 400
        assert client.post("/voyage/activer",content="x" * 44,headers=origin).status_code == 400
        assert client.post("/voyage/activer",content=token,headers=origin).status_code == 204
        assert client.post("/voyage/activer",content=token,headers=origin).status_code == 401
        assert client.get("/voyage/prive").status_code == 200
        assert COOKIE not in client.get("/").request.headers.get("cookie","")
        assert "no-store" in client.get("/voyage/").headers["cache-control"]
        assert client.get("/voyage/notes.local.json").status_code == 404
        assert client.get("/voyage/devices.sqlite").status_code == 404
        access.revoke("test")
        assert client.get("/voyage/prive").status_code == 401


def test_expiry_rotation_and_atomic_use(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    clock = [END - 10 * 86400]
    access = Access(tmp_path / "test.sqlite", clock=lambda: clock[0])
    old = access.issue("a")
    clock[0] += LIFETIME
    assert access.redeem(old) is None
    invite = access.issue("a")
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(access.redeem, (invite,invite)))
    assert results.count(None) == 1
    first = next(x for x in results if x)[0]
    assert access.member(first) == "a"
    pending = access.issue("a")
    replacement = access.issue("a")
    assert access.redeem(pending) is None
    assert access.member(first) == "a"
    second = access.redeem(replacement)[0]
    assert access.member(first) is None
    other = access.redeem(access.issue("b"))[0]
    access.revoke("b")
    assert access.member(other) is None
    assert access.member(second) == "a"
    clock[0] = END
    assert access.member(second) is None
    with pytest.raises(ValueError):
        access.issue("a")


def test_local_invite_permissions(tmp_path):
    access = Access(tmp_path / "test.sqlite",clock=lambda:END-3600)
    folder = tmp_path / "activations"
    path = issue_file(access, "test", folder)
    assert folder.stat().st_mode & 0o777 == 0o700
    assert path.stat().st_mode & 0o777 == 0o600
    assert access.path.stat().st_mode & 0o777 == 0o600
    token = path.read_text().strip().split("#")[1]
    assert token.encode() not in access.path.read_bytes()
    session, lifetime = access.redeem(token)
    assert session.encode() not in access.path.read_bytes()
    assert lifetime == 3600
