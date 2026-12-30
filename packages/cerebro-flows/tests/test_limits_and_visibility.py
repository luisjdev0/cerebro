"""Flow codes, who is told about a category, and response limits."""

from __future__ import annotations

import asyncio
import uuid

from cerebro_flows import api
from cerebro_flows.config import get_settings

from .test_category_creator import _person
from .test_flows import (  # noqa: F401 - `client`/`auth_headers` are fixtures
    MINIMAL_FLOW,
    _make_category,
    _make_flow,
    auth_headers,
    client,
)


def _code() -> str:
    return f"L{uuid.uuid4().hex[:8].upper()}"


def _save(client, headers, category: str, code: str | None = None, yaml_content: str = MINIMAL_FLOW):
    body = {"category": category, "yaml_content": yaml_content}
    if code is not None:
        body["code"] = code
    return client.post("/flows", json=body, headers=headers)


def _sql(query: str, *args):
    import asyncpg

    async def run():
        conn = await asyncpg.connect(get_settings().database_url)
        try:
            await conn.execute(query, *args)
        finally:
            await conn.close()

    asyncio.run(run())


def test_nobody_takes_the_codes_of_another_category(client, auth_headers):
    prefix, other = _code(), _code()
    mine = _make_category(client, auth_headers, code=prefix)
    theirs = _make_category(client, auth_headers, code=other)
    for code in (f"{prefix}-1", "free-code", f"{other}-{'9' * 5000}"[:40], f"{other}-x"):
        assert _save(client, auth_headers, theirs, code).status_code == 422, code
    assert _save(client, auth_headers, mine).json()["code"] == f"{prefix}-1"


def test_codes_saved_before_keep_working_and_are_skipped(client, auth_headers):
    prefix = _code()
    mine = _make_category(client, auth_headers, code=prefix)
    theirs = _make_category(client, auth_headers, code=_code())
    for legacy in (f"{prefix}-1", f"{prefix}-{'9' * 30}", f"old code {prefix}"):
        saved = _make_flow(client, auth_headers, theirs)
        _sql("UPDATE cerebro_flows.flow_definitions SET code = $1 WHERE code = $2", legacy, saved["code"])
        assert client.get(f"/flows/{legacy}", headers=auth_headers).status_code == 200
        updated = client.patch(f"/flows/{legacy}", json={"yaml_content": MINIMAL_FLOW}, headers=auth_headers)
        assert updated.status_code == 200, updated.text

    assert _save(client, auth_headers, mine).json()["code"] == f"{prefix}-2"
    assert _save(client, auth_headers, mine).json()["code"] == f"{prefix}-3"


def test_a_user_is_told_only_about_categories_they_have_a_part_in(client, auth_headers):
    others = _make_category(client, auth_headers)
    person = _person()
    mine = _make_category(client, person)

    def listed(headers):
        return {c["slug"] for c in client.get("/categories", headers=headers).json()}

    assert listed(person) == {mine}
    assert client.get("/stats", headers=person).json()["categories"] == 1
    _make_flow(client, person, others)
    assert listed(person) == {mine, others}
    assert {mine, others} <= listed(_person("admin"))


def test_text_and_full_responses_are_limited(client, auth_headers, monkeypatch):
    resp = client.post("/categories", json={"slug": "x" * 10, "code": _code(), "name": "n" * 501}, headers=auth_headers)
    assert resp.status_code == 422
    long_name = MINIMAL_FLOW.replace("Flujo minimo de prueba", "n" * 501)
    category = _make_category(client, auth_headers)
    assert _save(client, auth_headers, category, yaml_content=long_name).status_code == 422

    code = _make_flow(client, auth_headers, category)["code"]
    _make_flow(client, auth_headers, category)
    assert client.patch(f"/flows/{code}", json={"yaml_content": MINIMAL_FLOW}, headers=auth_headers).status_code == 200
    monkeypatch.setattr(api, "MAX_RESPONSE_CHARS", 10)

    for path, params in (("/flows", {"category": category}), (f"/flows/{code}/versions", {})):
        assert client.get(path, params=params, headers=auth_headers).status_code == 413
        summary = client.get(path, params={**params, "view": "summary"}, headers=auth_headers)
        assert summary.status_code == 200 and len(summary.json()) == 2
    one = client.get(f"/flows/{code}/versions", params={"version": 1}, headers=auth_headers)
    assert one.status_code == 200 and one.json()[0]["yaml_content"] == MINIMAL_FLOW
