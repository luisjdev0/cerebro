"""Limits on submitted YAML and escaping of flow text in the diagram."""

from __future__ import annotations

import asyncio
import json
import time

import asyncpg
import pytest

from cerebro_flows.config import get_settings
from cerebro_flows.diagram import flow_to_mermaid
from cerebro_flows.schema import InvalidFlowSchemaError, validate_flow_yaml

from .test_flows import MINIMAL_FLOW, _make_category, _make_flow, auth_headers, client  # noqa: F401

ANCHORED = MINIMAL_FLOW.replace("name: Flujo minimo de prueba", "name: &n Flujo\n  description: *n")
LONE_ANCHOR = MINIMAL_FLOW.replace("type: task", "type: &t task")
TOO_BIG = MINIMAL_FLOW + "#" + "x" * (256 * 1024)
TOO_DEEP = "a: " + "[" * 100_000


@pytest.mark.parametrize(
    "yaml_content,reason",
    [(ANCHORED, "anchors"), (LONE_ANCHOR, "anchors"), (TOO_BIG, "256 KB"), (TOO_DEEP, "nested")],
    ids=["alias", "anchor", "size", "depth"],
)
def test_validate_create_and_update_reject(client, auth_headers, yaml_content, reason):
    category = _make_category(client, auth_headers)
    code = _make_flow(client, auth_headers, category)["code"]
    start = time.perf_counter()
    for method, url, body in (
        ("post", "/flows/validate", {"yaml_content": yaml_content}),
        ("post", "/flows", {"category": category, "yaml_content": yaml_content}),
        ("patch", f"/flows/{code}", {"yaml_content": yaml_content}),
    ):
        r = client.request(method, url, headers=auth_headers, json=body)
        assert r.status_code == 422 and reason in r.json()["detail"], (url, r.text[:300])
    assert time.perf_counter() - start < 10


def test_an_impossible_date_is_a_validation_error(client, auth_headers):
    r = client.post("/flows/validate", headers=auth_headers, json={"yaml_content": "a: 2026-13-45"})
    assert r.status_code == 422, r.text


def test_a_stored_flow_with_aliases_stays_readable_and_runnable(client, auth_headers):
    category = _make_category(client, auth_headers)
    code = _make_flow(client, auth_headers, category)["code"]

    async def store() -> None:
        conn = await asyncpg.connect(dsn=get_settings().database_url)
        try:
            await conn.execute(
                "UPDATE cerebro_flows.flow_definition_versions v SET yaml_content = $2 "
                "FROM cerebro_flows.flow_definitions f WHERE v.definition_id = f.id AND f.code = $1",
                code, ANCHORED,
            )
        finally:
            await conn.close()

    asyncio.run(store())
    for url in (f"/flows/{code}", f"/flows/{code}/diagram?format=mermaid"):
        assert client.get(url, headers=auth_headers).status_code == 200


def test_flow_text_cannot_become_markup_or_a_directive_in_the_diagram():
    hostile = "<img src=x> `**md**` %%{init: {}}%% #quot;\r x"
    flow = {
        "metadata": {"name": "n", "category": "c"},
        "entry": hostile,
        "tools": [hostile],
        "procedure": [
            {"id": hostile, "type": "decision", "description": hostile, "branches": {hostile: "end"}},
            {"id": "work", "type": "delegate", "delegate": {"agent_type": "a", "parallel_group": hostile}, "next": "end"},
            {"id": "end", "type": "task", "terminal": True},
        ],
    }
    diagram = flow_to_mermaid(validate_flow_yaml(json.dumps(flow)))
    text = diagram.replace("<br/>", "").replace("<b>", "").replace("</b>", "").replace("-->", "").replace(".->", "")
    for forbidden in ("<", ">", "`", "%%", "\r", " #quot;"):
        assert forbidden not in text, forbidden
    assert "#60;img src=x#62;" in diagram and "#35;quot;" in diagram


def test_labels_mentioning_style_keep_their_entities():
    flow = {
        "metadata": {"name": "n", "category": "c"},
        "entry": "a",
        "procedure": [{"id": "a", "type": "task", "description": "style:<b>#1", "terminal": True}],
    }
    assert "style#58;#60;b#62;#35;1" in flow_to_mermaid(validate_flow_yaml(json.dumps(flow)))
