"""A project creates its own memory context and document category, archives them with itself
and takes them with it when deleted. What it only links to is left alone."""

from __future__ import annotations

from .helpers import group, make_project, make_task, person, sql, unique
from .test_planner import client, get, root  # noqa: F401 - fixtures

TABLES = {
    "memory_context": ("cerebro_memory.contexts", "owns_memory_context"),
    "docs_category": ("cerebro_docs.categories", "owns_docs_category"),
}


def space(slug: str, key: str):
    rows = sql(f"SELECT * FROM {TABLES[key][0]} WHERE slug = $1", slug, fetch=True)
    return rows[0] if rows else None


def add_memory(context: str, owner) -> None:
    sql(
        "INSERT INTO cerebro_memory.memories (context_id, type, title, content, source, owner_user_id) "
        "SELECT id, 'semantic', 't', 'content', 'test', $2 FROM cerebro_memory.contexts WHERE slug = $1",
        context,
        owner,
    )


def add_document(category: str, owner) -> None:
    sql(
        "INSERT INTO cerebro_docs.documents (category_id, slug, title, content, created_by, owner_user_id) "
        "SELECT id, $2, 't', 'content', 'test', $3 FROM cerebro_docs.categories WHERE slug = $1",
        category,
        unique("doc"),
        owner,
    )


def existing(key: str, creator=None) -> str:
    slug = unique("plain")
    kind = ", kind" if key == "memory_context" else ""
    value = ", 'domain'" if key == "memory_context" else ""
    sql(
        f"INSERT INTO {TABLES[key][0]} (slug, name, created_by_user_id{kind}) VALUES ($1, $1, $2{value})",
        slug,
        creator,
    )
    return slug


def test_creating_a_project_creates_both(client):
    headers, user_id = person()
    project = make_project(client, headers, name="Launch")
    for key, (_, owns) in TABLES.items():
        row = space(project[key], key)
        assert project[key] == project["slug"] and project[owns] is True
        assert (row["project_slug"], row["created_by_user_id"], row["name"]) == (project["slug"], user_id, "Launch")


def test_a_taken_slug_is_suffixed_and_never_adopted(client, root):
    slug = unique("p")
    sql("INSERT INTO cerebro_memory.contexts (slug, name, kind) VALUES ($1, 'mine', 'domain')", slug)
    project = make_project(client, root, slug=slug)
    assert (project["memory_context"], project["docs_category"]) == (f"{slug}-2", slug)
    assert space(slug, "memory_context")["project_slug"] is None


def test_linking_an_existing_one(client, root):
    headers, user_id = person()
    context = existing("memory_context", user_id)
    project = make_project(client, headers, memory_context=context)
    assert (project["memory_context"], project["owns_memory_context"]) == (context, False)
    assert (project["docs_category"], project["owns_docs_category"]) == (project["slug"], True)
    assert space(project["slug"], "memory_context") is None

    add_memory(context, user_id)
    client.post(f"/projects/{project['slug']}/archive", headers=headers)
    assert space(context, "memory_context")["archived_at"] is None
    gone = client.delete(f"/projects/{project['slug']}", headers=headers, params={"force": True})
    assert gone.status_code == 200 and gone.json()["memories_deleted"] == 0, gone.text
    assert space(context, "memory_context") is not None
    assert space(project["slug"], "docs_category") is None


def test_only_what_the_caller_can_see_is_linked(client):
    headers, _ = person()
    _, other = person()
    for key in TABLES:
        for slug in (existing(key, other), unique("missing")):
            resp = client.post("/projects", headers=headers, json={"slug": unique("p"), "name": "x", key: slug})
            assert resp.status_code == 404, resp.text
    project = make_project(client, headers)
    for key in TABLES:
        resp = client.patch(f"/projects/{project['slug']}", headers=headers, json={key: existing(key, other)})
        # its own one is not replaced, whatever it is given
        assert resp.status_code == 409, resp.text


def test_the_own_one_cannot_be_replaced_or_removed(client, root):
    project = make_project(client, root)
    slug = project["slug"]
    for key in TABLES:
        for value in (None, existing(key)):
            assert client.patch(f"/projects/{slug}", headers=root, json={key: value}).status_code == 409
    same = {"name": "Renamed", "memory_context": project["memory_context"], "docs_category": project["docs_category"]}
    renamed = client.patch(f"/projects/{slug}", headers=root, json=same)
    assert renamed.status_code == 200 and renamed.json()["name"] == "Renamed", renamed.text


def test_a_link_can_be_changed_and_removed(client, root):
    first, second = existing("memory_context"), existing("memory_context")
    slug = make_project(client, root, memory_context=first)["slug"]
    changed = client.patch(f"/projects/{slug}", headers=root, json={"memory_context": second})
    assert changed.json()["memory_context"] == second, changed.text
    assert client.patch(f"/projects/{slug}", headers=root, json={"memory_context": None}).json()["memory_context"] is None


def test_archiving_and_restoring(client, root):
    project = make_project(client, root)
    slug = project["slug"]
    client.post(f"/projects/{slug}/archive", headers=root)
    assert all(space(project[key], key)["archived_at"] for key in TABLES)
    client.post(f"/projects/{slug}/unarchive", headers=root)
    assert not any(space(project[key], key)["archived_at"] for key in TABLES)


def test_preview_and_delete_with_content(client):
    headers, user_id = person()
    member, member_id = person()
    project = make_project(client, headers)
    slug = project["slug"]
    group(member_id, projects=[slug])
    add_memory(slug, user_id)
    add_memory(slug, member_id)
    add_memory(slug, None)
    add_document(slug, member_id)

    assert client.get(f"/projects/{slug}/deletion-preview", headers=member).status_code == 403
    preview = get(client, headers, f"/projects/{slug}/deletion-preview")
    assert preview == {
        "slug": slug, "memory_context": slug, "docs_category": slug,
        "tasks": 0, "tasks_by_others": 0,
        "memories": 3, "memories_by_others": 2,
        "documents": 1, "documents_by_others": 1,
    }

    refused = client.delete(f"/projects/{slug}", headers=headers)
    assert refused.status_code == 409, refused.text
    detail = refused.json()["detail"]
    assert "3 memories (2 created by others)" in detail and "1 documents (1 created by others)" in detail, detail
    assert space(slug, "memory_context") is not None
    assert client.delete(f"/projects/{slug}", headers=member, params={"force": True}).status_code == 403

    gone = client.delete(f"/projects/{slug}", headers=headers, params={"force": True})
    assert gone.status_code == 200, gone.text
    assert (gone.json()["memories_deleted"], gone.json()["documents_deleted"]) == (3, 1)
    assert all(space(slug, key) is None for key in TABLES)
    assert client.get(f"/projects/{slug}", headers=headers).status_code == 404


def test_an_empty_project_needs_no_force(client):
    headers, _ = person()
    slug = make_project(client, headers)["slug"]
    assert client.delete(f"/projects/{slug}", headers=headers).status_code == 200
    assert all(space(slug, key) is None for key in TABLES)


def test_a_token_limited_away_from_the_content_cannot_delete_it(client):
    headers, user_id = person()
    slug = make_project(client, headers)["slug"]
    add_memory(slug, user_id)
    make_task(client, headers, slug)
    token = unique("tok")
    from cerebro_planner.auth import hash_token

    sql(
        "INSERT INTO cerebro_auth.api_tokens (token_hash, name, user_id, scopes, allowed_modules) "
        "VALUES ($1, $1, $2, '{read,write}', '{planner}')",
        hash_token(token),
        user_id,
    )
    narrowed = {"Authorization": f"Bearer {token}"}
    refused = client.delete(f"/projects/{slug}", headers=narrowed, params={"force": True})
    assert refused.status_code == 403, refused.text
    assert space(slug, "memory_context") is not None
    assert client.delete(f"/projects/{slug}", headers=headers, params={"force": True}).status_code == 200


def test_a_failure_leaves_nothing_behind(client, root):
    """One transaction: a project that cannot be saved leaves no context or category."""
    slug = unique("p")
    resp = client.post("/projects", headers=root, json={"slug": slug, "name": "x", "stages": [{"name": "a"}, {"name": "A"}]})
    assert resp.status_code >= 400
    make_project(client, root, slug=slug)
    again = client.post("/projects", headers=root, json={"slug": slug, "name": "x"})
    assert again.status_code == 409, again.text
    for table, _ in TABLES.values():
        assert len(sql(f"SELECT 1 FROM {table} WHERE slug LIKE $1", f"{slug}%", fetch=True)) == 1
