"""Ownership gate on flow definitions, their runs and aggregates: a flow or run the caller
does not own must behave exactly like one that does not exist."""

from __future__ import annotations

import asyncio
import uuid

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
from .test_schema import INC_22


def _user(*, categories: list[str] | None = None) -> dict[str, str]:
    dsn = get_settings().database_url

    async def setup() -> str:
        user_id = await insert_user(dsn, access_level="user")
        return await insert_token(
            dsn,
            name=f"own-{uuid.uuid4().hex[:8]}",
            user_id=user_id,
            allowed_modules=["flows"],
            module_scopes={"flows": {"categories": categories}} if categories is not None else None,
        )

    return {"Authorization": f"Bearer {asyncio.run(setup())}"}


def _same_as_missing(client, headers, method, path, foreign_id, missing_id, **kwargs):
    foreign = client.request(method, path.format(id=foreign_id), headers=headers, **kwargs)
    missing = client.request(method, path.format(id=missing_id), headers=headers, **kwargs)
    assert foreign.status_code == 404, foreign.text
    assert (foreign.status_code, foreign.text.replace(foreign_id, "ID")) == (
        missing.status_code,
        missing.text.replace(missing_id, "ID"),
    )


FLOW_ROUTES = {
    "get": ("GET", "/flows/{id}", {}),
    "diagram": ("GET", "/flows/{id}/diagram", {}),
    "references": ("GET", "/flows/{id}/references", {}),
    "versions": ("GET", "/flows/{id}/versions", {}),
    "update": ("PATCH", "/flows/{id}", {"json": {"yaml_content": MINIMAL_FLOW}}),
    "delete": ("DELETE", "/flows/{id}", {}),
    "start": ("POST", "/flows/{id}/start", {}),
}

RUN_ROUTES = {
    "state": ("GET", "/runs/{id}", {}),
    "events": ("GET", "/runs/{id}/events", {}),
    "next": ("POST", "/runs/{id}/next", {"json": {}}),
    "approve": ("POST", "/runs/{id}/approve-checkpoint", {}),
    "reject": ("POST", "/runs/{id}/reject-checkpoint", {"json": {"reason": "no"}}),
    "abort": ("POST", "/runs/{id}/abort", {"json": {}}),
}

RESTRICTED = pytest.mark.parametrize("restricted", [False, True], ids=["all-categories", "other-category"])


def _setup(client, auth_headers, restricted, yaml_content=MINIMAL_FLOW):
    category = _make_category(client, auth_headers)
    owner = _user()
    intruder = _user(categories=[_make_category(client, auth_headers)] if restricted else None)
    return owner, intruder, _make_flow(client, owner, category, yaml_content=yaml_content)["code"]


@pytest.mark.parametrize("name", list(FLOW_ROUTES))
@RESTRICTED
def test_foreign_flow_is_indistinguishable_from_missing(client, auth_headers, name, restricted):
    owner, intruder, code = _setup(client, auth_headers, restricted)
    method, path, kwargs = FLOW_ROUTES[name]
    _same_as_missing(client, intruder, method, path, code, f"NOPE-{uuid.uuid4().hex[:8]}", **kwargs)
    assert client.get(f"/flows/{code}", headers=owner).json()["current_version"] == 1


@pytest.mark.parametrize("name", list(RUN_ROUTES))
@RESTRICTED
def test_foreign_run_is_indistinguishable_from_missing(client, auth_headers, name, restricted):
    # A multi-step flow, so the run is still in progress afterwards.
    owner, intruder, code = _setup(client, auth_headers, restricted, yaml_content=INC_22)
    run_id = client.post(f"/flows/{code}/start", headers=owner).json()["run_id"]
    method, path, kwargs = RUN_ROUTES[name]
    _same_as_missing(client, intruder, method, path, run_id, str(uuid.uuid4()), **kwargs)
    assert client.get(f"/runs/{run_id}", headers=owner).json()["status"] == "in_progress"


def test_owner_group_and_root_keep_access(client, auth_headers):
    dsn = get_settings().database_url
    category = _make_category(client, auth_headers)

    async def setup() -> tuple[str, str]:
        group_id = await insert_group(dsn)
        await set_group_scopes(dsn, group_id, allowed_modules=["flows"])
        tokens = []
        for level, modules in (("user", ["flows"]), ("owner", None)):
            user_id = await insert_user(dsn, access_level=level)
            await add_user_to_group(dsn, user_id, group_id)
            name = f"own-{uuid.uuid4().hex[:8]}"
            tokens.append(await insert_token(dsn, name=name, user_id=user_id, allowed_modules=modules))
        return tokens[0], tokens[1]

    author, lead = ({"Authorization": f"Bearer {t}"} for t in asyncio.run(setup()))
    code = _make_flow(client, author, category, yaml_content=INC_22)["code"]
    for headers in (author, lead, auth_headers):
        assert client.get(f"/flows/{code}", headers=headers).status_code == 200
        run_id = client.post(f"/flows/{code}/start", headers=author).json()["run_id"]
        assert client.get(f"/runs/{run_id}", headers=headers).status_code == 200
        assert client.post(f"/runs/{run_id}/abort", json={}, headers=headers).status_code == 200


def test_stats_counts_only_visible_flows_and_runs(client, auth_headers):
    category = _make_category(client, auth_headers)
    owner = _user(categories=[category])
    other = _user(categories=[category])
    unrestricted = _user()
    code = _make_flow(client, owner, category)["code"]
    assert client.post(f"/flows/{code}/start", headers=owner).status_code == 200

    def counts(headers):
        stats = client.get("/stats", headers=headers).json()
        return stats["flows"], stats["runs"]

    assert counts(owner) == (1, 1)
    assert counts(other) == (0, 0)
    assert counts(unrestricted) == (0, 0)
    assert counts(auth_headers)[0] >= 1
