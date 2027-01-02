"""Category export and import of flows: round trip, codes, ownership and validation."""

from __future__ import annotations

import io
import json
import uuid
import zipfile

from .test_flows import (  # noqa: F401 - `client`/`auth_headers` are fixtures
    MINIMAL_FLOW,
    _make_category,
    _make_flow,
    auth_headers,
    client,
)
from .test_ownership import _user

OTHER_FLOW = MINIMAL_FLOW.replace("Flujo minimo de prueba", "Otro flujo")
CHANGED_FLOW = MINIMAL_FLOW.replace("type: task", "type: task\n    description: changed")


def _slug() -> str:
    return f"x-{uuid.uuid4().hex[:10]}"


def _code() -> str:
    return f"X{uuid.uuid4().hex[:10].upper()}"


def _export(client, headers, category: str) -> bytes:
    resp = client.get(f"/categories/{category}/export", headers=headers)
    assert resp.status_code == 200, resp.text
    return resp.content


def _import(client, headers, data: bytes, **params):
    return client.post(
        "/categories/import", params=params, content=data, headers={**headers, "Content-Type": "application/zip"}
    )


def _zip(flows: dict[str, str], *, slug: str, code: str) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as zf:
        items = []
        for number, (identifier, text) in enumerate(flows.items()):
            zf.writestr(f"flows/{number}.yaml", text)
            items.append({"identifier": identifier, "title": identifier, "file": f"flows/{number}.yaml"})
        zf.writestr(
            "category.json",
            json.dumps(
                {
                    "format": "cerebro-category",
                    "version": 1,
                    "kind": "flows",
                    "category": {"slug": slug, "code": code, "name": "Imported"},
                    "items": items,
                }
            ),
        )
    return out.getvalue()


def _category(client, headers) -> tuple[str, str]:
    code = _code()
    return _make_category(client, headers, code=code), code


def test_round_trip_into_a_new_category_renumbers_the_prefix(client, auth_headers):
    source, code = _category(client, auth_headers)
    _make_flow(client, auth_headers, source, code=f"{code}-3")
    archived = _make_flow(client, auth_headers, source, code=f"{code}-4")
    assert client.post(f"/flows/{archived['code']}/archive", headers=auth_headers).status_code == 200
    data = _export(client, auth_headers, source)
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        assert set(zf.namelist()) == {"category.json", f"flows/{code}-3.yaml"}
        assert zf.read(f"flows/{code}-3.yaml").decode() == MINIMAL_FLOW

    # The exported code is taken here: the preview says so, and another one is chosen.
    target, other = _slug(), _code()
    preview = _import(client, auth_headers, data, slug=target, dry_run=True).json()
    assert preview["category"]["problem"] and preview["items"] == []
    assert _import(client, auth_headers, data, slug=target).status_code == 409

    preview = _import(client, auth_headers, data, slug=target, code=other.lower(), dry_run=True).json()
    assert [(i["code"], i["action"]) for i in preview["items"]] == [(f"{other}-3", "create")]
    assert client.get(f"/flows/{other}-3", headers=auth_headers).status_code == 404

    done = _import(client, auth_headers, data, slug=target, code=other)
    assert done.status_code == 200, done.text
    assert done.json()["create"] == 1
    assert client.get(f"/flows/{other}-3", headers=auth_headers).json()["yaml_content"] == MINIMAL_FLOW


def test_skip_replace_and_conflicts(client, auth_headers):
    category, code = _category(client, auth_headers)
    _, elsewhere_code = _category(client, auth_headers)
    _make_flow(client, auth_headers, category, code=f"{code}-1")
    data = _zip(
        {
            f"{code}-1": CHANGED_FLOW,
            f"{code}-2": MINIMAL_FLOW,
            f"{elsewhere_code}-1": MINIMAL_FLOW,
            f"{code}-5": "metadata: {name: broken}",
            f"{code}-6": "a: &x [1]\nb: *x",
        },
        slug=category,
        code=code,
    )
    skipped = _import(client, auth_headers, data).json()
    assert [i["action"] for i in skipped["items"]] == ["skip", "create", "reject", "reject", "reject"]
    assert client.get(f"/flows/{code}-1", headers=auth_headers).json()["current_version"] == 1

    replaced = _import(client, auth_headers, data, existing="replace").json()
    assert replaced["items"][0]["action"] == "replace"
    flow = client.get(f"/flows/{code}-1", headers=auth_headers).json()
    assert (flow["current_version"], flow["yaml_content"]) == (2, CHANGED_FLOW)


def test_a_code_taken_in_another_category_is_a_conflict(client, auth_headers):
    first, code = _category(client, auth_headers)
    _make_flow(client, auth_headers, first, code=f"{code}-1")
    second, second_code = _category(client, auth_headers)
    data = _zip({f"{code}-1": MINIMAL_FLOW}, slug=second, code=code)
    assert _import(client, auth_headers, data).json()["items"][0]["code"] == f"{second_code}-1"
    # A code that does not carry the file's prefix keeps itself, and is taken.
    data = _zip({f"{code}-1": MINIMAL_FLOW}, slug=second, code="NOPE")
    item = _import(client, auth_headers, data).json()["items"][0]
    assert item["action"] == "reject" and "another category" in item["reason"]


def test_ownership_limits_export_and_replacement(client, auth_headers):
    category, code = _category(client, auth_headers)
    owner, intruder = _user(), _user()
    _make_flow(client, owner, category, code=f"{code}-1", yaml_content=OTHER_FLOW)

    assert client.get(f"/categories/{category}/export", headers=intruder).status_code == 404
    data = _zip({f"{code}-1": CHANGED_FLOW, f"{code}-2": MINIMAL_FLOW}, slug=category, code=code)
    for existing in ("skip", "replace"):
        resp = _import(client, intruder, data, existing=existing, dry_run=True)
        item = resp.json()["items"][0]
        assert (item["action"], item["existing_title"]) == ("reject", None)
        assert "Otro" not in resp.text
    assert _import(client, intruder, data, existing="replace").json()["create"] == 1
    assert client.get(f"/flows/{code}-1", headers=owner).json()["current_version"] == 1
    # The intruder's export holds their own flow only.
    with zipfile.ZipFile(io.BytesIO(_export(client, intruder, category))) as zf:
        assert set(zf.namelist()) == {"category.json", f"flows/{code}-2.yaml"}


def test_a_documents_export_is_refused(client, auth_headers):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as zf:
        zf.writestr("category.json", json.dumps({"format": "cerebro-category", "version": 1, "kind": "documents"}))
    assert _import(client, auth_headers, out.getvalue(), dry_run=True).status_code == 422
