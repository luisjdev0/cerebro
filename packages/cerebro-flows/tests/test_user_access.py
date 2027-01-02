"""What a `user`-level account reaches: its own flows and runs (a password session names no
modules), plus reading the categories a group of theirs names one by one."""

from __future__ import annotations

import asyncio
import uuid

import asyncpg
import pytest

from cerebro_flows.config import get_settings

from .cerebro_auth_helpers import (
    add_user_to_group,
    insert_group,
    insert_token,
    insert_user,
    set_group_scopes,
)
from .test_flows import (  # noqa: F401 - `client`/`auth_headers` are fixtures
    MINIMAL_FLOW,
    _make_category,
    _make_flow,
    auth_headers,
    client,
)
from .test_schema import INC_22  # stays in progress after start, unlike MINIMAL_FLOW


def _sql(query: str, *args):
    async def run():
        conn = await asyncpg.connect(dsn=get_settings().database_url, timeout=8)
        try:
            return await conn.execute(query, *args)
        finally:
            await conn.close()

    return asyncio.run(run())


def _person(*, modules=None, categories=None) -> tuple[dict[str, str], uuid.UUID]:
    """By default a token shaped like a password session: no modules, no scopes."""
    dsn = get_settings().database_url

    async def setup():
        user_id = await insert_user(dsn, access_level="user")
        token = await insert_token(
            dsn,
            name=f"person-{uuid.uuid4().hex[:8]}",
            user_id=user_id,
            allowed_modules=modules,
            module_scopes={"flows": {"categories": categories}} if categories is not None else None,
        )
        return {"Authorization": f"Bearer {token}"}, user_id

    return asyncio.run(setup())


def _grant(user_id: uuid.UUID, categories: list[str] | None, modules=("flows",)) -> uuid.UUID:
    dsn = get_settings().database_url

    async def setup():
        group_id = await insert_group(dsn)
        await add_user_to_group(dsn, user_id, group_id)
        await set_group_scopes(
            dsn,
            group_id,
            allowed_modules=list(modules),
            module_scopes={"flows": {"categories": categories}} if categories is not None else None,
        )
        return group_id

    return asyncio.run(setup())


def _start(client, headers, code: str) -> str:
    resp = client.post(f"/flows/{code}/start", headers=headers)
    assert resp.status_code == 200, resp.text
    return resp.json()["run_id"]


READS = ["/flows/{code}", "/flows/{code}/diagram", "/flows/{code}/references", "/flows/{code}/versions",
         "/runs/{run}", "/runs/{run}/events"]
WRITES = [
    ("PATCH", "/flows/{code}", {"yaml_content": MINIMAL_FLOW}),
    ("DELETE", "/flows/{code}", None),
    ("POST", "/flows/{code}/start", None),
    ("POST", "/runs/{run}/next", {}),
    ("POST", "/runs/{run}/approve-checkpoint", None),
    ("POST", "/runs/{run}/reject-checkpoint", {"reason": "no"}),
    ("POST", "/runs/{run}/abort", {}),
]


def _codes(client, headers, path: str) -> set[str]:
    resp = client.get(path, headers=headers, params={"limit": 100})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    items = body["items"] if isinstance(body, dict) else body
    return {i.get("code") or i.get("flow_code") for i in items}


def test_session_like_token_runs_its_own_flow(client, auth_headers):
    category = _make_category(client, auth_headers)
    me, _ = _person()
    code = _make_flow(client, me, category, yaml_content=INC_22)["code"]
    run = _start(client, me, code)
    assert _codes(client, me, "/flows") == {code}
    assert _codes(client, me, "/runs") == {code}
    for path in READS:
        assert client.get(path.format(code=code, run=run), headers=me).status_code == 200, path
    assert client.post(f"/runs/{run}/abort", json={}, headers=me).status_code == 200


@pytest.mark.parametrize("group", [None, "whole module", "empty list", "other module"])
def test_others_flows_stay_invisible(client, auth_headers, group):
    category = _make_category(client, auth_headers)
    owner, _ = _person()
    me, my_id = _person()
    if group == "whole module":
        _grant(my_id, None)
    elif group == "empty list":
        _grant(my_id, [])
    elif group == "other module":
        _grant(my_id, [category], modules=("docs",))
    code = _make_flow(client, owner, category, yaml_content=INC_22)["code"]
    run = _start(client, owner, code)

    for path in READS:
        assert client.get(path.format(code=code, run=run), headers=me).status_code == 404, path
    for method, path, body in WRITES:
        resp = client.request(method, path.format(code=code, run=run), headers=me, json=body)
        assert resp.status_code == 404, (path, resp.text)
    for path in ("/flows", f"/flows?category={category}", "/flows/browse", "/runs", "/runs?awaiting=true"):
        assert _codes(client, me, path) == set(), path
    stats = client.get("/stats", headers=me).json()
    assert (stats["flows"], stats["runs"]) == (0, 0)
    assert client.get("/size", headers=me).json()["totals"]["flows"] == 0
    assert client.get("/activity", headers=me).json() == {"days": [], "years": []}


def test_named_category_grants_reading_only(client, auth_headers):
    shared, private = _make_category(client, auth_headers), _make_category(client, auth_headers)
    owner, _ = _person()
    me, my_id = _person()
    group_id = _grant(my_id, [shared])
    code = _make_flow(client, owner, shared, yaml_content=INC_22)["code"]
    other = _make_flow(client, owner, private, yaml_content=INC_22)["code"]
    run = _start(client, owner, code)
    _start(client, owner, other)

    for path in READS:
        assert client.get(path.format(code=code, run=run), headers=me).status_code == 200, path
    assert client.get(f"/flows/{other}", headers=me).status_code == 404
    for path in ("/flows", "/flows/browse", "/runs"):
        assert _codes(client, me, path) == {code}, path
    stats = client.get("/stats", headers=me).json()
    assert (stats["flows"], stats["runs"]) == (1, 1)
    assert [c["category"] for c in client.get("/size", headers=me).json()["categories"]] == [shared]
    assert sum(d["created"] for d in client.get("/activity", headers=me).json()["days"]) == 1

    for method, path, body in WRITES:
        resp = client.request(method, path.format(code=code, run=run), headers=me, json=body)
        assert resp.status_code == 403, (path, resp.text)
    state = client.get(f"/runs/{run}", headers=owner).json()
    assert state["status"] == "in_progress"

    mine = _make_flow(client, me, shared, yaml_content=INC_22)["code"]
    _start(client, me, mine)

    _sql("DELETE FROM cerebro_auth.user_groups WHERE group_id = $1", group_id)
    assert client.get(f"/flows/{code}", headers=me).status_code == 404
    assert client.get(f"/runs/{run}", headers=me).status_code == 404
    assert _codes(client, me, "/flows") == {mine}


@pytest.mark.parametrize("narrow", [{"modules": ["docs"]}, {"categories": []}], ids=["modules", "categories"])
def test_narrowed_token_gains_nothing_beyond_itself(client, auth_headers, narrow):
    shared = _make_category(client, auth_headers)
    owner, _ = _person()
    me, my_id = _person(**narrow)
    _grant(my_id, [shared])
    code = _make_flow(client, owner, shared, yaml_content=INC_22)["code"]
    assert client.get(f"/flows/{code}", headers=me).status_code == (403 if "modules" in narrow else 404)


def test_service_token_without_modules_cannot_exist(client):
    async def create():
        await insert_token(
            get_settings().database_url, name=f"svc-{uuid.uuid4().hex[:8]}", access_level="user", allowed_modules=None
        )

    with pytest.raises(asyncpg.CheckViolationError):
        asyncio.run(create())


def test_an_admin_token_is_never_scoped(client):
    """A module subset or categories stored on an admin token do not limit it."""
    async def create():
        return await insert_token(
            get_settings().database_url,
            name=f"svc-{uuid.uuid4().hex[:8]}",
            access_level="admin",
            allowed_modules=["memory"],
            module_scopes={"flows": {"categories": ["none-such"]}},
        )

    token = asyncio.run(create())
    response = client.get("/categories", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200, response.text
