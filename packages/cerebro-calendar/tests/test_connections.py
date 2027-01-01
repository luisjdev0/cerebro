"""Integrations and connecting accounts: who may do what, and what never leaves the server."""

import base64
import hashlib
import json
from datetime import date, timedelta
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from cerebro_calendar import integrations, logsafe, oauth
from cerebro_calendar.api import app
from cryptography import x509
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding
from fastapi.testclient import TestClient
from tests.fakes import Dav, Google, Graph
from tests.helpers import ROOT, person, sql, token_for

SECRET = "google-client-secret-XYZ"


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture(autouse=True)
def clean(client):
    sql("DELETE FROM cerebro_calendar.connections")
    sql("DELETE FROM cerebro_calendar.integrations")
    sql("DELETE FROM cerebro_calendar.oauth_states")


@pytest.fixture
def google(client):
    fake = Google()
    app.state.syncer.transport = fake.transport
    resp = client.put("/integrations/google", headers=ROOT, json={"client_id": "gid", "client_secret": SECRET})
    assert resp.status_code == 200, resp.text
    return fake


def start(client, headers, provider="google") -> dict:
    resp = client.post("/connections/oauth/start", headers=headers, json={"provider": provider})
    assert resp.status_code == 200, resp.text
    return resp.json()


def test_integrations_are_for_administrators_and_hold_no_secret(client, google):
    me, _ = person()
    owner, _ = person("owner")
    for headers in (me, owner):
        assert client.get("/integrations", headers=headers).status_code == 403
        body = {"client_id": "x", "client_secret": "y"}
        assert client.put("/integrations/google", headers=headers, json=body).status_code == 403
        assert client.delete("/integrations/google", headers=headers).status_code == 403
        assert client.post("/integrations/microsoft/certificate", headers=headers).status_code == 403
        assert client.get("/integrations/microsoft/certificate", headers=headers).status_code == 403
    admin, _ = person("admin")
    found = client.get("/integrations", headers=admin)
    assert SECRET not in found.text
    one = {i["provider"]: i for i in found.json()["items"]}
    assert one["google"]["state"] == "ready" and one["google"]["has_secret"]
    assert one["google"]["redirect_mode"] == "auto"
    assert one["google"]["redirect_uri"] == "https://cerebro.example/api/calendar/oauth/callback"
    assert one["microsoft"]["state"] == "not_configured" and one["caldav"]["state"] == "ready"
    stored = sql("SELECT secret_enc FROM cerebro_calendar.integrations", fetch=True)
    assert SECRET not in stored[0]["secret_enc"]
    assert {p["provider"]: p["available"] for p in client.get("/providers", headers=me).json()["items"]} == {
        "google": True, "microsoft": False, "caldav": True,
    }  # fmt: skip


def test_credential_expiry_is_told(client, google):
    soon = str(date.today() + timedelta(days=10))
    resp = client.put("/integrations/google", headers=ROOT, json={"client_id": "gid", "secret_expires_on": soon})
    assert resp.json()["state"] == "expiring" and resp.json()["has_secret"] and soon in resp.json()["warning"]
    past = str(date.today() - timedelta(days=3))
    resp = client.put("/integrations/google", headers=ROOT, json={"client_id": "gid", "secret_expires_on": past})
    assert resp.json()["state"] == "expired" and resp.json()["expires_in_days"] < 0


def test_connect_is_bound_to_who_started_and_works_once(client, google):
    me, me_id = person()
    other, _ = person()
    started = start(client, me)
    query = parse_qs(urlsplit(started["authorization_url"]).query)
    assert query["code_challenge_method"] == ["S256"] and query["access_type"] == ["offline"]
    assert started["mode"] == "auto" and query["redirect_uri"] == [started["redirect_uri"]]
    body = {"code": "the-code", "state": started["state"]}
    # someone else following the link cannot finish it, and does not use it up
    assert client.post("/connections/oauth/complete", headers=other, json=body).status_code == 422
    assert client.get("/connections", headers=other).json()["items"] == [] and not google.token_posts
    done = client.post("/connections/oauth/complete", headers=me, json=body)
    assert done.status_code == 200, done.text
    assert done.json()["account"] == "person@example.com" and done.json()["status"] == "ok"
    sent = google.token_posts[0]
    assert sent["code"] == "the-code" and sent["client_secret"] == SECRET
    digest = hashlib.sha256(sent["code_verifier"].encode()).digest()
    assert query["code_challenge"] == [base64.urlsafe_b64encode(digest).rstrip(b"=").decode()]
    assert "refresh-" not in done.text and "access-" not in done.text
    stored = sql("SELECT credentials_enc FROM cerebro_calendar.connections", fetch=True)[0]["credentials_enc"]
    assert "refresh-" not in stored
    assert client.post("/connections/oauth/complete", headers=me, json=body).status_code == 422


def test_the_pasted_address_and_the_return(client, google):
    me, _ = person()
    started = start(client, me)
    back = client.get("/oauth/callback", params={"code": "c1", "state": started["state"]}, follow_redirects=False)
    assert back.status_code == 302 and back.headers["referrer-policy"] == "no-referrer"
    assert back.headers["location"] == f"https://cerebro.example/calendar/connect#code=c1&state={started['state']}"
    assert not google.token_posts and client.get("/connections", headers=me).json()["total"] == 0
    pasted = f"{integrations.PASTE_REDIRECT}?state={started['state']}&code=c1&scope=x"
    resp = client.post("/connections/oauth/complete", headers=me, json={"callback_url": pasted})
    assert resp.status_code == 200, resp.text


def test_expired_states_refusals_and_provider_errors(client, google):
    me, _ = person()
    state = start(client, me)["state"]
    sql("UPDATE cerebro_calendar.oauth_states SET expires_at = now() - interval '1 second'")
    assert client.post("/connections/oauth/complete", headers=me, json={"code": "c", "state": state}).status_code == 422
    state = start(client, me)["state"]
    pasted = f"http://localhost/x?error=access_denied&state={state}"
    assert client.post("/connections/oauth/complete", headers=me, json={"callback_url": pasted}).status_code == 422
    google.fail.add("token")
    state = start(client, me)["state"]
    resp = client.post("/connections/oauth/complete", headers=me, json={"code": "c", "state": state})
    assert resp.status_code == 422 and "SECRET-ECHO" not in resp.text and SECRET not in resp.text


def test_who_may_connect(client, google):
    me, me_id = person()
    assert client.post("/connections/oauth/start", headers=ROOT, json={"provider": "google"}).status_code == 403
    narrowed = token_for(me_id, module_scopes={"calendar": {"calendars": []}})
    assert client.post("/connections/oauth/start", headers=narrowed, json={"provider": "google"}).status_code == 403
    assert client.get("/connections", headers=narrowed).status_code == 403
    reader = token_for(me_id, scopes=("read",))
    assert client.post("/connections/oauth/start", headers=reader, json={"provider": "google"}).status_code == 403
    assert client.post("/connections/oauth/start", headers=me, json={"provider": "microsoft"}).status_code == 409


def test_paste_mode_without_https():
    class Http:
        cerebro_public_url = "http://192.168.1.5:8090"

    class Local:
        cerebro_public_url = "http://localhost:8090"

    assert integrations.redirect(Http) == (integrations.PASTE_REDIRECT, "paste")
    assert integrations.redirect(Local) == ("http://localhost:8090/api/calendar/oauth/callback", "auto")


def test_the_return_is_not_logged():
    line = "GET /oauth/callback?code=4/abc&state=zzz HTTP/1.1"
    assert logsafe.redact(line) == "GET /oauth/callback?[redacted] HTTP/1.1"


def test_microsoft_certificate(client):
    fake = Graph()
    app.state.syncer.transport = fake.transport
    resp = client.put("/integrations/microsoft", headers=ROOT, json={"client_id": "mid"})
    assert resp.status_code == 200, resp.text
    first = resp.json()
    assert first["credential_type"] == "certificate" and first["tenant"] == "common" and first["state"] == "ready"
    assert "PRIVATE" not in resp.text
    pem = client.get("/integrations/microsoft/certificate", headers=ROOT)
    assert "BEGIN CERTIFICATE" in pem.text and "PRIVATE" not in pem.text
    certificate = x509.load_pem_x509_certificate(pem.content)

    me, _ = person()
    state = start(client, me, "microsoft")["state"]
    resp = client.post("/connections/oauth/complete", headers=me, json={"code": "c", "state": state})
    assert resp.status_code == 200, resp.text
    sent = fake.token_posts[0]
    assert sent["client_assertion_type"] == oauth.ASSERTION_TYPE and "client_secret" not in sent
    header, claims, signature = (base64.urlsafe_b64decode(p + "=" * (-len(p) % 4)) for p in sent["client_assertion"].split("."))
    assert json.loads(header)["alg"] == "PS256"
    thumb = base64.urlsafe_b64encode(certificate.fingerprint(hashes.SHA256())).rstrip(b"=").decode()
    assert json.loads(header)["x5t#S256"] == thumb
    claims = json.loads(claims)
    assert claims["iss"] == claims["sub"] == "mid"
    assert claims["aud"] == "https://login.microsoftonline.com/common/oauth2/v2.0/token"
    signed = sent["client_assertion"].rsplit(".", 1)[0].encode()
    certificate.public_key().verify(signature, signed, padding.PSS(padding.MGF1(hashes.SHA256()), 32), hashes.SHA256())

    # a second certificate waits until it is activated
    waiting = client.post("/integrations/microsoft/certificate", headers=ROOT).json()
    assert waiting["certificate"] == first["certificate"] and waiting["pending_certificate"]
    assert client.get("/integrations/microsoft/certificate?pending=true", headers=ROOT).text != pem.text
    active = client.post("/integrations/microsoft/certificate/activate", headers=ROOT).json()
    assert active["certificate"] == waiting["pending_certificate"] and active["pending_certificate"] is None
    assert active["connected_accounts"] == 1 and "person@example.com" not in json.dumps(active)
    assert client.post("/integrations/microsoft/certificate/activate", headers=ROOT).status_code == 409
    secret = client.put("/integrations/microsoft", headers=ROOT, json={"client_id": "mid", "credential_type": "secret"})
    assert secret.status_code == 422


def test_caldav_connect(client):
    fake = Dav()
    app.state.syncer.dav = fake.fetcher()
    me, _ = person()
    body = {"server_url": "dav.example.com", "username": "me@example.com", "password": fake.password}
    resp = client.post("/connections/caldav", headers=me, json=body)
    assert resp.status_code == 200, resp.text
    assert resp.json()["server_host"] == "dav.example.com" and fake.password not in resp.text
    stored = sql("SELECT credentials_enc FROM cerebro_calendar.connections", fetch=True)[0]["credentials_enc"]
    assert fake.password not in stored
    wrong = client.post("/connections/caldav", headers=me, json={**body, "password": "nope-nope"})
    assert wrong.status_code == 422 and "nope-nope" not in wrong.text
    # the same account again renews it
    assert client.post("/connections/caldav", headers=me, json=body).json()["id"] == resp.json()["id"]
    found = client.get(f"/connections/{resp.json()['id']}/calendars", headers=me).json()["items"]
    assert [(c["name"], c["color"], c["writable"]) for c in found] == [("Work", "#00ff00", True)]


@pytest.mark.parametrize("url", ["https://internal.example.com", "http://dav.example.com", "https://169.254.169.254/x"])
def test_caldav_addresses_are_guarded(client, url):
    fake = Dav()
    fake.addresses = {"internal.example.com": ["10.0.0.5"], "169.254.169.254": ["169.254.169.254"]}
    app.state.syncer.dav = fake.fetcher()
    me, _ = person()
    body = {"server_url": url, "username": "me@example.com", "password": fake.password}
    assert client.post("/connections/caldav", headers=me, json=body).status_code == 422
    assert not fake.requests


def test_caldav_redirects_are_checked_and_keep_the_password_in_the_domain(client):
    fake = Dav()
    fake.addresses = {"internal.example.org": ["127.0.0.1"]}
    seen = []

    def handle(request):
        seen.append((request.headers["host"], "authorization" in request.headers))
        target = {"dav.example.com": "https://elsewhere.example.org/", "elsewhere.example.org": "https://internal.example.org/"}
        return httpx.Response(301, headers={"location": target[request.headers["host"]]})

    fetcher = fake.fetcher()
    fetcher.transport = httpx.MockTransport(handle)
    app.state.syncer.dav = fetcher
    me, _ = person()
    body = {"server_url": "dav.example.com", "username": "me@example.com", "password": fake.password}
    resp = client.post("/connections/caldav", headers=me, json=body)
    assert resp.status_code == 422 and "private" in resp.text
    assert ("dav.example.com", True) in seen and ("elsewhere.example.org", False) in seen
    assert all(host != "internal.example.org" for host, _ in seen)
