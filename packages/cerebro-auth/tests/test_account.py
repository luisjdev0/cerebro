"""Self-service "My account": own profile and sessions, scoped to the caller's identity."""

from __future__ import annotations

import asyncio
import uuid

import asyncpg

from cerebro_auth.config import get_settings

from .test_oauth import (  # noqa: F401 - `env` is a fixture
    PASSWORD,
    _authorize,
    _code,
    _exchange,
    _exec,
    _form,
    _register,
    env,
)


def _root():
    return {"Authorization": f"Bearer {get_settings().api_token}"}


def _bearer(token):
    return {"Authorization": f"Bearer {token}"}


def _user(c, level="user", email=None):
    name = f"acc-{uuid.uuid4().hex[:8]}"
    body = {"name": name, "access_level": level, "password": PASSWORD, "email": email}
    assert c.post("/users", json=body, headers=_root()).status_code == 201
    return name


def _login(c, name, **extra):
    r = c.post("/login/password", json={"name": name, "password": PASSWORD, **extra})
    assert r.status_code == 200, r.text
    return _bearer(r.json()["token"])


def _sessions(c, headers):
    r = c.get("/me/sessions", headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


def _connect(c, name):
    client_id = _register(c)
    tok = _exchange(c, client_id, _code(_authorize(c, client_id, name))).json()
    return client_id, tok


def _refresh(c, client_id, tok):
    return _form(
        c, "/oauth/token", {"grant_type": "refresh_token", "refresh_token": tok["refresh_token"], "client_id": client_id}
    )


def _expire(name):
    asyncio.run(
        _exec(
            "UPDATE api_tokens SET expires_at = now() - interval '1 hour' WHERE name LIKE $1 AND origin = 'mcp'",
            f"session:{name}:%",
        )
    )


def _api_token(c, name):
    body = {"name": f"tok-{uuid.uuid4().hex[:8]}", "scopes": ["read", "write"], "user": name}
    r = c.post("/tokens", json=body, headers=_root())
    assert r.status_code == 201, r.text
    return r.json()


def test_profile_of_the_caller(env):
    c, _ = env
    name = _user(c, email="someone@example.com")
    slug = f"g-{uuid.uuid4().hex[:8]}"
    assert c.post("/groups", json={"slug": slug, "name": "Support"}, headers=_root()).status_code == 201
    assert c.post(f"/groups/{slug}/members", json={"user": name}, headers=_root()).status_code == 201
    me = c.get("/me", headers=_login(c, name)).json()
    assert me["name"] == name and me["email"] == "someone@example.com" and me["access_level"] == "user"
    assert me["groups"] == ["Support"] and me["master"] is False and me["created_at"]


def test_email_is_validated_unique_and_clearable(env):
    c, _ = env
    taken = f"{uuid.uuid4().hex[:8]}@Example.com"
    _user(c, email=taken)
    headers = _login(c, _user(c))
    assert c.patch("/me", json={"email": "not-an-address"}, headers=headers).status_code == 422
    assert c.patch("/me", json={"email": taken.lower()}, headers=headers).status_code == 409
    mine = f"{uuid.uuid4().hex[:8]}@example.com"
    assert c.patch("/me", json={"email": f"  {mine} "}, headers=headers).json()["email"] == mine
    assert c.patch("/me", json={"email": mine}, headers=headers).status_code == 200  # your own is not "taken"
    assert c.patch("/me", json={"email": ""}, headers=headers).json()["email"] is None
    assert c.patch("/me", json={"email": mine, "access_level": "admin"}, headers=headers).status_code == 422


def test_writes_need_a_session_token_and_root_has_no_account(env):
    c, _ = env
    name = _user(c)
    session = _login(c, name)
    api = _bearer(_api_token(c, name)["token"])
    assert c.get("/me", headers=api).status_code == 200
    other = _sessions(c, api)[0]["id"]
    assert c.patch("/me", json={"email": None}, headers=api).status_code == 403
    assert c.delete("/me/sessions", headers=api).status_code == 403
    assert c.delete(f"/me/sessions/{other}", headers=api).status_code == 403
    assert c.get("/me", headers=session).status_code == 200
    for path in ("/me", "/me/sessions"):
        assert c.get(path, headers=_root()).status_code == 403
        assert c.get(path).status_code == 401


def test_origin_of_a_session(env):
    c, _ = env
    name = _user(c)
    portal = _login(c, name, origin="portal")
    _login(c, name, origin="cli", remember=True)
    _login(c, name, remember=True)  # a CLI that predates `origin`
    _login(c, name)
    _connect(c, name)
    rows = _sessions(c, portal)
    assert sorted(str(r["origin"]) for r in rows) == ["None", "cli", "cli", "mcp", "portal"]
    assert rows[0]["current"] and rows[0]["origin"] == "portal" and sum(r["current"] for r in rows) == 1
    assert c.post("/login/password", json={"name": name, "password": PASSWORD, "origin": "mcp"}).status_code == 422


def test_only_your_own_sessions(env):
    c, _ = env
    mine, theirs = _login(c, _user(c)), _login(c, _user(c, level="admin"))
    foreign = _sessions(c, theirs)[0]["id"]
    assert [r["id"] for r in _sessions(c, mine)] != [foreign]
    assert c.delete(f"/me/sessions/{foreign}", headers=mine).status_code == 404
    assert c.delete(f"/me/sessions/{uuid.uuid4()}", headers=mine).status_code == 404
    assert c.delete("/me/sessions", headers=mine).json() == {"closed": 0}
    assert c.get("/me", headers=theirs).status_code == 200


def test_an_api_token_is_not_a_session(env):
    c, _ = env
    name = _user(c)
    session = _login(c, name)
    api = _api_token(c, name)
    assert api["id"] not in [r["id"] for r in _sessions(c, session)]
    assert c.delete(f"/me/sessions/{api['id']}", headers=session).status_code == 404
    assert c.delete("/me/sessions", headers=session).status_code == 200
    assert c.get("/me", headers=_bearer(api["token"])).status_code == 200


def test_close_one_session_but_not_the_current_one(env):
    c, _ = env
    name = _user(c)
    other, mine = _login(c, name), _login(c, name)
    current, rest = _sessions(c, mine)
    assert c.delete(f"/me/sessions/{current['id']}", headers=mine).status_code == 409
    assert c.delete(f"/me/sessions/{rest['id']}", headers=mine).status_code == 204
    assert c.get("/me", headers=other).status_code == 401
    assert len(_sessions(c, mine)) == 1


def test_closing_a_connection_revokes_its_refresh_token(env):
    c, _ = env
    name = _user(c)
    mine = _login(c, name)
    client_id, tok = _connect(c, name)
    row = next(r for r in _sessions(c, mine) if r["origin"] == "mcp")
    assert row["expires_at"] is None
    assert c.delete(f"/me/sessions/{row['id']}", headers=mine).status_code == 204
    assert c.get("/me", headers=_bearer(tok["access_token"])).status_code == 401
    assert _refresh(c, client_id, tok).status_code == 400


def test_an_idle_connection_is_still_listed_and_closable(env):
    c, _ = env
    name = _user(c)
    mine = _login(c, name)
    client_id, tok = _connect(c, name)
    _expire(name)
    row = next(r for r in _sessions(c, mine) if r["origin"] == "mcp")
    assert c.delete(f"/me/sessions/{row['id']}", headers=mine).status_code == 204
    assert _refresh(c, client_id, tok).status_code == 400
    assert [r["origin"] for r in _sessions(c, mine)] == [None]


def test_a_refreshed_connection_stays_one_row(env):
    c, _ = env
    name = _user(c)
    mine = _login(c, name)
    client_id, tok = _connect(c, name)
    before = next(r for r in _sessions(c, mine) if r["origin"] == "mcp")
    new = _refresh(c, client_id, tok).json()
    after = [r for r in _sessions(c, mine) if r["origin"] == "mcp"]
    assert after == [before]  # same id and start
    assert c.get("/me", headers=_bearer(tok["access_token"])).status_code == 401
    assert c.delete(f"/me/sessions/{before['id']}", headers=mine).status_code == 204
    assert c.get("/me", headers=_bearer(new["access_token"])).status_code == 401
    assert _refresh(c, client_id, new).status_code == 400


def test_close_the_others_keeps_the_current_one(env):
    c, _ = env
    name = _user(c)
    other, mine = _login(c, name), _login(c, name)
    client_id, tok = _connect(c, name)
    idle_client, idle = _connect(c, name)
    _expire(name)
    pending = _register(c)
    code = _code(_authorize(c, pending, name))
    assert c.delete("/me/sessions", headers=mine).json() == {"closed": 3}
    assert [r["current"] for r in _sessions(c, mine)] == [True]
    assert c.get("/me", headers=other).status_code == 401
    assert _refresh(c, client_id, tok).status_code == 400
    assert _refresh(c, idle_client, idle).status_code == 400
    assert _exchange(c, pending, code).status_code == 400


def test_close_the_others_from_a_connection_keeps_that_connection(env):
    c, _ = env
    name = _user(c)
    other = _login(c, name)
    client_id, tok = _connect(c, name)
    mine = _bearer(tok["access_token"])
    assert c.delete("/me/sessions", headers=mine).json() == {"closed": 1}
    assert c.get("/me", headers=other).status_code == 401
    assert _refresh(c, client_id, tok).status_code == 200


def test_password_change_also_ends_a_connection_with_no_linked_session(env):
    """Connections from before migration 005 carry no session hash to be checked against."""
    c, _ = env
    name = _user(c)
    client_id, tok = _connect(c, name)
    asyncio.run(_exec("UPDATE oauth_refresh_tokens SET session_token_hash = NULL WHERE user_name = $1", name))
    mine = _login(c, name)
    assert any(r["origin"] == "mcp" for r in _sessions(c, mine))
    body = {"current_password": PASSWORD, "password": PASSWORD + "-new"}
    assert c.post(f"/users/{name}/password", json=body, headers=mine).status_code == 204
    assert _refresh(c, client_id, tok).status_code == 400


def test_an_admin_changing_their_own_password_has_the_current_one_checked(env):
    c, _ = env
    name = _user(c, level="admin")
    mine = _login(c, name)
    body = {"current_password": "not-the-password", "password": PASSWORD + "-new"}
    assert c.post(f"/users/{name}/password", json=body, headers=mine).status_code == 403
    assert c.get("/me", headers=mine).status_code == 200


def test_the_master_user(env):
    c, master = env
    mine = _login(c, master, origin="portal")
    me = c.get("/me", headers=mine).json()
    assert me == {
        "name": master,
        "email": None,
        "access_level": "admin",
        "groups": [],
        "created_at": None,
        "master": True,
    }
    assert c.patch("/me", json={"email": "a@example.com"}, headers=mine).status_code == 403
    other = _login(c, master)
    client_id, tok = _connect(c, master)
    rows = _sessions(c, mine)
    assert [r["origin"] for r in rows] == ["portal", "mcp", None]
    assert c.delete(f"/me/sessions/{rows[2]['id']}", headers=mine).status_code == 204
    assert c.get("/me", headers=other).status_code == 401
    assert c.delete("/me/sessions", headers=mine).json() == {"closed": 1}
    assert _refresh(c, client_id, tok).status_code == 400
    assert c.get("/me", headers=mine).status_code == 200


async def _origin_values():
    conn = await asyncpg.connect(dsn=get_settings().database_url, timeout=8)
    try:
        return await conn.execute(
            "UPDATE cerebro_auth.api_tokens SET origin = 'web' WHERE id = (SELECT id FROM cerebro_auth.api_tokens LIMIT 1)"
        )
    finally:
        await conn.close()


def test_origin_is_constrained(env):
    c, _ = env
    _login(c, _user(c))
    try:
        asyncio.run(_origin_values())
    except asyncpg.CheckViolationError:
        return
    raise AssertionError("an unknown origin was accepted")
