"""Identities and data for the tests. Users, groups, tokens and the other modules' rows are inserted
straight into their tables: this service only reads them."""

from __future__ import annotations

import asyncio
import json
import uuid

import asyncpg
import httpx
from cerebro_calendar.auth import hash_token
from cerebro_calendar.config import get_settings
from cerebro_calendar.fetcher import Fetcher

ROOT = {"Authorization": "Bearer test-root-token-not-a-secret"}


def sql(query: str, *args, fetch: bool = False):
    async def run():
        conn = await asyncpg.connect(dsn=get_settings().database_url, timeout=8)
        try:
            return await (conn.fetch(query, *args) if fetch else conn.execute(query, *args))
        finally:
            await conn.close()

    return asyncio.run(run())


def unique(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8]}"


def token_for(user_id, *, scopes=("read", "write"), modules=None, module_scopes=None) -> dict[str, str]:
    token = unique("tok") + uuid.uuid4().hex
    sql(
        "INSERT INTO cerebro_auth.api_tokens (token_hash, name, user_id, scopes, allowed_modules, module_scopes) "
        "VALUES ($1, $2, $3, $4, $5, $6)",
        hash_token(token),
        unique("token"),
        user_id,
        list(scopes),
        modules,
        json.dumps(module_scopes or {}),
    )
    return {"Authorization": f"Bearer {token}"}


def person(level: str = "user", **token) -> tuple[dict[str, str], uuid.UUID]:
    """A user with a token. By default shaped like a password session: no modules, no scopes."""
    user_id = uuid.uuid4()
    sql("INSERT INTO cerebro_auth.users (id, name, access_level) VALUES ($1, $2, $3)", user_id, unique("person"), level)
    return token_for(user_id, **token), user_id


def group(*user_ids: uuid.UUID, modules=("calendar", "planner"), module_scopes=None) -> uuid.UUID:
    group_id = uuid.uuid4()
    sql("INSERT INTO cerebro_auth.groups (id, slug, name) VALUES ($1, $2, $2)", group_id, unique("group"))
    sql(
        "INSERT INTO cerebro_auth.group_scopes (group_id, allowed_modules, module_scopes) VALUES ($1, $2, $3)",
        group_id,
        list(modules),
        json.dumps(module_scopes or {}),
    )
    for user_id in user_ids:
        sql("INSERT INTO cerebro_auth.user_groups (user_id, group_id) VALUES ($1, $2)", user_id, group_id)
    return group_id


def revoke(user_id: uuid.UUID) -> None:
    sql("UPDATE cerebro_auth.users SET revoked_at = now() WHERE id = $1", user_id)


def make_calendar(client, headers, name: str = "Work") -> dict:
    resp = client.post("/calendars", headers=headers, json={"name": name})
    assert resp.status_code == 201, resp.text
    return resp.json()


def make_event(client, headers, title: str = "Meeting", start: str = "2027-03-01T10:00", **fields) -> dict:
    resp = client.post("/events", headers=headers, json={"title": title, "start": start, **fields})
    assert resp.status_code == 201, resp.text
    return resp.json()


def items(client, headers, start="2027-03-01", end="2027-03-31", **params) -> list[dict]:
    resp = client.get("/items", headers=headers, params={"start": start, "end": end, **params})
    assert resp.status_code == 200, resp.text
    return resp.json()["items"]


def titles(found: list[dict]) -> list[str]:
    return [item["title"] for item in found]


def planner_data(owner: uuid.UUID, *, slug: str | None = None, task_owner: uuid.UUID | None = None, title="Task") -> str:
    """A project of `owner` with a target date, a stage with one and a task due on 2027-03-10."""
    slug = slug or unique("p")
    project, stage = uuid.uuid4(), uuid.uuid4()
    sql(
        "INSERT INTO cerebro_planner.projects (id, slug, name, target_date, created_by_user_id) "
        "VALUES ($1, $2, $2, '2027-03-20', $3)",
        project,
        slug,
        owner,
    )
    sql(
        "INSERT INTO cerebro_planner.stages (id, project_id, name, position, target_date) VALUES ($1, $2, $3, 0, '2027-03-15')",
        stage,
        project,
        f"stage of {slug}",
    )
    sql(
        "INSERT INTO cerebro_planner.tasks (project_id, stage_id, title, due_date, position, owner_user_id) "
        "VALUES ($1, $2, $3, '2027-03-10', 0, $4)",
        project,
        stage,
        title,
        task_owner or owner,
    )
    return slug


class Stream(httpx.AsyncByteStream):
    def __init__(self, data: bytes) -> None:
        self.data = data

    async def __aiter__(self):
        yield self.data


def answer(status: int = 200, body: bytes = b"", headers: dict | None = None) -> httpx.Response:
    return httpx.Response(status, stream=Stream(body), headers=headers)


class Remote:
    """A fake internet: what each host answers and which addresses it resolves to."""

    def __init__(self) -> None:
        self.addresses: dict[str, list] = {}
        self.pages: dict[str, object] = {}
        self.requests: list[httpx.Request] = []

    async def resolve(self, host: str, port: int) -> list[str]:
        found = self.addresses.get(host, ["93.184.215.14"])
        # a list of lists answers differently each time (DNS rebinding)
        if found and isinstance(found[0], list):
            return found.pop(0)
        return found

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        page = self.pages[request.headers["host"] + request.url.path]
        return page(request) if callable(page) else answer(200, page)

    def fetcher(self, **options) -> Fetcher:
        return Fetcher(resolver=self.resolve, transport=httpx.MockTransport(self.handle), **options)


def ics(*events: str, extra: str = "") -> bytes:
    body = "".join(f"BEGIN:VEVENT\r\n{e.strip()}\r\nEND:VEVENT\r\n" for e in events)
    text = f"BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//test//EN\r\n{extra}{body}END:VCALENDAR\r\n"
    return text.replace("\n", "\r\n").replace("\r\r", "\r").encode()
