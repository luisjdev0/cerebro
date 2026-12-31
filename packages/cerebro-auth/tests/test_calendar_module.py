"""`calendar` is a module a group can be given, but no calendar: they are personal."""

from __future__ import annotations

from .test_auth import _unique, client, root_headers  # noqa: F401 - fixtures


def test_a_group_grants_the_module_and_never_calendars(client, root_headers):
    slug = _unique("team")
    assert client.post("/groups", json={"slug": slug, "name": slug}, headers=root_headers).status_code == 201

    def grant(**body):
        return client.post(f"/groups/{slug}/scopes", json={"allowed_modules": ["calendar"], **body}, headers=root_headers)

    refused = grant(module_scopes={"calendar": {"calendars": []}})
    assert refused.status_code == 422 and "personal" in refused.json()["detail"]
    assert grant().status_code == 200
