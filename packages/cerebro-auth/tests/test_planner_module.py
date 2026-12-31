"""`planner` as a module a group or a token can be given, with project slugs as its scope."""

from __future__ import annotations

from .test_auth import _run_sql_statements, _unique, client, root_headers  # noqa: F401 - fixtures


def test_a_group_and_a_token_can_be_given_the_planner(client, root_headers):
    slug = _unique("team")
    assert client.post("/groups", json={"slug": slug, "name": slug}, headers=root_headers).status_code == 201
    granted = client.post(f"/groups/{slug}/scopes", json={"allowed_modules": ["planner"]}, headers=root_headers)
    assert granted.status_code == 200, granted.text
    token = client.post(
        "/tokens",
        json={"name": _unique("svc"), "scopes": ["read"], "access_level": "owner", "allowed_modules": ["planner"],
              "module_scopes": {"planner": {"projects": ["web"]}}},
        headers=root_headers,
    )
    assert token.status_code == 201, token.text


def test_a_group_cannot_be_granted_a_project_that_does_not_exist(client, root_headers):
    _run_sql_statements(
        "CREATE SCHEMA IF NOT EXISTS cerebro_planner",
        "CREATE TABLE IF NOT EXISTS cerebro_planner.projects (slug TEXT)",
        "INSERT INTO cerebro_planner.projects (slug) VALUES ('real-project')",
    )
    slug = _unique("team")
    assert client.post("/groups", json={"slug": slug, "name": slug}, headers=root_headers).status_code == 201

    def grant(*projects):
        body = {"allowed_modules": ["planner"], "module_scopes": {"planner": {"projects": list(projects)}}}
        return client.post(f"/groups/{slug}/scopes", json=body, headers=root_headers)

    refused = grant("real-project", "ghost")
    assert refused.status_code == 422 and "planner:ghost" in refused.text
    assert grant("real-project").status_code == 200
