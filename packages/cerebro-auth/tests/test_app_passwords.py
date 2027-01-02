"""App passwords (CalDAV): made and revoked under /me, stored hashed, good for nothing else."""

from __future__ import annotations

import asyncio
import uuid

from .test_account import _bearer, _connect, _login, _root, _user
from .test_oauth import PASSWORD, _fetch, env  # noqa: F401 - `env` is a fixture


def _rows(query, *args):
    return asyncio.run(_fetch(query, *args))


def _create(c, headers, **body):
    return c.post("/me/app-passwords", headers=headers, json={"name": "Phone", **body})


def _live(c, headers):
    return c.get("/me/app-passwords", headers=headers).json()["items"]


def _works(name, password):
    """What cerebro-calendar asks on every request."""
    from cerebro_auth.account import hash_app_password

    return bool(_rows("SELECT * FROM cerebro_auth.app_password_check($1, $2)", name, hash_app_password(password)))


def test_create_list_and_revoke(env):  # noqa: F811
    c = env[0]
    name = _user(c)
    session = _login(c, name)
    made = _create(c, session, include_dates=False)
    assert made.status_code == 201, made.text
    body = made.json()
    assert len(body["password"].replace("-", "")) == 24 and body["username"] == name and not body["include_dates"]

    listed = c.get("/me/app-passwords", headers=session).json()
    assert listed["username"] == name and [i["name"] for i in listed["items"]] == ["Phone"]
    assert body["password"] not in str(listed) and listed["items"][0]["last_used_at"] is None
    stored = _rows("SELECT password_hash FROM cerebro_auth.app_passwords WHERE id = $1", uuid.UUID(body["id"]))
    assert body["password"].replace("-", "") not in stored[0]["password_hash"]

    assert _works(name, body["password"]) and _works(name, body["password"].replace("-", "").upper())
    assert _live(c, session)[0]["last_used_at"] is not None
    assert not _works(name, "wrong") and not _works(_user(c), body["password"])

    assert c.delete(f"/me/app-passwords/{body['id']}", headers=session).status_code == 204
    assert not _works(name, body["password"]) and _live(c, session) == []
    assert c.delete(f"/me/app-passwords/{body['id']}", headers=session).status_code == 404


def test_it_opens_nothing_else(env):  # noqa: F811
    c = env[0]
    name = _user(c)
    password = _create(c, _login(c, name)).json()["password"]
    assert c.get("/me", headers=_bearer(password)).status_code == 401
    assert c.post("/login/password", json={"name": name, "password": password}).status_code == 401
    assert c.post("/login", json={"token": password}).status_code == 401


def test_only_the_owner_with_a_session(env):  # noqa: F811
    c = env[0]
    name, other = _user(c), _user(c, level="admin")
    session = _login(c, name)
    made = _create(c, session).json()
    # Not even an administrator reaches another person's.
    assert _live(c, _login(c, other)) == []
    assert c.delete(f"/me/app-passwords/{made['id']}", headers=_login(c, other)).status_code == 404
    assert _create(c, _root()).status_code == 403
    assert c.get("/me/app-passwords", headers=_root()).status_code == 403

    token = c.post("/tokens", headers=_root(), json={"name": f"t-{name}", "user": name, "scopes": ["read", "write"]})
    assert token.status_code == 201, token.text
    api_token = _bearer(token.json()["token"])
    assert c.get("/me/app-passwords", headers=api_token).status_code == 200
    assert _create(c, api_token).status_code == 403
    assert c.delete(f"/me/app-passwords/{made['id']}", headers=api_token).status_code == 403

    _, tokens = _connect(c, name)  # an MCP connector's session
    assert _create(c, _bearer(tokens["access_token"])).status_code == 403
    assert _create(c, session, name="   ").status_code == 422


def test_password_change_and_deactivation_revoke_them(env):  # noqa: F811
    c = env[0]
    name = _user(c)
    first = _create(c, _login(c, name)).json()["password"]
    assert c.post(f"/users/{name}/password", headers=_root(), json={"password": PASSWORD}).status_code == 204
    assert not _works(name, first) and _live(c, _login(c, name)) == []

    second = _create(c, _login(c, name)).json()["password"]
    assert c.patch(f"/users/{name}", headers=_root(), json={"active": False}).status_code == 200
    assert not _works(name, second)
    assert c.patch(f"/users/{name}", headers=_root(), json={"active": True}).status_code == 200
    assert not _works(name, second) and _live(c, _login(c, name)) == []


def test_there_is_a_limit(env):  # noqa: F811
    c = env[0]
    session = _login(c, _user(c))
    for number in range(30):
        assert _create(c, session, name=f"d{number}").status_code == 201
    assert _create(c, session).status_code == 409


def test_the_master_user_has_none(env):  # noqa: F811
    c, master = env
    signed = c.post("/login/password", json={"name": master, "password": PASSWORD})
    assert signed.status_code == 200, signed.text
    headers = _bearer(signed.json()["token"])
    assert c.get("/me/app-passwords", headers=headers).status_code == 403
    assert _create(c, headers).status_code == 403
