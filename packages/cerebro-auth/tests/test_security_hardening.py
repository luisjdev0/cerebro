"""Regression tests for the findings of the 2026 security review: master credential changes,
administrators, sign-in limits, redirect URIs, registration limits, refresh token reuse,
reserved token names and service tokens."""

from __future__ import annotations

import asyncio
import hashlib
import uuid
from urllib.parse import urlencode

import asyncpg
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from cerebro_auth import oauth, passwords
from cerebro_auth.api import create_app
from cerebro_auth.auth import ALL_MODULES
from cerebro_auth.config import get_settings

from .test_oauth import REDIRECT, _authorize, _code, _exchange, _form, _register, _reachable

PASSWORD = "master-long-password"


def _unique(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8]}"


def _settings(**overrides):
    return get_settings().model_copy(update={"public_url": "https://cerebro.test", **overrides})


def _master(name: str, password: str = PASSWORD, **overrides):
    return _settings(admin_user=name, admin_password=SecretStr(password), **overrides)


def _client(settings=None, address: str = "testclient"):
    return TestClient(create_app(settings or _settings()), follow_redirects=False, client=(address, 50000))


@pytest.fixture(autouse=True)
def _fresh_limits():
    if not _reachable():
        pytest.skip("Postgres not reachable at DATABASE_URL")
    passwords.reset_throttle()
    oauth._registrations.clear()


def _root():
    return {"Authorization": f"Bearer {get_settings().api_token}"}


def _bearer(token: str):
    return {"Authorization": f"Bearer {token}"}


def _user(c, level: str = "user") -> str:
    name = _unique("u")
    r = c.post("/users", json={"name": name, "access_level": level, "password": PASSWORD}, headers=_root())
    assert r.status_code == 201, r.text
    return name


def _login(c, name: str, password: str = PASSWORD, forwarded: str | None = None, **extra):
    headers = {"X-Forwarded-For": forwarded} if forwarded else {}
    return c.post("/login/password", json={"name": name, "password": password, **extra}, headers=headers)


def _sql(query: str, *args):
    async def run():
        conn = await asyncpg.connect(dsn=get_settings().database_url, server_settings={"search_path": "cerebro_auth"})
        try:
            return await conn.fetch(query, *args)
        finally:
            await conn.close()

    return asyncio.run(run())


def _connect(c, user: str, password: str = PASSWORD) -> dict:
    client_id = _register(c)
    tokens = _exchange(c, client_id, _code(_authorize(c, client_id, user, password))).json()
    return tokens


def _refresh(c, token: str):
    return _form(c, "/oauth/token", {"grant_type": "refresh_token", "refresh_token": token})


# ------------------------------------------------------------- master credentials


@pytest.mark.parametrize("change", ["password", "name", "removed"])
def test_changing_the_master_credentials_closes_its_sessions_and_connectors(change):
    name = _unique("master")
    with _client(_master(name)) as c:
        cli = _login(c, name, remember=True).json()["token"]
        connection = _connect(c, name)

    with _client(_master(name)) as c:  # a restart with the same credentials keeps them
        assert c.get("/users", headers=_bearer(cli)).status_code == 200

    changed = {
        "password": _master(name, "another-long-password"),
        "name": _master(_unique("master")),
        "removed": _settings(),
    }[change]
    with _client(changed) as c:
        assert c.get("/users", headers=_bearer(cli)).status_code == 401
        assert c.get("/users", headers=_bearer(connection["access_token"])).status_code == 401
        assert _refresh(c, connection["refresh_token"]).status_code == 400


def test_the_master_password_is_only_kept_as_an_argon2_hash():
    with _client(_master(_unique("master"))):
        pass
    (row,) = _sql("SELECT password_hash FROM master_credentials")
    assert row["password_hash"].startswith("$argon2id$")


# ------------------------------------------------------------- administrators


def test_administrators_are_never_scoped():
    with _client() as c:
        for extra in ({"allowed_modules": ["flows"]}, {"module_scopes": {"memory": {"contexts": ["a"]}}}, {"allowed_modules": []}):
            r = c.post("/tokens", json={"name": _unique("a"), "scopes": ["read"], "access_level": "admin", **extra}, headers=_root())
            assert r.status_code == 422 and "never limited" in r.text, extra
            admin = _user(c, "admin")
            r = c.post("/tokens", json={"name": _unique("a"), "scopes": ["read"], "user": admin, **extra}, headers=_root())
            assert r.status_code == 422, extra
        for extra in ({}, {"allowed_modules": ["memory", "docs", "flows", "planner", "hooks", "calendar"], "module_scopes": {}}):
            r = c.post("/tokens", json={"name": _unique("a"), "scopes": ["read"], "access_level": "admin", **extra}, headers=_root())
            assert r.status_code == 201, r.text
            assert c.post("/login", json={"token": r.json()["token"]}).json()["allowed_modules"] == sorted(ALL_MODULES)


def test_an_admin_token_stored_with_a_module_subset_is_a_full_admin():
    token = _unique("legacy")
    _sql(
        "INSERT INTO api_tokens (token_hash, name, scopes, access_level, allowed_modules) "
        "VALUES ($1, $2, '{read,write}', 'admin', '{flows}')",
        hashlib.sha256(token.encode()).hexdigest(),
        _unique("legacy"),
    )
    with _client() as c:
        assert c.post("/login", json={"token": token}).json()["allowed_modules"] == sorted(ALL_MODULES)
        assert c.get("/users", headers=_bearer(token)).status_code == 200


# ------------------------------------------------------------- service tokens and reserved names


def test_new_service_tokens_cannot_have_the_user_level_but_old_ones_keep_working():
    token = _unique("old-svc")
    _sql(
        "INSERT INTO api_tokens (token_hash, name, scopes, access_level, allowed_modules) "
        "VALUES ($1, $2, '{read}', 'user', '{docs}')",
        hashlib.sha256(token.encode()).hexdigest(),
        _unique("old-svc"),
    )
    with _client() as c:
        r = c.post("/tokens", json={"name": _unique("s"), "scopes": ["read"], "access_level": "user", "allowed_modules": ["docs"]}, headers=_root())
        assert r.status_code == 422 and "service token" in r.json()["detail"]
        assert c.post("/login", json={"token": token}).json()["access_level"] == "user"


def test_session_names_are_reserved_and_do_not_make_a_token_the_master():
    name = _unique("master")
    fake = _unique("fake")
    with _client(_master(name)) as c:
        r = c.post("/tokens", json={"name": f"session:{name}:x", "scopes": ["read"], "access_level": "admin"}, headers=_root())
        assert r.status_code == 422 and "reserved" in r.text
        # One created before the name was reserved, without being an admin's.
        _sql(
            "INSERT INTO api_tokens (token_hash, name, scopes, access_level, allowed_modules) "
            "VALUES ($1, $2, '{read,write}', 'user', '{docs}')",
            hashlib.sha256(fake.encode()).hexdigest(),
            f"session:{name}:x",
        )
        assert c.get("/me", headers=_bearer(fake)).status_code == 403


# ------------------------------------------------------------- sign-in limits


def test_parallel_guesses_cannot_exceed_the_limit():
    async def run():
        pool = await asyncpg.create_pool(dsn=get_settings().database_url, server_settings={"search_path": "cerebro_auth"})
        try:
            async def guess(i):
                try:
                    await passwords.check_user_password(pool, get_settings(), "nobody-parallel", f"wrong-{i}", "203.0.113.9")
                except passwords.InvalidCredentialsError:
                    return 401
                except passwords.AccountLockedError:
                    return 429

            return await asyncio.gather(*(guess(i) for i in range(40)))
        finally:
            await pool.close()

    assert asyncio.run(run()).count(401) == get_settings().max_failed_attempts


def test_unknown_and_existing_users_are_answered_alike():
    with _client() as c:
        existing = _user(c)
        limit = get_settings().max_failed_attempts
        answers = [
            [(r.status_code, r.json()["detail"].split(" in ")[0]) for r in (_login(c, n, "wrong-password-x") for _ in range(limit + 1))]
            for n in (existing, _unique("ghost"))
        ]
        assert answers[0] == answers[1]
        assert answers[0][-1][0] == 429


def test_one_address_cannot_lock_the_account_for_the_others():
    with _client() as c:  # the peer is not an address: nothing forwarded is believed
        name = _user(c)
    with _client(address="10.0.0.1") as c:  # a trusted proxy
        for _ in range(get_settings().max_failed_attempts + 1):
            _login(c, name, "wrong-password-x", forwarded="203.0.113.1")
        assert _login(c, name, forwarded="203.0.113.1").status_code == 429
        assert _login(c, name, forwarded="203.0.113.2").status_code == 200
        # A header the client wrote itself, in front of what the proxy saw, changes nothing.
        assert _login(c, name, forwarded="203.0.113.2, 203.0.113.1").status_code == 429


def test_forwarded_addresses_from_an_untrusted_peer_are_ignored():
    with _client(address="198.51.100.7") as c:
        name = _user(c)
        for i in range(get_settings().max_failed_attempts):
            assert _login(c, name, "wrong-password-x", forwarded=f"203.0.113.{i}").status_code == 401
        assert _login(c, name, forwarded="203.0.113.99").status_code == 429


def test_the_account_ceiling_spares_an_address_that_signed_in_before():
    settings = _settings(max_failed_attempts_per_account=6)
    with _client(settings, address="10.0.0.1") as c:
        name = _user(c)
        assert _login(c, name, forwarded="203.0.113.50").status_code == 200
        for i in range(6):
            assert _login(c, name, "wrong-password-x", forwarded=f"203.0.113.{i}").status_code == 401
        assert _login(c, name, forwarded="203.0.113.200").status_code == 429
        assert _login(c, name, forwarded="203.0.113.50").status_code == 200


def test_a_public_address_is_limited_across_names_but_a_shared_private_one_is_not():
    settings = _settings(max_failed_attempts_per_address=3)
    with _client(settings, address="10.0.0.1") as c:
        for _ in range(3):
            _login(c, _unique("g"), "wrong-password-x", forwarded="8.8.8.8")
        assert _login(c, _unique("g"), "wrong-password-x", forwarded="8.8.8.8").status_code == 429
        for _ in range(8):
            assert _login(c, _unique("g"), "wrong-password-x").status_code == 401


def test_password_hashing_does_not_block_the_event_loop():
    async def run():
        ticks = 0

        async def tick():
            nonlocal ticks
            while True:
                ticks += 1
                await asyncio.sleep(0.001)

        task = asyncio.create_task(tick())
        await asyncio.sleep(0)
        await asyncio.gather(*(passwords.verify_password_async(None, "x" * 20) for _ in range(12)))
        task.cancel()
        return ticks

    assert asyncio.run(run()) > 10


# ------------------------------------------------------------- redirect URIs


@pytest.mark.parametrize(
    "uri",
    [
        "https://claude.ai@evil.example/cb",
        "https://user:pw@evil.example/cb",
        "com.app://claude.ai@evil/cb",
        "https://claude.ai%2F.evil.example/cb",
        "https://evil.example\\@claude.ai/cb",
        "https://cl\u0430ude.ai/cb",
        "https://claude.ai:99999/cb",
        "https://claude.ai/cb\n",
    ],
)
def test_misleading_redirect_uris_are_refused(uri):
    assert not oauth.redirect_uri_allowed(get_settings(), uri)


def test_the_allowlist_matches_hosts_not_prefixes():
    s = _settings(oauth_redirect_allowlist="https://claude.ai, https://chatgpt.com/connector/, http://localhost/cb, cursor://")
    for ok in (
        "https://claude.ai/api/cb",
        "https://claude.ai:443/x",
        "https://chatgpt.com/connector/oauth/1",
        "http://localhost:5555/cb",
        "cursor://anysphere/cb",
    ):
        assert oauth.redirect_uri_allowed(s, ok), ok
    for bad in (
        "https://claude.ai.evil.example/cb",
        "https://claude.ai:8443/x",
        "https://chatgpt.com/connectorx",
        "https://chatgpt.com/connector/../other",
        "https://chatgpt.com/connector/%2e%2e/other",
        "http://localhost/other",
        "vscode://x/cb",
    ):
        assert not oauth.redirect_uri_allowed(s, bad), bad


def test_the_sign_in_page_names_only_the_destination_and_the_allowlist_holds_at_authorization():
    with _client() as c:
        client_id = _register(c, "https://c.example:8443/cb?x=1")
        query = {"response_type": "code", "client_id": client_id, "redirect_uri": "https://c.example:8443/cb?x=1", "code_challenge": "c"}
        page = c.get("/oauth/authorize", params=query)
        assert "returns to <b>c.example:8443</b>" in page.text
    with _client(_settings(oauth_redirect_allowlist="https://claude.ai/")) as c:
        assert c.get("/oauth/authorize", params=query).status_code == 400


# ------------------------------------------------------------- request sizes and registration


def test_registration_and_form_bodies_are_limited():
    with _client() as c:
        def register(uris):
            return c.post("/oauth/register", json={"redirect_uris": uris})

        assert register([REDIRECT] * 11).status_code == 400
        assert register(["https://c.example/" + "a" * 2000]).status_code == 400
        assert register([REDIRECT] * 10).status_code == 201
        assert c.post("/oauth/register", content=b" " * 20_000).status_code == 413
        for path in ("/oauth/authorize", "/oauth/token"):
            assert _form(c, path, {"x": "a" * 20_000}).status_code == 413


def test_registrations_are_limited_per_public_address():
    with _client(_settings(max_registrations_per_address_per_hour=2), address="10.0.0.1") as c:
        def register(forwarded):
            return c.post("/oauth/register", json={"redirect_uris": [REDIRECT]}, headers={"X-Forwarded-For": forwarded} if forwarded else {})

        assert [register("8.8.4.4").status_code for _ in range(3)] == [201, 201, 429]
        assert [register(None).status_code for _ in range(4)] == [201] * 4


def test_a_full_client_table_never_drops_a_connected_client(monkeypatch):
    name = _unique("master")
    with _client(_master(name)) as c:
        connection = _connect(c, name)
        monkeypatch.setattr(oauth, "MAX_CLIENTS", 1)
        for _ in range(3):
            _register(c)
        assert _refresh(c, connection["refresh_token"]).status_code == 200


# ------------------------------------------------------------- refresh token reuse


def test_reusing_a_rotated_refresh_token_ends_the_connection():
    name = _unique("master")
    with _client(_master(name)) as c:
        first = _connect(c, name)
        other = _connect(c, name)
        second = _refresh(c, first["refresh_token"]).json()

        # Right after the rotation it is taken for a retry.
        assert _refresh(c, first["refresh_token"]).status_code == 400
        assert c.get("/users", headers=_bearer(second["access_token"])).status_code == 200

        _sql("UPDATE oauth_used_refresh_tokens SET used_at = now() - interval '5 minutes'")
        assert _refresh(c, first["refresh_token"]).status_code == 400
        assert _refresh(c, second["refresh_token"]).status_code == 400
        assert c.get("/users", headers=_bearer(second["access_token"])).status_code == 401
        assert _refresh(c, other["refresh_token"]).status_code == 200
