"""Who may modify a context (its creator or an admin), and whose disambiguations and learned
preferences a caller reads (same ownership rule as memories)."""

from __future__ import annotations

import uuid

import pytest

from .test_auth import (  # noqa: F401 - `client`/`root_headers` are fixtures
    _create_user_token,
    _do_add_to_group,
    _do_create_group,
    _do_create_token,
    _do_set_group_scopes,
    _make_context,
    _run_sql,
    client,
    root_headers,
)


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _person(level: str = "user", *, group: uuid.UUID | None = None, contexts: list[str] | None = None):
    token, user_id = _create_user_token(
        access_level=level, scopes=["read", "write"], group_id=group, contexts=contexts
    )
    return _bearer(token), user_id


def _group() -> uuid.UUID:
    group_id = _run_sql(_do_create_group)
    _run_sql(_do_set_group_scopes, group_id, allowed_modules=["memory"], module_scopes=None)
    return group_id


def _service(access_level: str) -> dict[str, str]:
    return _bearer(
        _run_sql(
            _do_create_token,
            user_id=None,
            scopes=["read", "write"],
            access_level=access_level,
            allowed_modules=["memory"],
            module_scopes=None,
            name=None,
        )
    )


def _create_context(client, headers) -> str:
    slug = f"test-own-{uuid.uuid4().hex[:8]}"
    resp = client.post("/contexts", json={"slug": slug, "name": "original", "kind": "domain"}, headers=headers)
    assert resp.status_code == 201, resp.text
    return slug


def _name(client, headers, slug: str) -> str:
    return next(c["name"] for c in client.get("/contexts", headers=headers).json() if c["slug"] == slug)


UPDATES = [{"name": "changed"}, {"kind": "project"}, {"description": "changed"}]


# --------------------------------------------------------------------------- contexts


def test_context_is_modified_only_by_its_creator_or_an_admin(client, root_headers):
    group = _group()
    creator, _ = _person(group=group)
    mate, _ = _person("owner", group=group)
    stranger, _ = _person()
    admin, _ = _person("admin")
    slug = _create_context(client, creator)

    for headers in (mate, stranger, _service("user")):
        if headers is not stranger:  # a `user` is only told about contexts they have a part in
            assert _name(client, headers, slug) == "original"
        for body in UPDATES:
            resp = client.patch(f"/contexts/{slug}", json=body, headers=headers)
            assert resp.status_code == 403, resp.text
            assert resp.json()["detail"] == f"only the user who created context '{slug}', or an admin, can modify it"
    assert _name(client, creator, slug) == "original"

    for headers in (creator, admin, root_headers, _service("admin")):
        for body in UPDATES:
            resp = client.patch(f"/contexts/{slug}", json=body, headers=headers)
            assert resp.status_code == 200, resp.text


def test_owner_level_creator_modifies_their_own_context(client):
    group = _group()
    lead, _ = _person("owner", group=group)
    member, _ = _person(group=group)
    slug = _create_context(client, lead)
    assert client.patch(f"/contexts/{slug}", json={"name": "mine"}, headers=lead).status_code == 200
    assert client.patch(f"/contexts/{slug}", json={"name": "theirs"}, headers=member).status_code == 403


def test_context_without_a_creator_is_admin_only(client, root_headers):
    slug = _make_context(client, root_headers)  # root has no user behind it
    user, _ = _person()
    admin, _ = _person("admin")
    for headers in (user, _service("user")):
        assert client.patch(f"/contexts/{slug}", json={"name": "x"}, headers=headers).status_code == 403
    assert client.patch(f"/contexts/{slug}", json={"name": "x"}, headers=admin).status_code == 200


def test_a_context_outside_the_scope_or_missing_keeps_its_answer(client, root_headers):
    allowed = _make_context(client, root_headers)
    slug = _make_context(client, root_headers)
    restricted, _ = _person(contexts=[allowed])
    resp = client.patch(f"/contexts/{slug}", json={"name": "x"}, headers=restricted)
    assert resp.status_code == 403 and "is not allowed to modify context" in resp.json()["detail"]
    other, _ = _person()
    assert client.patch("/contexts/nope-nope", json={"name": "x"}, headers=other).status_code == 404


def test_creating_a_context_does_not_let_its_creator_delete_it(client):
    creator, _ = _person()
    slug = _create_context(client, creator)
    assert client.delete(f"/contexts/{slug}", headers=creator).status_code == 403


# --------------------------------------------------------------------------- disambiguations and preferences


def _term() -> str:
    return f"zz{uuid.uuid4().hex[:10]}"


async def _do_pending(conn, owner: uuid.UUID | None, query: str) -> str:
    return str(
        await conn.fetchval(
            "INSERT INTO cerebro_memory.disambiguation_log (query, candidates, owner_user_id) "
            "VALUES ($1, '[]'::jsonb, $2) RETURNING id",
            query,
            owner,
        )
    )


async def _do_preferences(conn, term: str) -> list[tuple[str, uuid.UUID | None, float]]:
    rows = await conn.fetch(
        "SELECT c.slug, p.owner_user_id, p.weight FROM cerebro_memory.context_preferences p "
        "JOIN cerebro_memory.contexts c ON c.id = p.context_id WHERE p.term = $1",
        term,
    )
    return [(r["slug"], r["owner_user_id"], r["weight"]) for r in rows]


async def _do_prefer(conn, slug: str, term: str, owner: uuid.UUID | None, weight: float) -> None:
    await conn.execute(
        "INSERT INTO cerebro_memory.context_preferences (context_id, term, owner_user_id, weight) "
        "SELECT id, $2, $3, $4 FROM cerebro_memory.contexts WHERE slug = $1",
        slug,
        term,
        owner,
        weight,
    )


def _resolve(client, headers, disambiguation_id: str, slug: str):
    return client.post(f"/disambiguations/{disambiguation_id}/resolve", json={"context": slug}, headers=headers)


def _team():
    """(creator, mate with owner access, stranger, admin) as (headers, user_id) pairs."""
    group = _group()
    return _person(group=group), _person("owner", group=group), _person(), _person("admin")


def test_resolving_someone_elses_disambiguation_is_not_found(client, root_headers):
    slug = _make_context(client, root_headers)
    (creator, creator_id), (mate, _), (stranger, _), (admin, _) = _team()
    foreign = _run_sql(_do_pending, creator_id, _term())
    missing = str(uuid.uuid4())

    resp = _resolve(client, stranger, foreign, slug)
    assert resp.status_code == 404
    assert resp.text.replace(foreign, "ID") == _resolve(client, stranger, missing, slug).text.replace(missing, "ID")
    # Ownerless rows (root, or from before the upgrade) are for admins only.
    ownerless = _run_sql(_do_pending, None, _term())
    for headers in (creator, mate, stranger):
        assert _resolve(client, headers, ownerless, slug).status_code == 404

    assert _resolve(client, creator, foreign, slug).status_code == 200
    for headers in (mate, admin, root_headers):
        assert _resolve(client, headers, _run_sql(_do_pending, creator_id, _term()), slug).status_code == 200
    assert _resolve(client, admin, ownerless, slug).status_code == 200


def test_learning_is_written_under_the_caller_and_never_shared(client, root_headers):
    slug = _make_context(client, root_headers)
    (creator, creator_id), (mate, mate_id), (other, other_id), (admin, admin_id) = _team()
    term = _term()

    resolutions = [
        (creator, creator_id), (creator, creator_id), (other, other_id),
        (admin, None), (root_headers, None), (root_headers, None),
    ]
    for headers, log_owner in resolutions:
        assert _resolve(client, headers, _run_sql(_do_pending, log_owner, term), slug).status_code == 200
    # A group lead resolving a mate's ambiguity learns for themselves.
    assert _resolve(client, mate, _run_sql(_do_pending, creator_id, term), slug).status_code == 200

    weights = {owner: weight for _, owner, weight in _run_sql(_do_preferences, term)}
    assert weights == {creator_id: 2.0, other_id: 1.0, admin_id: 1.0, mate_id: 1.0, None: 2.0}


def test_scoring_uses_only_the_preferences_the_caller_can_read(client, root_headers):
    (creator, creator_id), (mate, _), (stranger, _), (admin, _) = _team()
    slug = _create_context(client, creator)  # a `user` is only offered contexts they have a part in
    term = _term()
    _run_sql(_do_prefer, slug, term, creator_id, 1000.0)

    def scoped_to(headers, query):
        resp = client.get("/memories/search", params={"q": query}, headers=headers)
        assert resp.status_code == 200, resp.text
        return resp.json()["scope_decision"].get("context")

    assert scoped_to(creator, term) == slug
    assert scoped_to(mate, term) == slug
    assert scoped_to(admin, term) == slug
    assert scoped_to(stranger, term) != slug

    ownerless_term = _term()
    _run_sql(_do_prefer, slug, ownerless_term, None, 1000.0)
    assert scoped_to(admin, ownerless_term) == slug
    assert scoped_to(root_headers, ownerless_term) == slug
    for headers in (creator, mate, stranger):
        assert scoped_to(headers, ownerless_term) != slug


def test_the_search_log_belongs_to_the_caller(client, root_headers):
    creator, creator_id = _person()
    slug = _create_context(client, creator)
    term = _term()
    _run_sql(_do_prefer, slug, term, creator_id, 1000.0)
    decision = client.get("/memories/search", params={"q": term}, headers=creator).json()["scope_decision"]

    async def _owner(conn):
        return await conn.fetchval(
            "SELECT owner_user_id FROM cerebro_memory.disambiguation_log WHERE id = $1::uuid",
            decision["disambiguation_id"],
        )

    assert _run_sql(_owner) == creator_id


@pytest.mark.parametrize("who", ["creator", "mate", "stranger", "admin"])
def test_stats_and_export_follow_ownership(client, root_headers, who):
    slug = _make_context(client, root_headers)
    (creator, creator_id), (mate, mate_id), (stranger, _), (admin, _) = _team()
    term, query = _term(), _term()
    _run_sql(_do_prefer, slug, term, creator_id, 500.0)
    _run_sql(_do_prefer, slug, term, mate_id, 300.0)
    _run_sql(_do_prefer, slug, term, None, 100.0)
    _run_sql(_do_pending, creator_id, query)
    headers = {"creator": creator, "mate": mate, "stranger": stranger, "admin": admin}[who]

    stats = client.get("/stats", headers=headers).json()
    weights = [p["weight"] for p in stats["preferences_learned"] if p["term"] == term]
    # one entry per (context, term): the weights of every visible owner add up
    assert weights == {"creator": [500.0], "mate": [800.0], "stranger": [], "admin": [900.0]}[who]

    total = stats["disambiguations"]["total"]
    if who == "admin":
        assert total >= 1
        exported = client.get("/disambiguations/export", headers=headers).json()
        assert query in [row["query"] for row in exported]
    else:
        assert total == {"creator": 1, "mate": 1, "stranger": 0}[who]
        assert client.get("/disambiguations/export", headers=headers).status_code == 403
