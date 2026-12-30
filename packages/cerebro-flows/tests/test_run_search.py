"""`GET /runs?q=`: a case and accent insensitive substring of the flow code, flow name or run id,
under the same visibility rules as the rest of the listing."""

from __future__ import annotations

import uuid

from .test_flows import _make_category, _make_flow, auth_headers, client  # noqa: F401 - fixtures
from .test_ownership import _user

_FLOW = """
metadata:
  name: {name}
  category: test
entry: gate
procedure:
  - id: gate
    type: task
    checkpoint:
      required: true
      prompt: ok
      on_reject: gate
    next: done
  - id: done
    type: task
    terminal: true
"""


def _flow_with_run(client, headers, category: str, name: str) -> tuple[str, str]:
    code = _make_flow(client, headers, category, yaml_content=_FLOW.format(name=name))["code"]
    started = client.post(f"/flows/{code}/start", headers=headers)
    assert started.status_code == 200, started.text
    return code, started.json()["run_id"]


def _search(client, headers, q: str, **params):
    resp = client.get("/runs", params={"q": q, **params}, headers=headers)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    return [r["run_id"] for r in body["items"]], body["total"]


def test_matches_name_code_and_run_id_ignoring_case_and_accents(client, auth_headers):
    category = _make_category(client, auth_headers)
    mark = uuid.uuid4().hex[:8]
    accented = f"R\u00e9visi\u00f3n {mark}"
    code, run = _flow_with_run(client, auth_headers, category, accented)
    _, other = _flow_with_run(client, auth_headers, category, f"Otro {mark}")

    assert _search(client, auth_headers, f"REVISION {mark}") == ([run], 1)
    assert _search(client, auth_headers, f"r\u00c9visi\u00d3n {mark}") == ([run], 1)
    assert run in _search(client, auth_headers, code.lower(), limit=100)[0]
    assert _search(client, auth_headers, run[5:20].upper()) == ([run], 1)
    ids, total = _search(client, auth_headers, mark)
    assert total == 2 and set(ids) == {run, other}
    # LIKE wildcards are literal.
    assert _search(client, auth_headers, "%" + mark) == ([], 0)
    assert _search(client, auth_headers, f"Otro_{mark}") == ([], 0)


def test_total_counts_every_match_across_pages(client, auth_headers):
    category = _make_category(client, auth_headers)
    mark = uuid.uuid4().hex[:8]
    for i in range(3):
        _flow_with_run(client, auth_headers, category, f"Paged {mark} {i}")

    ids, total = _search(client, auth_headers, mark, limit=2)
    assert len(ids) == 2 and total == 3
    ids, total = _search(client, auth_headers, mark, limit=2, offset=2)
    assert len(ids) == 1 and total == 3
    ids, total = _search(client, auth_headers, mark, awaiting=True, limit=2)
    assert len(ids) == 2 and total == 3


def test_never_widens_what_the_caller_sees(client, auth_headers):
    category = _make_category(client, auth_headers)
    mark = uuid.uuid4().hex[:8]
    owner = _user()
    _, run = _flow_with_run(client, owner, category, f"Private {mark}")

    assert _search(client, owner, mark) == ([run], 1)
    for intruder in (_user(), _user(categories=[_make_category(client, auth_headers)])):
        for q in (mark, run):
            assert _search(client, intruder, q) == ([], 0)
            assert _search(client, intruder, q, awaiting=True) == ([], 0)
