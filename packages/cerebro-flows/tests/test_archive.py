"""Archived flows and flow categories leave listings and cannot be edited or started; runs in
progress go on; only the creator or an admin archives a category."""

from __future__ import annotations

from .test_category_creator import _group, _person as _member
from .test_flows import MINIMAL_FLOW, _make_category, _make_flow, auth_headers, client  # noqa: F401 - fixtures
from .test_schema import INC_22
from .test_user_access import _person, _start


def _codes(client, headers, path: str, **params) -> set[str]:
    body = client.get(path, headers=headers, params={"limit": 100, **params}).json()
    return {f["code"] for f in (body["items"] if isinstance(body, dict) else body)}


def _runs(client, headers, **params) -> set[str]:
    return {r["run_id"] for r in client.get("/runs", headers=headers, params={"limit": 100, **params}).json()["items"]}


def test_archived_flow(client, auth_headers):
    category = _make_category(client, auth_headers)
    code = _make_flow(client, auth_headers, category, yaml_content=INC_22)["code"]
    going = _start(client, auth_headers, code)
    ended = _start(client, auth_headers, code)
    assert client.post(f"/runs/{ended}/abort", json={}, headers=auth_headers).status_code == 200

    archived = client.post(f"/flows/{code}/archive", headers=auth_headers)
    assert archived.status_code == 200 and archived.json()["status"] == "archived"
    for path in ("/flows", "/flows/browse"):
        assert code not in _codes(client, auth_headers, path)
        # Naming the category does not bring back a flow archived on its own.
        assert code not in _codes(client, auth_headers, path, category=category)
        assert code in _codes(client, auth_headers, path, include_archived=True, category=category)
    assert code in _codes(client, auth_headers, "/flows/browse", status="archived", category=category)
    assert client.get(f"/flows/{code}", headers=auth_headers).status_code == 200
    assert going in _runs(client, auth_headers)
    assert ended not in _runs(client, auth_headers)
    assert ended in _runs(client, auth_headers, flow=code)

    for response in (
        client.post(f"/flows/{code}/start", headers=auth_headers),
        client.patch(f"/flows/{code}", json={"yaml_content": MINIMAL_FLOW}, headers=auth_headers),
    ):
        assert response.status_code == 409 and "archived" in response.json()["detail"], response.text
    assert client.post(f"/runs/{going}/abort", json={}, headers=auth_headers).status_code == 200

    assert client.post(f"/flows/{code}/unarchive", headers=auth_headers).json()["status"] == "active"
    assert code in _codes(client, auth_headers, "/flows", category=category)
    assert code not in _codes(client, auth_headers, "/flows/browse", status="archived")


def test_archived_category(client, auth_headers):
    category = _make_category(client, auth_headers)
    code = _make_flow(client, auth_headers, category, yaml_content=INC_22)["code"]
    going = _start(client, auth_headers, code)
    assert client.post(f"/categories/{category}/archive", headers=auth_headers).json()["archived_at"]

    def slugs(**params):
        return {c["slug"] for c in client.get("/categories", headers=auth_headers, params=params).json()}

    assert category not in slugs()
    assert category in slugs(include_archived=True)
    assert code not in _codes(client, auth_headers, "/flows")
    assert code in _codes(client, auth_headers, "/flows", category=category)
    assert code not in _codes(client, auth_headers, "/flows/browse", status="archived")
    stats = client.get("/stats", headers=auth_headers).json()
    assert category not in {row["slug"] for row in stats["flows_by_category"]}

    refused = [
        client.post("/flows", json={"category": category, "yaml_content": MINIMAL_FLOW}, headers=auth_headers),
        client.patch(f"/flows/{code}", json={"yaml_content": MINIMAL_FLOW}, headers=auth_headers),
        client.post(f"/flows/{code}/start", headers=auth_headers),
        client.post(f"/flows/{code}/archive", headers=auth_headers),
    ]
    for response in refused:
        assert response.status_code == 409 and "archived" in response.json()["detail"], response.text
    assert client.post(f"/runs/{going}/abort", json={}, headers=auth_headers).status_code == 200
    assert client.post(f"/categories/{category}/unarchive", headers=auth_headers).json()["archived_at"] is None


def test_who_may_archive(client, auth_headers):
    creator, _ = _person()
    other, _ = _person()
    category = _make_category(client, creator)
    code = _make_flow(client, creator, category, yaml_content=INC_22)["code"]
    assert client.post(f"/categories/{category}/archive", headers=other).status_code == 403
    # Someone else's flow is as good as missing.
    assert client.post(f"/flows/{code}/archive", headers=other).status_code == 404
    assert client.post(f"/flows/{code}/archive", headers=creator).status_code == 200
    assert client.post(f"/categories/{category}/archive", headers=creator).status_code == 200


def test_a_group_owner_writes_a_flow_but_does_not_archive_it(client, auth_headers):
    group = _group()
    creator = _member("user", group=group)
    mate = _member("owner", group=group)
    category = _make_category(client, creator)
    code = _make_flow(client, creator, category, yaml_content=INC_22)["code"]
    for action in ("archive", "unarchive"):
        assert client.post(f"/flows/{code}/{action}", headers=mate).status_code == 403
    assert client.post(f"/flows/{code}/archive", headers=_member("admin")).status_code == 200
    assert client.post(f"/flows/{code}/unarchive", headers=creator).status_code == 200
