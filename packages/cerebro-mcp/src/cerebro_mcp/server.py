"""Single MCP server for the cerebro ecosystem (stdio transport).

THIN adapter over `cerebro_clients` (`MemoryClient`/`DocsClient`/...): each tool
calls a client method and translates the result -- or the exception
(`CerebroAPIError`/`CerebroConnectionError`) -- into something useful for the LLM that calls it.
There is no business logic here (ecosistema-cerebro.md SS10): all of it lives in the
cerebro-memory/cerebro-docs APIs, so that `cerebro-cli` shares exactly the same
path via `cerebro_clients`.

`memory_*` / `docs_*` prefixes (SS10) to avoid confusing the two tool families --
the `memory_*` names match the ones of the original `mcp_server.py` of cerebro-memory
(the user's agents already know them), and the `docs_*` ones are new.

What a model receives is kept small on purpose: tool descriptions say only what changes how
a tool is called (`skills/cerebro` carries the longer guidance), tools answer with text
content only (no `structuredContent`/`outputSchema`, which would repeat it) and memory
reads drop empty and bookkeeping fields.

Config via environment variables -- see `cerebro_clients.config` (SS4/SS13):
    CEREBRO_<MODULE>_URL                     base URL of each API (MEMORY, DOCS, FLOWS, PLANNER, HOOKS, CALENDAR, AUTH)
    CEREBRO_TOKEN                            single token shared between both
    CEREBRO_AGENT_NAME                       identity of this MCP client
    KNOWLEDGEOS_API_URL / KNOWLEDGEOS_API_TOKEN / KNOWLEDGEOS_AGENT_NAME
                                              compatibility fallback (memory only)

Startup:
    python -m cerebro_mcp.server
    # or, after `pip install -e .`, the console entry point:
    cerebro-mcp
"""

from __future__ import annotations

import os
import re
import time
from collections.abc import Callable
from inspect import cleandoc
from pathlib import Path
from typing import Any, Literal

from cerebro_clients import (
    AuthClient,
    CalendarClient,
    CerebroAPIError,
    CerebroConnectionError,
    DocsClient,
    FlowsClient,
    HooksClient,
    MemoryClient,
    PlannerClient,
)
from mcp.server.fastmcp import FastMCP

MEMORY_TYPES = ("semantic", "episodic", "procedural", "decision")
SECTION_OPERATIONS = ("replace", "append", "insert_after", "insert_before", "delete")
# `docs_get` answers with the outline, not the content, above this size.
_FULL_DOCUMENT_CHARS = 12_000
# The confidence cerebro-memory gives a memory nobody rated (001_init.sql).
_DEFAULT_CONFIDENCE = 0.8
# Length of the content shown as evidence for each candidate of an ambiguous search.
_EVIDENCE_CHARS = 200

def _without_body(item: dict[str, Any], field: str) -> dict[str, Any]:
    """A written document/flow without its body (the caller just sent or did not ask for it):
    `field` is replaced by `size_chars`."""
    if field not in item:
        return item
    result = {key: value for key, value in item.items() if key != field}
    result["size_chars"] = len(item[field])
    return result


def _compact_memory(memory: dict[str, Any]) -> dict[str, Any]:
    """A memory as a model needs it: no empty fields, no bookkeeping (`source`, `updated_at`),
    `status`/`confidence` only when they are not the default, and a single date
    (`effective_date`, else `occurred_at`, else `created_at`)."""
    result = {key: value for key, value in memory.items() if value not in (None, "", [], {})}
    result.pop("source", None)
    result.pop("client_source", None)
    result.pop("updated_at", None)
    if result.get("status") == "active":
        del result["status"]
    for key in ("importance", "confidence", "score"):
        if key in result:
            result[key] = round(result[key], 4)
    if result.get("confidence") == _DEFAULT_CONFIDENCE:
        del result["confidence"]
    if "effective_date" in result:
        result.pop("occurred_at", None)
    if "effective_date" in result or "occurred_at" in result:
        result.pop("created_at", None)
    return result


def _compact_neighbor(neighbor: dict[str, Any]) -> dict[str, Any]:
    """A related memory: the edge's own bookkeeping goes (no tool takes an `edge_id`)."""
    result = {
        key: value
        for key, value in neighbor.items()
        if key not in ("edge_id", "created_by", "created_at") and value not in (None, "")
    }
    if "memory" in result:
        result["memory"] = _compact_memory(result["memory"])
    return result


def _without_archive_date(item: dict[str, Any]) -> dict[str, Any]:
    """A context or category without the `archived_at`/`expires_at` it does not have."""
    return {k: v for k, v in item.items() if v is not None or k not in ("archived_at", "expires_at")}


def _evidence(memory: dict[str, Any]) -> dict[str, Any]:
    """A memory shown only to tell contexts apart: the context is already its key."""
    result = _compact_memory(memory)
    result.pop("context", None)
    if len(result.get("content", "")) > _EVIDENCE_CHARS:
        result["content"] = result["content"][:_EVIDENCE_CHARS].rstrip() + "…"
    return result


# Set by `cerebro_mcp.http` when the server runs over HTTP (`/mcp`): then every request
# carries its own `Authorization: Bearer` token and the environment token is never used.
HTTP_MODE = False


def _request_headers() -> Any:
    """Headers of the HTTP request being served right now, or None (stdio, or outside a request)."""
    try:
        from mcp.server.lowlevel.server import request_ctx

        request = getattr(request_ctx.get(), "request", None)
    except (ImportError, LookupError):
        return None
    return getattr(request, "headers", None)


def _request_token() -> str | None:
    headers = _request_headers()
    value = headers.get("authorization", "") if headers is not None else ""
    return value[7:].strip() if value.lower().startswith("bearer ") else None


class _ClientProxy:
    """Stands in for one `cerebro_clients` client. Over stdio it is the single client the
    environment configures (as before); over HTTP it resolves, on every call, the client for
    the token of the request being served, so two callers never share an identity."""

    _MAX_CACHED = 64

    def __init__(self, factory: Any) -> None:
        self._factory = factory
        self._default: Any = None
        self._by_token: dict[str, Any] = {}

    def _resolve(self) -> Any:
        if not HTTP_MODE:
            if self._default is None:
                self._default = self._factory()
            return self._default
        token = _request_token() or ""
        client = self._by_token.get(token)
        if client is None:
            if len(self._by_token) >= self._MAX_CACHED:  # evict the oldest, close its connections
                self._by_token.pop(next(iter(self._by_token))).close()
            client = self._by_token[token] = self._factory(token=token)
        return client

    def __getattr__(self, name: str) -> Any:
        return getattr(self._resolve(), name)


_memory = _ClientProxy(MemoryClient)
_docs = _ClientProxy(DocsClient)
_flows = _ClientProxy(FlowsClient)
_auth = _ClientProxy(AuthClient)
_planner = _ClientProxy(PlannerClient)
_hooks = _ClientProxy(HooksClient)
_calendar = _ClientProxy(CalendarClient)

# Process-memory of the last *unresolved* disambiguation (Phase 2 Context Engine,
# plan_v2.md SS7). If the NEXT memory_search passes an explicit `context`, that is taken as
# the resolution and sent to `POST /disambiguations/{id}/resolve`, which grows the server's
# `context_preferences`. The slot is cleared by that next call either way. Deliberately a single slot per caller, not a
# stack/history: it only needs to bridge "ambiguous search" -> "the NEXT search
# from the agent with an explicit context", which is the pattern that an
# agent calling tools naturally produces. Keyed by the caller's token so that, over
# HTTP, one person's pending ambiguity can never be consumed by another.
_last_disambiguation_ids: dict[str, str | None] = {}


def _caller_key() -> str:
    return (_request_token() or "") if HTTP_MODE else ""


mcp = FastMCP(
    name="cerebro",
    instructions=(
        "cerebro ecosystem for AI agents: persistent memory (memory_*) and a "
        "repository of Markdown documents (docs_*). Use memory_search to "
        "retrieve saved facts, decisions and events before answering anything "
        "that depends on the user's history; use memory_remember to save "
        "new information relevant in the long term. Every memory lives in a "
        "'context' (project, client, life domain); call memory_contexts to "
        "see the available contexts before writing if you're not sure which "
        "one to use. Use docs_save/docs_get/docs_search for complete Markdown "
        "documents (guides, definitions, long notes) that should NOT be distilled "
        "into memories -- cerebro-docs is a document repository, not formal memory; "
        "call docs_categories to see the available categories before saving. Use "
        "flow_* for processes/checklists with steps, decisions and approval "
        "checkpoints -- flow_start/flow_next reveal the flow one step at a time "
        "(never read a full definition to 'follow' it manually), and flow_validate/"
        "flow_save/flow_update let you author new flows iterating over specific "
        "errors before saving them. Use planner_* for the user's projects, their stages "
        "and tasks: planner_projects shows where each one stands. A project has its own memory context and "
        "document category (memory_context, docs_category): when working on a project, search them first and "
        "save its decisions and documents there. hooks_* schedule webhooks and commands on the server "
        "(administrators only). calendar_* are the user's calendars and dates. Use auth_* to manage identities, groups and "
        "tokens in cerebro-auth -- these tools grant real access to other "
        "identities, so read each one's docstring in full before calling it, "
        "especially auth_create_token."
    ),
)


# --------------------------------------------------------------------------- error helpers


def _connection_error_message(service: str, exc: CerebroConnectionError) -> str:
    return (
        f"Could not connect to the {service} API at {exc.base_url}: {exc.original}. "
        f"Check that it is running and that the URL/environment variables are correct."
    )


def _auth_error_message(service: str, exc: CerebroAPIError) -> str:
    if HTTP_MODE:
        return (
            f"The {service} API rejected the authentication (401). Check that the bearer token "
            "sent in the Authorization header of this MCP connection is valid, active and not expired."
        )
    return (
        f"The {service} API rejected the authentication (401). Check that the "
        "CEREBRO_TOKEN environment variable holds a valid value for that service."
    )


def _http_error_message(service: str, exc: CerebroAPIError) -> str:
    return f"The {service} API returned {exc.status_code}: {exc.detail}"


def _format_context_list(contexts: list[dict[str, Any]]) -> str:
    if not contexts:
        return "(no contexts have been created yet; use memory_create_context to create the first one)"
    return "\n".join(f"- {c['slug']} ({c['kind']}): {c.get('description') or 'no description'}" for c in contexts)


def _format_category_list(categories: list[dict[str, Any]]) -> str:
    if not categories:
        return "(no categories have been created yet; use docs_create_category to create the first one)"
    return "\n".join(f"- {c['slug']}: {c.get('description') or c['name']}" for c in categories)


_AMBIGUOUS_MESSAGE = (
    "The query is ambiguous between contexts, so `results` is empty. Pick one of "
    "scope_decision.candidates (shortened evidence in scope_decision.results_by_candidate) and "
    "call memory_search again with context=<slug>, or ask the user which one applies."
)


def _compact_candidate(candidate: dict[str, Any]) -> dict[str, Any]:
    result = {"slug": candidate["slug"], "score": round(candidate.get("score", 0.0), 4)}
    if label := candidate.get("description") or candidate.get("name"):
        result["description"] = label
    return result


def _tool(fn: Callable[..., Any]) -> Callable[..., Any]:
    """Registers a tool that answers with text content only, described by its docstring
    without the source indentation (Python < 3.13 keeps it)."""
    return mcp.tool(description=cleandoc(fn.__doc__ or ""), structured_output=False)(fn)


def _without_zeros(value: Any) -> Any:
    """Drops zero-valued and empty fields, at any depth."""
    if isinstance(value, list):
        return [_without_zeros(item) for item in value]
    if isinstance(value, dict):
        cleaned = {key: _without_zeros(item) for key, item in value.items()}
        return {key: item for key, item in cleaned.items() if item not in (0, None, "", [], {})}
    return value


# =============================================================================== content_size


@_tool
def content_size(module: str | None = None, scope: str | None = None, top: int = 10) -> dict[str, Any]:
    """How big stored content is, in characters, without loading it: use it to judge the cost
    of reading something or to decide what to compact. Zero fields are omitted.

    Args:
        module: "memory", "docs", "flows" or "planner"; all of them if omitted.
        scope: a context (memory), category (docs/flows) or project (planner); requires `module`.
        top: how many of the largest documents/flows/tasks to list (1-50).
    """
    calls = {
        "memory": lambda: _memory.size(context=scope),
        "docs": lambda: _docs.size(category=scope, top=top),
        "flows": lambda: _flows.size(category=scope, top=top),
        "planner": lambda: _planner.size(project=scope, top=top),
    }
    if module is not None and module not in calls:
        return {"error": f"Invalid module '{module}': must be one of {', '.join(calls)}."}
    if scope is not None and module is None:
        return {"error": "`scope` requires `module`."}

    result: dict[str, Any] = {}
    for name in [module] if module else list(calls):
        service = f"cerebro-{name}"
        try:
            result[name] = _without_zeros(calls[name]())
            continue
        except CerebroConnectionError as exc:
            error = _connection_error_message(service, exc)
        except CerebroAPIError as exc:
            if exc.status_code == 401:
                return {"error": _auth_error_message(service, exc)}
            if exc.status_code == 403:
                error = f"No access: {exc.detail}"
            else:
                error = _http_error_message(service, exc)
        if module:
            return {"error": error}
        result[name] = {"error": error}
    return result


# =============================================================================== category export / import

# The .zip never goes through the model: over stdio these tools read and write a file on the
# person's machine; over HTTP, where the server has none of their files, they make a single-use
# link that the person (or the agent, with curl) downloads from or uploads to.

_MAX_ZIP_BYTES = 15 * 1024 * 1024  # what the API takes
_REPORTED_ITEMS = 100
_NO_FILES = "This server cannot reach your files: leave `path` out to get a temporary link."


def _link_url(module: str, path: str) -> str:
    """The link as seen from outside: CEREBRO_PUBLIC_URL, else what the request came through."""
    base = os.environ.get("CEREBRO_PUBLIC_URL", "").strip()
    if not base:
        headers = _request_headers()
        headers = headers if headers is not None else {}
        host = (headers.get("x-forwarded-host") or headers.get("host") or "").split(",")[0].strip()
        proto = (headers.get("x-forwarded-proto") or "http").split(",")[0].strip()
        base = f"{proto}://{host}"
    return f"{base.rstrip('/')}/api/{module}{path}"


def _category_call(service: str, call: Callable[[], dict[str, Any]]) -> dict[str, Any]:
    try:
        return call()
    except CerebroConnectionError as exc:
        return {"error": _connection_error_message(service, exc)}
    except CerebroAPIError as exc:
        if exc.status_code == 401:
            return {"error": _auth_error_message(service, exc)}
        return {"error": _http_error_message(service, exc)}
    except OSError as exc:
        return {"error": f"Could not use the file: {exc}"}


def _export_category(client: Any, module: str, slug: str, path: str | None, overwrite: bool) -> dict[str, Any]:
    file_name = (re.sub(r"[^A-Za-z0-9._-]+", "-", slug).strip("-.") or "category")[:100] + ".zip"

    def link() -> dict[str, Any]:
        made = client.create_export_link(slug)
        url = _link_url(module, made["path"])
        return {
            "download_url": url,
            "expires_at": made["expires_at"],
            "command": f"curl -fsS -o '{file_name}' '{url}'",
            "note": "Works once, for 10 minutes. Give the person the link, or download it for them.",
        }

    def write() -> dict[str, Any]:
        if path:
            dest = Path(path).expanduser()
        else:
            downloads = Path.home() / "Downloads"
            dest = (downloads if downloads.is_dir() else Path.home()) / file_name
        dest = dest.absolute()
        if dest.suffix.lower() != ".zip":
            return {"error": "`path` must end in .zip"}
        if dest.exists() and not overwrite:
            return {"error": f"'{dest}' already exists: choose another `path` or pass overwrite=true"}
        client.export_category(slug, dest)
        return {"path": str(dest), "size_bytes": dest.stat().st_size}

    if HTTP_MODE:
        return {"error": _NO_FILES} if path else _category_call(f"cerebro-{module}", link)
    return _category_call(f"cerebro-{module}", write)


def _import_report(result: dict[str, Any]) -> dict[str, Any]:
    """The import's answer, bounded: what was rejected first."""
    items = sorted(result["items"], key=lambda i: i["action"] != "reject")
    report = {key: result[key] for key in ("dry_run", "category", "create", "replace", "skip", "reject")}
    report["items"] = [
        {key: item[key] for key in ("identifier", "code", "action", "reason") if item.get(key)}
        for item in items[:_REPORTED_ITEMS]
    ]
    if len(items) > _REPORTED_ITEMS:
        report["more_items"] = len(items) - _REPORTED_ITEMS
    return report


def _import_category(client: Any, module: str, path: str | None, options: dict[str, Any]) -> dict[str, Any]:
    def link() -> dict[str, Any]:
        made = client.create_import_link(**options)
        url = _link_url(module, made["path"])
        return {
            "upload_url": url,
            "method": "PUT",
            "expires_at": made["expires_at"],
            "command": f"curl -sS -X PUT -H 'Content-Type: application/zip' --data-binary @FILE.zip '{url}'",
            "dry_run": options["dry_run"],
            "note": "Works once, for 10 minutes. The answer to the upload is the import report."
            + (" Dry run: nothing is written." if options["dry_run"] else ""),
        }

    def read() -> dict[str, Any]:
        if not path:
            return {"error": "`path` of the .zip is required"}
        source = Path(path).expanduser()
        if source.suffix.lower() != ".zip" or not source.is_file():
            return {"error": "`path` must be an existing .zip file"}
        if source.stat().st_size > _MAX_ZIP_BYTES:
            return {"error": f"the file is larger than {_MAX_ZIP_BYTES // (1024 * 1024)} MB"}
        with source.open("rb") as handle:
            data = handle.read(_MAX_ZIP_BYTES + 1)
        if not data.startswith(b"PK"):
            return {"error": "that file is not a .zip"}
        return _import_report(client.import_category(data, **options))

    if HTTP_MODE:
        return {"error": _NO_FILES} if path else _category_call(f"cerebro-{module}", link)
    return _category_call(f"cerebro-{module}", read)


@_tool
def docs_export_category(slug: str, path: str | None = None, overwrite: bool = False) -> dict[str, Any]:
    """Exports a document category (what you can read) to a .zip for the person, without its
    content passing through you: returns a file path (local server) or a single-use download link.

    Args:
        path: .zip to write (local server only; default: Downloads or home).
    """
    return _export_category(_docs, "docs", slug, path, overwrite)


@_tool
def docs_import_category(
    path: str | None = None,
    slug: str | None = None,
    name: str | None = None,
    existing: Literal["skip", "replace"] = "skip",
    dry_run: bool = False,
) -> dict[str, Any]:
    """Imports a category export (.zip; do not open it yourself). Local server: reads `path`.
    Remote: returns a single-use upload link, whose answer is the report. Try dry_run first.

    Args:
        path: the .zip (local server only).
        slug: target category (default: the file's; created if missing).
        existing: `replace` overwrites yours (history kept); only if the person asks.
    """
    options = {"slug": slug, "name": name, "existing": existing, "dry_run": dry_run}
    return _import_category(_docs, "docs", path, options)


@_tool
def flow_export_category(slug: str, path: str | None = None, overwrite: bool = False) -> dict[str, Any]:
    """Exports a flow category to a .zip. Local server: writes `path`. Remote: returns a download link that
    works once, for 10 minutes, with no sign-in."""
    return _export_category(_flows, "flows", slug, path, overwrite)


@_tool
def flow_import_category(
    path: str | None = None,
    slug: str | None = None,
    name: str | None = None,
    code: str | None = None,
    existing: Literal["skip", "replace"] = "skip",
    dry_run: bool = False,
) -> dict[str, Any]:
    """Imports a flow category export (.zip), as docs_import_category does. Flows keep their
    number under the target's code.

    Args:
        code: code prefix of a new category (if the file's is taken).
    """
    options = {"slug": slug, "name": name, "code": code, "existing": existing, "dry_run": dry_run}
    return _import_category(_flows, "flows", path, options)


# =============================================================================== planner_*

_OPEN_STATUSES = ["pending", "in_progress", "blocked"]


def _planner_error(exc: Exception) -> dict[str, Any]:
    if isinstance(exc, CerebroConnectionError):
        return {"error": _connection_error_message("cerebro-planner", exc)}
    assert isinstance(exc, CerebroAPIError)
    if exc.status_code == 401:
        return {"error": _auth_error_message("cerebro-planner", exc)}
    if exc.status_code in (403, 404, 409, 422):
        return {"error": str(exc.detail)}
    return {"error": _http_error_message("cerebro-planner", exc)}


def _set_fields(**fields: Any) -> dict[str, Any]:
    """The arguments the model gave: "" is kept, it clears the field."""
    return {name: value for name, value in fields.items() if value is not None}


def _filled(item: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in item.items() if value not in (None, "", [], 0)}


def _done_of(progress: dict[str, int]) -> str:
    return f"{progress['done']}/{progress['total']}"


def _compact_project(project: dict[str, Any]) -> dict[str, Any]:
    # `excerpt` and `stage_count` are for the portal's cards: the tool keeps its short rows.
    left_out = ("id", "created_at", "updated_at", "excerpt", "stage_count")
    result = {key: value for key, value in project.items() if key not in left_out}
    result["progress"] = _done_of(project["progress"])
    current = project.get("current_stage")
    result["current_stage"] = current["name"] if current else None
    if "stages" in project:
        result["stages"] = [
            _filled({**{k: v for k, v in s.items() if k != "position"}, "progress": _done_of(s["progress"])})
            for s in project["stages"]
        ]
    return _filled(result)


def _compact_task(task: dict[str, Any], *, full: bool = False, in_project: bool = False) -> dict[str, Any]:
    keys = ["id", "title", "status", "blocked_reason", "start_date", "due_date", "start_time", "due_time", "timezone"]
    if full:
        keys += ["description", "completed_at", "created_by"]
    result = {key: task.get(key) for key in keys}
    result["stage"] = task["stage"]["name"]
    if not in_project:
        result["project"] = task["project"]["slug"]
    return _filled(result)


@_tool
def planner_projects(
    project: str | None = None, include_archived: bool = False, limit: int = 20, offset: int = 0
) -> dict[str, Any]:
    """Where the user's projects stand: tasks done/total, current stage, blocked and overdue. With
    `project`, its details and stages (id, state, dates) and its memory_context and docs_category:
    when working on it, search those first and save its decisions and documents there.

    Args:
        project: a project slug.
        include_archived: also list archived ones.
        limit: page size (max 100).
        offset: projects to skip.
    """
    try:
        if project is not None:
            return {"project": _compact_project(_planner.get_project(project))}
        page = _planner.list_projects(include_archived=include_archived, limit=limit, offset=offset)
    except (CerebroConnectionError, CerebroAPIError) as exc:
        return _planner_error(exc)
    return {"projects": [_compact_project(p) for p in page["items"]], "total": page["total"]}


@_tool
def planner_tasks(
    project: str | None = None,
    stage: str | None = None,
    status: list[str] | None = None,
    due: str | None = None,
    task_id: str | None = None,
    limit: int = 20,
    offset: int = 0,
) -> dict[str, Any]:
    """Tasks of one project or of all, soonest due first; open ones unless `status` says
    otherwise. With `task_id`, that task with its description.

    Args:
        project: a project slug.
        stage: stage name or id; needs `project`.
        status: any of pending, in_progress, blocked, done.
        due: "overdue", "this_week" or "none" (no due date).
        task_id: read one task.
        limit: page size (max 100).
        offset: tasks to skip.
    """
    try:
        if task_id is not None:
            return {"task": _compact_task(_planner.get_task(task_id), full=True)}
        page = _planner.list_tasks(
            project=project, stage=stage, status=status or _OPEN_STATUSES, due=due, limit=limit, offset=offset
        )
    except (CerebroConnectionError, CerebroAPIError) as exc:
        return _planner_error(exc)
    return {"tasks": [_compact_task(t, in_project=project is not None) for t in page["items"]], "total": page["total"]}


@_tool
def planner_create_project(
    slug: str,
    name: str,
    stages: list[str] | None = None,
    description: str | None = None,
    target_date: str | None = None,
    memory_context: str | None = None,
    docs_category: str | None = None,
) -> dict[str, Any]:
    """Creates a project, with its own memory context and document category. Only when none fits
    (see planner_projects).

    Args:
        slug: unique id, lowercase with hyphens; fixed.
        name: human-readable name.
        stages: stage names in order; tasks need at least one.
        description: what it is.
        target_date: YYYY-MM-DD.
        memory_context: link an existing context instead of its own; only if asked.
        docs_category: same, for the category.
    """
    fields = _set_fields(
        description=description, target_date=target_date, memory_context=memory_context, docs_category=docs_category
    )
    if stages:
        fields["stages"] = [{"name": stage} for stage in stages]
    try:
        return {"project": _compact_project(_planner.create_project(slug, name, **fields))}
    except (CerebroConnectionError, CerebroAPIError) as exc:
        return _planner_error(exc)


@_tool
def planner_update_project(
    slug: str,
    name: str | None = None,
    description: str | None = None,
    target_date: str | None = None,
    memory_context: str | None = None,
    docs_category: str | None = None,
    archived: bool | None = None,
    status: Literal["active", "paused", "done", "cancelled"] | None = None,
) -> dict[str, Any]:
    """Edits, archives or restores a project (creator or admin). Archived: left out of lists and
    read-only, with its own context and category; nothing is deleted.

    Args:
        slug: the project.
        name: new name.
        description: new text; "" clears it.
        target_date: YYYY-MM-DD; "" clears it.
        memory_context: another context's slug, "" unlinks; the project's own can't be replaced.
        docs_category: same, for the category.
        archived: true to archive, false to restore.
        status: informative.
    """
    fields = _set_fields(
        status=status,
        name=name,
        description=description,
        target_date=target_date,
        memory_context=memory_context,
        docs_category=docs_category,
    )
    if not fields and archived is None:
        return {"error": "give something to change."}
    try:
        result = None
        if archived is False:
            result = _planner.unarchive_project(slug)
        if fields:
            result = _planner.update_project(slug, **fields)
        if archived:
            result = _planner.archive_project(slug)
    except (CerebroConnectionError, CerebroAPIError) as exc:
        return _planner_error(exc)
    return {"project": _compact_project(result)}


@_tool
def planner_stage(
    project: str,
    stage_id: str | None = None,
    name: str | None = None,
    start_date: str | None = None,
    target_date: str | None = None,
    position: int | None = None,
    delete: bool = False,
    force: bool = False,
) -> dict[str, Any]:
    """Adds a stage (no `stage_id`), edits or deletes one. Project creator or admin.

    Args:
        project: project slug.
        stage_id: the stage to edit or delete (planner_projects).
        name: stage name; required to add.
        start_date: YYYY-MM-DD; "" clears it.
        target_date: YYYY-MM-DD; "" clears it.
        position: place among the stages, from 0.
        delete: delete the stage.
        force: with delete, also delete its tasks: confirm with the user first.
    """
    fields = _set_fields(name=name, start_date=start_date, target_date=target_date, position=position)
    if stage_id is None and (delete or name is None):
        return {"error": "give stage_id to delete a stage, or name to add one."}
    try:
        if delete:
            return _planner.delete_stage(project, stage_id, force=force)
        if stage_id is None:
            fields.pop("name")
            return {"project": _compact_project(_planner.add_stage(project, name, **fields))}
        return {"project": _compact_project(_planner.update_stage(project, stage_id, **fields))}
    except (CerebroConnectionError, CerebroAPIError) as exc:
        return _planner_error(exc)


@_tool
def planner_add_task(
    project: str,
    title: str,
    stage: str | None = None,
    description: str | None = None,
    status: str | None = None,
    blocked_reason: str | None = None,
    start_date: str | None = None,
    due_date: str | None = None,
    start_time: str | None = None,
    due_time: str | None = None,
    timezone: str | None = None,
) -> dict[str, Any]:
    """Adds a task to a project.

    Args:
        project: project slug.
        title: what has to be done.
        stage: stage name or id; the current stage if omitted.
        description: details (Markdown).
        status: pending (default), in_progress, blocked or done.
        blocked_reason: only with status "blocked".
        start_date: YYYY-MM-DD.
        due_date: YYYY-MM-DD.
        start_time: HH:MM; only if the user gave a time, else all day.
        due_time: HH:MM; same.
        timezone: the user's IANA zone (e.g. Europe/Madrid); required with a time.
    """
    fields = _set_fields(
        stage=stage,
        description=description,
        status=status,
        blocked_reason=blocked_reason,
        start_date=start_date,
        due_date=due_date,
        start_time=start_time,
        due_time=due_time,
        timezone=timezone,
    )
    try:
        return {"task": _compact_task(_planner.create_task(project, title, **fields))}
    except (CerebroConnectionError, CerebroAPIError) as exc:
        return _planner_error(exc)


@_tool
def planner_update_task(
    task_id: str,
    status: str | None = None,
    blocked_reason: str | None = None,
    title: str | None = None,
    description: str | None = None,
    stage: str | None = None,
    start_date: str | None = None,
    due_date: str | None = None,
    before_id: str | None = None,
    start_time: str | None = None,
    due_time: str | None = None,
    timezone: str | None = None,
) -> dict[str, Any]:
    """Updates a task; keep `status` current as work advances.

    Args:
        task_id: the task.
        status: pending, in_progress, blocked or done.
        blocked_reason: why it is blocked.
        title: new title.
        description: new details; "" clears them.
        stage: stage name or id.
        start_date: YYYY-MM-DD; "" clears it.
        due_date: YYYY-MM-DD; "" clears it.
        start_time: HH:MM; "" clears it (all day).
        due_time: HH:MM; "" clears it.
        timezone: the user's IANA zone; required with a time.
        before_id: reorder: put it above this task of the same column (only with status and
            blocked_reason).
    """
    others = _set_fields(
        title=title, description=description, stage=stage, start_date=start_date, due_date=due_date,
        start_time=start_time, due_time=due_time, timezone=timezone,
    )
    fields = {**others, **_set_fields(status=status, blocked_reason=blocked_reason)}
    if before_id is not None and others:
        return {"error": "before_id only goes with status and blocked_reason: change the rest in another call."}
    if before_id is None and not fields:
        return {"error": "give something to change."}
    try:
        if before_id is not None:
            task = _planner.move_task(task_id, status=status, before_id=before_id, blocked_reason=blocked_reason)
        else:
            task = _planner.update_task(task_id, **fields)
    except (CerebroConnectionError, CerebroAPIError) as exc:
        return _planner_error(exc)
    return {"task": _compact_task(task)}


@_tool
def planner_delete(task_id: str | None = None, project: str | None = None, force: bool = False) -> dict[str, Any]:
    """Deletes a task or a project. IRREVERSIBLE: confirm with the user; prefer archiving a
    project (planner_update_project). A project takes its own memory context and document
    category with it, including what others wrote: without `force` the error counts it.

    Args:
        task_id: a task.
        project: or a project slug (creator or admin).
        force: also delete the project's tasks, memories and documents.
    """
    if (task_id is None) == (project is None):
        return {"error": "give either task_id or project."}
    try:
        if task_id is not None:
            return _planner.delete_task(task_id)
        return _planner.delete_project(project, force=force)
    except (CerebroConnectionError, CerebroAPIError) as exc:
        return _planner_error(exc)


# =============================================================================== hooks_*

# How long hooks_run waits for a run before handing back its id.
_RUN_WAIT_SECONDS = 60.0


def _hooks_error(exc: Exception) -> dict[str, Any]:
    if isinstance(exc, CerebroConnectionError):
        return {"error": _connection_error_message("cerebro-hooks", exc)}
    assert isinstance(exc, CerebroAPIError)
    if exc.status_code == 401:
        return {"error": _auth_error_message("cerebro-hooks", exc)}
    if exc.status_code in (403, 404, 409, 422, 429):
        return {"error": str(exc.detail)}
    return {"error": _http_error_message("cerebro-hooks", exc)}


def _present(item: dict[str, Any]) -> dict[str, Any]:
    """Without what is empty (false and 0 say something here)."""
    return {key: value for key, value in item.items() if value is not None and value != "" and value != []}


@_tool
def hooks_list(hook: str | None = None, run_id: str | None = None) -> dict[str, Any]:
    """Scheduled hooks (webhooks and commands; administrators): schedule, next run, last status.
    With `hook`, its definition and latest runs; with `run_id` too, that run's output.

    Args:
        hook: name or id.
        run_id: a run of it.
    """
    try:
        if hook is None:
            return {"hooks": [_present(h) for h in _hooks.list_hooks()["items"]]}
        if run_id is not None:
            return {"run": _present(_hooks.get_run(hook, run_id))}
        found = _hooks.get_hook(hook)
        runs = _hooks.list_runs(hook, limit=5)["items"]
    except (CerebroConnectionError, CerebroAPIError) as exc:
        return _hooks_error(exc)
    return {"hook": _present(found), "runs": [_present(r) for r in runs]}


@_tool
def hooks_save(
    hook: str | None = None,
    name: str | None = None,
    cron: str | None = None,
    run_at: str | None = None,
    timezone: str | None = None,
    enabled: bool | None = None,
    url: str | None = None,
    method: str | None = None,
    headers: dict[str, str | None] | None = None,
    body: str | None = None,
    retries: int | None = None,
    command: str | None = None,
    script: str | None = None,
    args: list[str] | None = None,
    timeout_seconds: int | None = None,
    test: bool = False,
) -> dict[str, Any]:
    """Creates a hook, or changes the fields of `hook`. It runs unattended: confirm with the user
    what and when.

    Args:
        hook: name or id to change.
        name: required to create; else renames.
        cron: 5 fields; or `run_at`: one run (ISO 8601).
        timezone: IANA (default UTC).
        url: makes a webhook; `command`, or `script` with `args`: a command for the runner.
        headers: the whole set; null keeps a stored secret one (set secrets with the CLI).
        retries: 0-3, webhooks.
        test: run this definition once and save nothing.
    """
    fields = _set_fields(
        cron=cron, run_at=run_at, timezone=timezone, enabled=enabled, url=url, method=method, body=body,
        retries=retries, command=command, script=script, args=args, timeout_seconds=timeout_seconds,
    )  # fmt: skip
    if headers is not None:
        fields["headers"] = [
            {"name": key, "secret": True} if value is None else {"name": key, "value": value}
            for key, value in headers.items()
        ]
    if (test or hook is None) and not (url or command or script):
        return {"error": "give url (a webhook), or command or script (a command)."}
    kind = "webhook" if url else "command"
    try:
        if test:
            for unused in ("cron", "run_at", "timezone", "enabled"):
                fields.pop(unused, None)
            if hook is not None:
                fields["secrets_from"] = hook
            return {"result": _present(_hooks.test_hook(kind, **fields))}
        if hook is None:
            if name is None:
                return {"error": "name is required to create a hook."}
            return {"hook": _present(_hooks.create_hook(name, kind, **fields))}
        if name is not None:
            fields["name"] = name
        return {"hook": _present(_hooks.update_hook(hook, **fields))}
    except (CerebroConnectionError, CerebroAPIError) as exc:
        return _hooks_error(exc)


@_tool
def hooks_run(hook: str) -> dict[str, Any]:
    """Runs a saved hook now, even a disabled one, and waits up to a minute for its result (later: hooks_list).

    Args:
        hook: name or id.
    """
    try:
        run = _hooks.run_hook(hook)
        deadline = time.monotonic() + _RUN_WAIT_SECONDS
        while run["status"] == "running" and time.monotonic() < deadline:
            time.sleep(1)
            run = _hooks.get_run(hook, run["id"])
    except (CerebroConnectionError, CerebroAPIError) as exc:
        return _hooks_error(exc)
    return {"run": _present(run)}


@_tool
def hooks_delete(hook: str) -> dict[str, Any]:
    """Deletes a hook and its run history. IRREVERSIBLE: confirm with the user; to stop it, prefer
    hooks_save enabled=false.

    Args:
        hook: name or id.
    """
    try:
        return _hooks.delete_hook(hook)
    except (CerebroConnectionError, CerebroAPIError) as exc:
        return _hooks_error(exc)


@_tool
def hooks_script(name: str | None = None, content: str | None = None, delete: bool = False) -> dict[str, Any]:
    """Shell scripts of command hooks: no `name` lists them; `name` reads one; with `content`,
    uploads or replaces it (its hooks run the new one).

    Args:
        name: ends in `.sh`.
        content: the script (bash).
        delete: delete it (refused while a hook uses it).
    """
    if name is None and (delete or content is not None):
        return {"error": "give the name of the script."}
    try:
        if name is None:
            return {"scripts": [_present(s) for s in _hooks.list_scripts()["items"]]}
        if delete:
            return _hooks.delete_script(name)
        if content is None:
            return {"script": _present(_hooks.get_script(name))}
        try:
            saved = _hooks.create_script(name, content)
        except CerebroAPIError as exc:
            if exc.status_code != 409:
                raise
            saved = _hooks.replace_script(name, content)
    except (CerebroConnectionError, CerebroAPIError) as exc:
        return _hooks_error(exc)
    return {"script": _present(_without_body(saved, "content"))}


# =============================================================================== calendar_*


def _calendar_error(exc: Exception) -> dict[str, Any]:
    if isinstance(exc, CerebroConnectionError):
        return {"error": _connection_error_message("cerebro-calendar", exc)}
    assert isinstance(exc, CerebroAPIError)
    if exc.status_code == 401:
        return {"error": _auth_error_message("cerebro-calendar", exc)}
    if exc.status_code in (403, 404, 409, 422, 429):
        return {"error": str(exc.detail)}
    return {"error": _http_error_message("cerebro-calendar", exc)}


@_tool
def calendar_items(
    start: str | None = None,
    end: str | None = None,
    timezone: str | None = None,
    q: str | None = None,
    calendar_id: str | None = None,
    sources: list[str] | None = None,
    mine: bool = False,
    event_id: str | None = None,
) -> dict[str, Any]:
    """The user's events and visible task, project and stage dates in a range (hook runs for
    admins). With `event_id`, that event in full.

    Args:
        start: YYYY-MM-DD (default today); end: default 30 days later.
        timezone: the user's IANA zone.
        q: text to search.
        sources: event, external, task, project, stage, hook.
        mine: only their dates.
    """
    try:
        if event_id is not None:
            return {"event": _present(_calendar.get_event(event_id))}
        found = _calendar.list_items(
            start=start, end=end, timezone=timezone, q=q, calendar_id=calendar_id, sources=sources, mine=mine
        )
    except (CerebroConnectionError, CerebroAPIError) as exc:
        return _calendar_error(exc)
    unused = ("owner_user_id", "color", "calendar_id", "occurrence")
    result: dict[str, Any] = {
        "items": [_present({k: v for k, v in item.items() if k not in unused}) for item in found["items"]]
    }
    result.update({key: found[key] for key in ("truncated", "unavailable") if found.get(key)})
    return result


@_tool
def calendar_save(
    event_id: str | None = None,
    title: str | None = None,
    start: str | None = None,
    end: str | None = None,
    timezone: str | None = None,
    rrule: str | None = None,
    calendar_id: str | None = None,
    description: str | None = None,
    location: str | None = None,
    reminder_minutes: list[int] | None = None,
) -> dict[str, Any]:
    """Creates an event, or changes the given fields of `event_id` (a series changes whole; ""
    clears a field). Changing only `start` keeps the duration. Events not `editable` are read-only.

    Args:
        title, start: required to create. YYYY-MM-DD = all day; else ISO 8601.
        end: last day included, or end time.
        timezone: the user's IANA zone (default UTC).
        rrule: e.g. FREQ=WEEKLY;BYDAY=MO.
        calendar_id: default "My events".
    """
    fields = _set_fields(
        title=title, start=start, end=end, timezone=timezone, rrule=rrule, calendar_id=calendar_id,
        description=description, location=location, reminder_minutes=reminder_minutes,
    )  # fmt: skip
    try:
        if event_id is not None:
            return {"event": _present(_calendar.update_event(event_id, **fields))}
        if not title or not start:
            return {"error": "title and start are required to create an event."}
        return {"event": _present(_calendar.create_event(**fields))}
    except (CerebroConnectionError, CerebroAPIError) as exc:
        return _calendar_error(exc)


@_tool
def calendar_delete(event_id: str) -> dict[str, Any]:
    """Deletes an event or its whole series, also at a two-way provider. IRREVERSIBLE: confirm."""
    try:
        return _calendar.delete_event(event_id)
    except (CerebroConnectionError, CerebroAPIError) as exc:
        return _calendar_error(exc)


@_tool
def calendar_calendars(
    calendar_id: str | None = None,
    name: str | None = None,
    color: str | None = None,
    delete: bool = False,
    sync: bool = False,
) -> dict[str, Any]:
    """Lists calendars; `name` creates one; with `calendar_id`: rename, recolour, `sync` an
    external one, or `delete` it here with its events (IRREVERSIBLE: confirm). Import, feed: CLI.

    Args:
        color: #rrggbb.
    """
    fields = _set_fields(name=name, color=color)
    try:
        if calendar_id is None:
            if delete or sync:
                return {"error": "give the calendar_id."}
            if name is None:
                return {"calendars": [_present(c) for c in _calendar.list_calendars()["items"]]}
            return {"calendar": _present(_calendar.create_calendar(**fields))}
        if delete:
            return _calendar.delete_calendar(calendar_id)
        if sync:
            return {"calendar": _present(_calendar.sync_calendar(calendar_id))}
        if not fields:
            return {"calendar": _present(_calendar.get_calendar(calendar_id))}
        return {"calendar": _present(_calendar.update_calendar(calendar_id, **fields))}
    except (CerebroConnectionError, CerebroAPIError) as exc:
        return _calendar_error(exc)


# =============================================================================== memory_*


@_tool
def memory_search(
    query: str,
    context: str | None = None,
    type: str | None = None,  # noqa: A002 - nombre alineado con la API/plan_v2
    limit: int = 5,
    expand: bool = False,
    include_expired: bool = False,
) -> dict[str, Any]:
    """Searches saved memories (hybrid vector + full text). Use it before answering anything that may
    depend on what the user said before (preferences, decisions, facts about them or their
    projects). Every memory belongs to a "context" (project, client, life domain).

    Without `context` the server picks one if it clearly dominates. If not, it returns
    `ambiguous: true`, empty `results` and candidate contexts with short evidence in
    `scope_decision`: choose from the conversation or ask the user, then repeat with
    `context=<slug>`. The NEXT call that passes `context` records it as the answer, a lasting
    preference for similar queries.

    Args:
        query: natural-language question or text.
        context: context slug; omit if unknown.
        type: "semantic" (stable facts/preferences), "episodic" (one-off events), "procedural"
            (how-to) or "decision" (decision and its reason).
        limit: maximum results (default 5).
        expand: also return `related`, memories linked to the top results, NOT search matches
            (`cross_context: true` = from another context).
        include_expired: also expired short-term ones.
    """
    caller = _caller_key()

    try:
        extra = {"include_expired": True} if include_expired else {}
        data = _memory.search_memories(query, context=context, type=type, limit=limit, expand=expand, **extra)
    except CerebroConnectionError as exc:
        return {"error": _connection_error_message("cerebro-memory", exc)}
    except CerebroAPIError as exc:
        if exc.status_code == 401:
            return {"error": _auth_error_message("cerebro-memory", exc)}
        return {"error": _http_error_message("cerebro-memory", exc)}

    scope_decision = data.get("scope_decision", {})
    mode = scope_decision.get("mode")

    # Consume the pending slot in THIS call (whether it's used below or not) so it only
    # covers one following call - see docstring.
    pending_id = _last_disambiguation_ids.pop(caller, None)

    note: str | None = None
    if context and pending_id:
        try:
            _memory.resolve_disambiguation(pending_id, context)
            note = (
                f"Learned: this query was recorded as belonging to '{context}' "
                "-- similar questions will lean towards this context in the future."
            )
        except (CerebroConnectionError, CerebroAPIError):
            pass  # best-effort: do not lose the search result over this

    out: dict[str, Any] = {
        "results": [_compact_memory(m) for m in data.get("results", [])],
        "ambiguous": mode == "ambiguous",
    }
    if mode == "ambiguous":
        _last_disambiguation_ids[caller] = scope_decision.get("disambiguation_id")
        out["message"] = _AMBIGUOUS_MESSAGE
        out["scope_decision"] = {
            "mode": mode,
            "candidates": [_compact_candidate(c) for c in scope_decision.get("candidates") or []],
            "results_by_candidate": {
                slug: [_evidence(m) for m in memories]
                for slug, memories in (scope_decision.get("results_by_candidate") or {}).items()
            },
        }
    else:
        out["scope_decision"] = {k: v for k, v in (("mode", mode), ("context", scope_decision.get("context"))) if v}
    if note:
        out["note"] = note
    if expand:
        out["related"] = [_compact_neighbor(n) for n in data.get("related") or []]
    return out


@_tool
def memory_remember(
    content: str,
    context: str,
    type: str,  # noqa: A002
    title: str | None = None,
    importance: float | None = None,
    short_term: bool = False,
    expires_in_days: int | None = None,
    expires_at: str | None = None,
) -> dict[str, Any]:
    """Saves a fact, preference, decision (with its reason) or event worth keeping, not passing
    details. Documents go in docs_save; a changed fact goes in memory_update.

    NEVER put secrets in `content` (the API rejects them): save a reference like
    `secret://environment/name`.

    Args:
        content: 1-3 self-contained sentences.
        context: existing context slug (memory_contexts).
        type: "semantic", "episodic", "procedural" or "decision".
        title: short title (default: from content).
        importance: 0.0-1.0 (default 0.5).
        short_term: expires in 7 days.
        expires_in_days: expire after these days instead. Expired ones are hidden, not deleted.
        expires_at: or at this ISO 8601 moment, with time zone.
    """
    if type not in MEMORY_TYPES:
        return {"error": f"invalid type: '{type}'. Must be one of: {', '.join(MEMORY_TYPES)}."}

    try:
        extra: dict[str, Any] = {"short_term": True} if short_term else {}
        if expires_in_days is not None:
            extra["expires_in_days"] = expires_in_days
        if expires_at is not None:
            extra["expires_at"] = expires_at
        memory = _memory.create_memory(content, context, type, title=title, importance=importance, **extra)
    except CerebroConnectionError as exc:
        return {"error": _connection_error_message("cerebro-memory", exc)}
    except CerebroAPIError as exc:
        if exc.status_code == 401:
            return {"error": _auth_error_message("cerebro-memory", exc)}
        if exc.status_code == 422 and "unknown context" in str(exc.detail):
            try:
                contexts = _memory.list_contexts()
            except (CerebroConnectionError, CerebroAPIError):
                contexts = []
            return {
                "error": (
                    f"The context '{context}' does not exist. Available contexts:\n"
                    f"{_format_context_list(contexts)}\n\n"
                    "Pick one of these, or create it first with "
                    f"memory_create_context(slug='{context}', ...)."
                )
            }
        if exc.status_code == 422:
            return {"error": f"cerebro-memory rejected the memory (422): {exc.detail}"}
        return {"error": _http_error_message("cerebro-memory", exc)}

    return {"memory": memory}


@_tool
def memory_update(
    memory_id: str,
    content: str | None = None,
    title: str | None = None,
    type: str | None = None,
    importance: float | None = None,
    confidence: float | None = None,
    occurred_at: str | None = None,
    permanent: bool = False,
    expires_in_days: int | None = None,
    expires_at: str | None = None,
) -> dict[str, Any]:
    """Updates an outdated memory or its metadata (instead of saving a competing one). New
    `content` creates a new version with a new `id` (the old one is kept as "superseded"); other
    fields edit in place. Give at least one field.

    Args:
        memory_id: UUID of an active memory.
        content: the new content.
        title: new title.
        type: "semantic", "episodic", "procedural" or "decision".
        importance: 0.0-1.0.
        confidence: 0.0-1.0.
        occurred_at: ISO 8601, when the event happened.
        permanent: true stops it from expiring.
        expires_in_days: expire this many days from now.
        expires_at: or at this ISO 8601 moment, with time zone.
    """
    if type is not None and type not in MEMORY_TYPES:
        return {"error": f"invalid type: '{type}'. Must be one of: {', '.join(MEMORY_TYPES)}."}
    try:
        extra: dict[str, Any] = {"permanent": True} if permanent else {}
        if expires_in_days is not None:
            extra["expires_in_days"] = expires_in_days
        if expires_at is not None:
            extra["expires_at"] = expires_at
        memory = _memory.update_memory(
            memory_id, content, title=title, type=type, importance=importance, confidence=confidence,
            occurred_at=occurred_at, **extra,
        )
    except CerebroConnectionError as exc:
        return {"error": _connection_error_message("cerebro-memory", exc)}
    except CerebroAPIError as exc:
        if exc.status_code == 401:
            return {"error": _auth_error_message("cerebro-memory", exc)}
        if exc.status_code == 404:
            return {"error": f"No memory exists with id '{memory_id}'."}
        if exc.status_code == 409:
            return {"error": f"Could not update: {exc.detail}"}
        return {"error": _http_error_message("cerebro-memory", exc)}

    return {"memory": memory}


@_tool
def memory_forget(memory_id: str, hard: bool = False) -> dict[str, Any]:
    """Removes a memory from future searches, when the user asks to forget something or it became
    obsolete. By default it is archived (not lost). `hard=True` deletes it IRREVERSIBLY: only if
    the user asks for real deletion (e.g. something sensitive was saved by mistake).

    Args:
        memory_id: UUID of the memory.
        hard: delete irreversibly instead of archiving (default False).
    """
    try:
        return _memory.delete_memory(memory_id, hard=hard)
    except CerebroConnectionError as exc:
        return {"error": _connection_error_message("cerebro-memory", exc)}
    except CerebroAPIError as exc:
        if exc.status_code == 401:
            return {"error": _auth_error_message("cerebro-memory", exc)}
        if exc.status_code == 404:
            return {"error": f"No memory exists with id '{memory_id}'."}
        return {"error": _http_error_message("cerebro-memory", exc)}


@_tool
def memory_link(
    from_memory_id: str,
    to_memory_id: str,
    relation: str,
    note: str | None = None,
) -> dict[str, Any]:
    """Relates two current memories, so memory_related and memory_search(expand=True) find them
    together. To replace an outdated one use memory_update.

    Args:
        from_memory_id: UUID of the source memory.
        to_memory_id: UUID of a different memory.
        relation: "caused_by" (from was caused by to, e.g. decision -> its reason), "part_of"
            (e.g. procedure -> its project), "follows" (from happened after / because of to),
            "contradicts" (two active memories in conflict) or "relates_to" (only if no other fits).
        note: optional reason.
    """
    try:
        edge = _memory.create_edge(from_memory_id, to_memory_id, relation, note=note)
    except CerebroConnectionError as exc:
        return {"error": _connection_error_message("cerebro-memory", exc)}
    except CerebroAPIError as exc:
        if exc.status_code == 401:
            return {"error": _auth_error_message("cerebro-memory", exc)}
        if exc.status_code == 404:
            return {"error": f"cerebro-memory could not find one of the two memories: {exc.detail}"}
        if exc.status_code == 409:
            return {"error": f"That relation already exists: {exc.detail}"}
        if exc.status_code == 422:
            return {"error": f"Invalid data: {exc.detail}"}
        return {"error": _http_error_message("cerebro-memory", exc)}

    return {"edge": edge}


@_tool
def memory_related(memory_id: str, relation: str | None = None) -> dict[str, Any]:
    """Lists the memories directly connected to one, in both directions: memory_link relations and
    the version chain ("supersedes", marked `virtual`). `direction` is "outgoing" when
    `memory_id` is the source of the relation.

    Args:
        memory_id: UUID of the memory.
        relation: optional filter: "relates_to", "caused_by", "part_of", "contradicts",
            "follows" or "supersedes".
    """
    try:
        data = _memory.get_related(memory_id, relation=relation)
    except CerebroConnectionError as exc:
        return {"error": _connection_error_message("cerebro-memory", exc)}
    except CerebroAPIError as exc:
        if exc.status_code == 401:
            return {"error": _auth_error_message("cerebro-memory", exc)}
        if exc.status_code == 404:
            return {"error": f"No memory exists with id '{memory_id}'."}
        if exc.status_code == 422:
            return {"error": f"invalid relation: {exc.detail}"}
        return {"error": _http_error_message("cerebro-memory", exc)}

    return {"related": [_compact_neighbor(n) for n in data.get("related", [])]}


@_tool
def memory_timeline(
    context: str | None = None,
    from_date: str | None = None,
    to_date: str | None = None,
    limit: int = 50,
) -> dict[str, Any]:
    """Events ("episodic") and decisions by date, most recent first: for "what happened / what was
    decided lately or between two dates". For a search by topic use memory_search.

    Args:
        context: context slug (default: all contexts).
        from_date: ISO 8601 date or date-time, inclusive lower bound.
        to_date: same, upper bound.
        limit: maximum items (default 50).
    """
    try:
        data = _memory.get_timeline(context=context, from_date=from_date, to_date=to_date, limit=limit)
    except CerebroConnectionError as exc:
        return {"error": _connection_error_message("cerebro-memory", exc)}
    except CerebroAPIError as exc:
        if exc.status_code == 401:
            return {"error": _auth_error_message("cerebro-memory", exc)}
        if exc.status_code == 422:
            return {"error": f"cerebro-memory rejected the query: {exc.detail}"}
        return {"error": _http_error_message("cerebro-memory", exc)}

    return {"items": [_compact_memory(m) for m in data.get("items", [])]}


@_tool
def memory_contexts(include_archived: bool = False) -> dict[str, Any]:
    """Lists the memory contexts (slug, kind, description). Call it before memory_remember or
    memory_create_context if you don't know which context applies.

    Args:
        include_archived: also list archived ones (they have `archived_at`).
    """
    try:
        contexts = _memory.list_contexts(include_archived=True) if include_archived else _memory.list_contexts()
    except CerebroConnectionError as exc:
        return {"error": _connection_error_message("cerebro-memory", exc)}
    except CerebroAPIError as exc:
        if exc.status_code == 401:
            return {"error": _auth_error_message("cerebro-memory", exc)}
        return {"error": _http_error_message("cerebro-memory", exc)}

    return {"contexts": [_without_archive_date(c) for c in contexts]}


@_tool
def memory_create_context(
    slug: str,
    name: str,
    kind: str,
    description: str | None = None,
    expires_in_days: int | None = None,
    expires_at: str | None = None,
) -> dict[str, Any]:
    """Creates a memory context (project, client or life domain). Only when no existing one fits
    (check memory_contexts first).

    Args:
        slug: unique id, lowercase with hyphens.
        name: human-readable name.
        kind: e.g. "project", "client", "domain".
        description: what belongs here (guides scoping).
        expires_in_days: only for a temporary context; once expired it counts as archived.
        expires_at: or at this ISO 8601 moment, with time zone.
    """
    try:
        expiry = {"expires_in_days": expires_in_days, "expires_at": expires_at}
        context = _memory.create_context(
            slug, name, kind, description=description, **{k: v for k, v in expiry.items() if v is not None}
        )
    except CerebroConnectionError as exc:
        return {"error": _connection_error_message("cerebro-memory", exc)}
    except CerebroAPIError as exc:
        if exc.status_code == 401:
            return {"error": _auth_error_message("cerebro-memory", exc)}
        if exc.status_code == 409:
            return {"error": str(exc.detail)}
        return {"error": _http_error_message("cerebro-memory", exc)}

    return {"context": _without_archive_date(context)}


@_tool
def memory_update_context(
    slug: str,
    name: str | None = None,
    kind: str | None = None,
    description: str | None = None,
    archived: bool | None = None,
    expires_in_days: int | None = None,
    expires_at: str | None = None,
    permanent: bool = False,
) -> dict[str, Any]:
    """Edits, archives or restores a context (the slug never changes); give at least one field.
    Descriptions guide automatic scoping. Archiving (only when the user asks) hides it and blocks
    new or edited memories; nothing is deleted and naming it still returns them. Creator or admin
    only: on that error, tell the user.

    Args:
        slug: existing context.
        name: new name.
        kind: e.g. "project", "domain", "person", "org".
        description: new description.
        archived: true archives, false restores (an expired one becomes permanent).
        expires_in_days: expire (count as archived) this many days from now.
        expires_at: or at this ISO 8601 moment, with time zone.
        permanent: true removes the expiry.
    """
    try:
        if archived is False:  # restore first, so the edit below finds it active
            context = _memory.unarchive_context(slug)
        expiry: dict[str, Any] = {"permanent": True} if permanent else {}
        if expires_in_days is not None:
            expiry["expires_in_days"] = expires_in_days
        if expires_at is not None:
            expiry["expires_at"] = expires_at
        if name is not None or kind is not None or description is not None or expiry or archived is None:
            context = _memory.update_context(slug, name=name, kind=kind, description=description, **expiry)
        if archived is True:
            context = _memory.archive_context(slug)
    except CerebroConnectionError as exc:
        return {"error": _connection_error_message("cerebro-memory", exc)}
    except CerebroAPIError as exc:
        if exc.status_code == 401:
            return {"error": _auth_error_message("cerebro-memory", exc)}
        if exc.status_code == 404:
            return {"error": f"No context exists with slug '{slug}'."}
        return {"error": _http_error_message("cerebro-memory", exc)}

    return {"context": _without_archive_date(context)}


@_tool
def memory_delete_context(slug: str, force: bool = False) -> dict[str, Any]:
    """Permanently deletes a context. Admin-only and IRREVERSIBLE. Without `force` it fails if the
    context still has memories. `force=True` also hard-deletes every memory in it and their
    relations: only when the user explicitly asked for that, after confirming how many memories
    it holds.

    Args:
        slug: context to delete.
        force: also delete its memories (default False).
    """
    try:
        return _memory.delete_context(slug, force=force)
    except CerebroConnectionError as exc:
        return {"error": _connection_error_message("cerebro-memory", exc)}
    except CerebroAPIError as exc:
        if exc.status_code == 401:
            return {"error": _auth_error_message("cerebro-memory", exc)}
        if exc.status_code == 404:
            return {"error": f"No context exists with slug '{slug}'."}
        if exc.status_code == 409:
            return {"error": f"Context '{slug}' still has memories; pass force=True to delete them too. ({exc.detail})"}
        return {"error": _http_error_message("cerebro-memory", exc)}


def _compaction_item(item: dict[str, Any]) -> dict[str, Any]:
    out = {k: item[k] for k in ("id", "type", "title", "content", "importance", "owner") if item.get(k) is not None}
    if item["content"].startswith(out.get("title", "").rstrip("…")):
        out.pop("title", None)  # derived from the content
    out["date"] = (item.get("occurred_at") or item["created_at"])[:10]
    return out


@_tool
def memory_compact(
    context: str,
    summaries: list[dict[str, Any]] | None = None,
    apply: bool = False,
    undo: str | None = None,
    after: str | None = None,
) -> dict[str, Any]:
    """Replaces many memories of a context with a few summaries you write. ONLY when the user asks.
    With just `context`, reads the memories you may change, in batches; with `summaries`, previews;
    show before/after and, once confirmed, repeat with `apply=true`. Replaced ones are kept as
    superseded; `undo` reverts.

    Args:
        context: context slug.
        summaries: [{content, type, replaces: [ids], title?, importance?}]. Keep every fact and
            decision (with its reason) that still holds.
        apply: false (default) only previews.
        undo: compaction_id to revert.
        after: `next` of the previous batch.
    """
    try:
        if undo:
            return _memory.undo_compaction(context, undo)
        if summaries:
            return _memory.compact(context, summaries, dry_run=not apply)
        batch = _memory.compaction_batch(context, after=after)
    except CerebroConnectionError as exc:
        return {"error": _connection_error_message("cerebro-memory", exc)}
    except CerebroAPIError as exc:
        if exc.status_code == 401:
            return {"error": _auth_error_message("cerebro-memory", exc)}
        return {"error": _http_error_message("cerebro-memory", exc)}

    out = {"total": batch["total"], "chars": batch["chars"], "items": [_compaction_item(i) for i in batch["items"]]}
    if batch.get("next"):
        out["next"] = batch["next"]
    if batch.get("compactions"):
        out["compactions"] = batch["compactions"]
    return out


@_tool
def memory_stats() -> dict[str, Any]:
    """Counts of memories per context, how ambiguous searches got resolved, and the learned
    context preferences, all limited to what the caller can read.
    """
    try:
        stats = _memory.get_stats()
    except CerebroConnectionError as exc:
        return {"error": _connection_error_message("cerebro-memory", exc)}
    except CerebroAPIError as exc:
        if exc.status_code == 401:
            return {"error": _auth_error_message("cerebro-memory", exc)}
        return {"error": _http_error_message("cerebro-memory", exc)}

    return {"stats": stats}


# =============================================================================== docs_*


@_tool
def docs_create_category(
    slug: str, name: str, description: str | None = None, hidden: bool = False, locked: bool = False
) -> dict[str, Any]:
    """Creates a document category, only when no existing one fits (docs_categories).

    Args:
        slug: unique id, lowercase with hyphens.
        name: human-readable name.
        description: what belongs in it.
        hidden: left out of category listings, docs_list and unfiltered docs_search (reachable by
            exact slug), for internal reference material.
        locked: requires `hidden`; hidden FOREVER, nobody can reveal it: only for what must never
            be browsable.
    """
    try:
        category = _docs.create_category(slug, name, description=description, hidden=hidden, locked=locked)
    except CerebroConnectionError as exc:
        return {"error": _connection_error_message("cerebro-docs", exc)}
    except CerebroAPIError as exc:
        if exc.status_code == 401:
            return {"error": _auth_error_message("cerebro-docs", exc)}
        if exc.status_code == 409:
            return {"error": str(exc.detail)}
        if exc.status_code == 422:
            return {"error": str(exc.detail)}
        return {"error": _http_error_message("cerebro-docs", exc)}

    return {"category": category}


@_tool
def docs_categories(include_archived: bool = False) -> dict[str, Any]:
    """Lists the document categories with descriptions. Call it before docs_save if you don't know
    which category to use.

    Args:
        include_archived: also list archived ones (they have `archived_at`).
    """
    try:
        categories = _docs.list_categories(include_archived=True) if include_archived else _docs.list_categories()
    except CerebroConnectionError as exc:
        return {"error": _connection_error_message("cerebro-docs", exc)}
    except CerebroAPIError as exc:
        if exc.status_code == 401:
            return {"error": _auth_error_message("cerebro-docs", exc)}
        return {"error": _http_error_message("cerebro-docs", exc)}

    return {"categories": [_without_archive_date(c) for c in categories]}


@_tool
def docs_save(title: str, content: str, category: str, slug: str | None = None) -> dict[str, Any]:
    """Saves a NEW Markdown document, complete and untruncated (guides, runbooks, long notes); for
    distilled facts use memory_remember. Never overwrites: if the slug exists in the category it
    fails and points to the existing document (use docs_update).

    Args:
        title: document title.
        content: the full Markdown.
        category: slug of an existing category (see docs_categories).
        slug: optional path id (`/{category}/{slug}`), generated from the title if omitted.
    """
    try:
        document = _docs.create_document(title, content, category, slug=slug)
    except CerebroConnectionError as exc:
        return {"error": _connection_error_message("cerebro-docs", exc)}
    except CerebroAPIError as exc:
        if exc.status_code == 401:
            return {"error": _auth_error_message("cerebro-docs", exc)}
        if exc.status_code == 404:
            try:
                categories = _docs.list_categories()
            except (CerebroConnectionError, CerebroAPIError):
                categories = []
            return {
                "error": (
                    f"The category '{category}' does not exist. Available categories:\n"
                    f"{_format_category_list(categories)}\n\n"
                    "Pick one of these, or create it first with "
                    f"docs_create_category(slug='{category}', ...)."
                )
            }
        if exc.status_code == 409:
            return {"error": str(exc.detail)}
        return {"error": _http_error_message("cerebro-docs", exc)}

    return {"document": _without_body(document, "content")}


@_tool
def docs_get(category: str, slug: str, section: str | None = None, full: bool = False) -> dict[str, Any]:
    """Reads a document by exact path `/{category}/{slug}` (vague reference: docs_search). Over 12,000
    characters with headings, it returns an `outline` (headings and sizes) without `content`: then
    pass `section` or `full=True`. An `alert` means the path was renamed: fix it wherever you saved it.

    Args:
        category: category slug.
        slug: document slug.
        section: heading text; only that section with its subsections.
        full: the whole content whatever its size.
    """
    try:
        if section is not None:
            document = _docs.get_document(category, slug, section=section)
        elif full:
            document = _docs.get_document(category, slug)
        else:
            document = _docs.get_document(category, slug, view="outline")
            if "outline" in document and (document["size_chars"] <= _FULL_DOCUMENT_CHARS or not document["outline"]):
                document = _docs.get_document(category, slug)
    except CerebroConnectionError as exc:
        return {"error": _connection_error_message("cerebro-docs", exc)}
    except CerebroAPIError as exc:
        if exc.status_code == 401:
            return {"error": _auth_error_message("cerebro-docs", exc)}
        # With `section`, a 404/409 can be about the heading: the API's detail lists the valid ones.
        if section is not None and exc.status_code in (404, 409) and exc.detail != "document not found":
            return {"error": str(exc.detail)}
        if exc.status_code == 404:
            return {"error": f"No document exists at '{category}/{slug}'."}
        return {"error": _http_error_message("cerebro-docs", exc)}

    result: dict[str, Any] = {"document": document}
    if "outline" in document:
        result["note"] = "Long document: outline only. Call docs_get again with section=<heading> or full=True."

    redirected_from = document.get("redirected_from")
    if redirected_from:
        # The real document always wins over a redirect -- this only happens when
        # '{category}/{slug}' no longer has a direct match. The alert is DIRECTED AT
        # THE MODEL, not just informational: it must stop using the old path from now
        # on and, if it had it saved in a memory or document, correct it there
        # too -- not just report it to the user.
        return {
            "alert": (
                f"NOTICE: the path '{category}/{slug}' you asked for no longer exists -- this document was moved to "
                f"'{document['category']}/{document['slug']}'. Do not use the old path from now "
                "on; if you had it saved in a memory or another document, update it to the new one "
                "before finishing."
            ),
            **result,
        }

    return result


@_tool
def docs_search(query: str, category: str | None = None, limit: int = 20, offset: int = 0) -> dict[str, Any]:
    """Full-text search over titles and content, for when you don't know the exact path (else
    docs_get). Returns summaries with an excerpt, not content; archived documents are left out
    (docs_list_archived). Ignores accents and Spanish plurals; if no document has every word,
    returns those with at least half. Quotes, -word and `or` are strict.

    Args:
        query: text to search.
        category: category slug.
        limit: page size (default 20, max 100).
        offset: results to skip.
    """
    try:
        documents = _docs.list_documents(category=category, q=query, limit=limit, offset=offset, view="summary")
    except CerebroConnectionError as exc:
        return {"error": _connection_error_message("cerebro-docs", exc)}
    except CerebroAPIError as exc:
        if exc.status_code == 401:
            return {"error": _auth_error_message("cerebro-docs", exc)}
        if exc.status_code == 403:
            return {"error": f"You do not have access to the category '{category}'."}
        return {"error": _http_error_message("cerebro-docs", exc)}

    return {"documents": documents}


@_tool
def docs_list(category: str | None = None, limit: int = 20, offset: int = 0) -> dict[str, Any]:
    """Lists document summaries (no content), most recently updated first, excluding archived ones.
    To find by text use docs_search.

    Args:
        category: optional category slug.
        limit: page size (default 20, max 100).
        offset: results to skip.
    """
    try:
        documents = _docs.list_documents(category=category, limit=limit, offset=offset, view="summary")
    except CerebroConnectionError as exc:
        return {"error": _connection_error_message("cerebro-docs", exc)}
    except CerebroAPIError as exc:
        if exc.status_code == 401:
            return {"error": _auth_error_message("cerebro-docs", exc)}
        if exc.status_code == 403:
            return {"error": f"You do not have access to the category '{category}'."}
        return {"error": _http_error_message("cerebro-docs", exc)}

    return {"documents": documents}


@_tool
def docs_update(document_id: str, title: str, content: str, category: str, slug: str | None = None) -> dict[str, Any]:
    """Replaces an ENTIRE document, optionally moving it to another category. `content` is the whole
    new text: read it first with docs_get(..., full=True). To change one section use
    docs_patch_section. The previous version is kept in docs_history.

    Args:
        document_id: UUID of the document.
        title: new title.
        content: complete new Markdown.
        category: destination category slug (must exist).
        slug: new slug; omit to keep the current one.
    """
    try:
        document = _docs.update_document(document_id, title, content, category, slug=slug)
    except CerebroConnectionError as exc:
        return {"error": _connection_error_message("cerebro-docs", exc)}
    except CerebroAPIError as exc:
        if exc.status_code == 401:
            return {"error": _auth_error_message("cerebro-docs", exc)}
        if exc.status_code == 404:
            return {"error": str(exc.detail)}
        if exc.status_code == 409:
            return {"error": str(exc.detail)}
        return {"error": _http_error_message("cerebro-docs", exc)}

    return {"document": _without_body(document, "content")}


@_tool
def docs_patch_section(
    document_id: str,
    heading: str,
    operation: str,
    body: str = "",
    create_if_missing: bool = False,
    new_heading_level: int = 2,
) -> dict[str, Any]:
    """Edits one section (a heading with its subsections) without resending the rest of the
    document. docs_history keeps the old version.

    Args:
        document_id: UUID of the document.
        heading: exact text, without `#`. A duplicated one fails; so does a missing one without
            `create_if_missing`.
        operation: "replace" (section body; the heading stays), "append" (end of the body),
            "insert_after" / "insert_before" (`body` as a sibling block around the whole section),
            "delete" (whole section with its heading; `body` ignored).
        body: Markdown to write.
        create_if_missing: add the section at the end if the heading does not exist (not for
            "delete").
        new_heading_level: 1-6, level of a section created that way (default 2).
    """
    if operation not in SECTION_OPERATIONS:
        return {"error": f"invalid operation: '{operation}'. Must be one of: {', '.join(SECTION_OPERATIONS)}."}

    try:
        document = _docs.patch_section(
            document_id,
            heading,
            operation,
            body=body,
            create_if_missing=create_if_missing,
            new_heading_level=new_heading_level,
        )
    except CerebroConnectionError as exc:
        return {"error": _connection_error_message("cerebro-docs", exc)}
    except CerebroAPIError as exc:
        if exc.status_code == 401:
            return {"error": _auth_error_message("cerebro-docs", exc)}
        if exc.status_code == 404:
            return {"error": str(exc.detail)}
        if exc.status_code == 409:
            return {"error": str(exc.detail)}
        if exc.status_code == 422:
            return {"error": str(exc.detail)}
        return {"error": _http_error_message("cerebro-docs", exc)}

    return {"document": _without_body(document, "content")}


@_tool
def docs_delete(document_id: str) -> dict[str, Any]:
    """Deletes a document and its whole version history. IRREVERSIBLE: use only when the user
    explicitly asks to delete; to take it out of circulation use docs_archive. If unsure which
    they want, confirm before calling either.

    Args:
        document_id: UUID of the document.
    """
    try:
        return _docs.delete_document(document_id)
    except CerebroConnectionError as exc:
        return {"error": _connection_error_message("cerebro-docs", exc)}
    except CerebroAPIError as exc:
        if exc.status_code == 401:
            return {"error": _auth_error_message("cerebro-docs", exc)}
        if exc.status_code == 404:
            return {"error": f"No document exists with id '{document_id}'."}
        return {"error": _http_error_message("cerebro-docs", exc)}


def _set_docs_archived(document_id: str | None, category: str | None, archived: bool) -> dict[str, Any]:
    if (document_id is None) == (category is None):
        return {"error": "give either document_id or category."}
    try:
        if category is not None:
            change = _docs.archive_category if archived else _docs.unarchive_category
            return {"category": _without_archive_date(change(category))}
        change = _docs.archive_document if archived else _docs.unarchive_document
        document = change(document_id)
    except CerebroConnectionError as exc:
        return {"error": _connection_error_message("cerebro-docs", exc)}
    except CerebroAPIError as exc:
        if exc.status_code == 401:
            return {"error": _auth_error_message("cerebro-docs", exc)}
        if exc.status_code == 404:
            what = f"category with slug '{category}'" if category is not None else f"document with id '{document_id}'"
            return {"error": f"No {what} exists."}
        if exc.status_code in (403, 409):
            return {"error": str(exc.detail)}
        return {"error": _http_error_message("cerebro-docs", exc)}

    return {"document": _without_body(document, "content")}


@_tool
def docs_archive(document_id: str | None = None, category: str | None = None) -> dict[str, Any]:
    """Archives a document or a whole category (reversible with docs_unarchive): hidden from lists
    and search, still readable with docs_get. A category also takes no new or edited documents,
    and only its creator or an admin can archive it. Prefer it over docs_delete.

    Args:
        document_id: UUID of one document.
        category: or a category slug.
    """
    return _set_docs_archived(document_id, category, True)


@_tool
def docs_unarchive(document_id: str | None = None, category: str | None = None) -> dict[str, Any]:
    """Restores an archived document or category.

    Args:
        document_id: UUID of one document.
        category: or a category slug.
    """
    return _set_docs_archived(document_id, category, False)


@_tool
def docs_list_archived(category: str | None = None, limit: int = 20, offset: int = 0) -> dict[str, Any]:
    """Lists archived documents as summaries (docs_list/docs_search never show them).

    Args:
        category: optional category slug.
        limit: page size (default 20, max 100).
        offset: results to skip.
    """
    try:
        documents = _docs.list_archived_documents(category=category, limit=limit, offset=offset, view="summary")
    except CerebroConnectionError as exc:
        return {"error": _connection_error_message("cerebro-docs", exc)}
    except CerebroAPIError as exc:
        if exc.status_code == 401:
            return {"error": _auth_error_message("cerebro-docs", exc)}
        if exc.status_code == 403:
            return {"error": f"You do not have access to the category '{category}'."}
        return {"error": _http_error_message("cerebro-docs", exc)}

    return {"documents": documents}


@_tool
def docs_history(document_id: str, version: int | None = None) -> dict[str, Any]:
    """Previous versions of a document (saved before each docs_update/docs_patch_section), newest
    first, without content. Read-only: to restore one, read it with `version` and save its
    content with docs_update.

    Args:
        document_id: UUID of the document.
        version: a `version_number`; returns only that version, with `content`.
    """
    try:
        if version is None:
            versions = _docs.get_document_versions(document_id, view="summary")
        else:
            versions = _docs.get_document_versions(document_id, version=version)
    except CerebroConnectionError as exc:
        return {"error": _connection_error_message("cerebro-docs", exc)}
    except CerebroAPIError as exc:
        if exc.status_code == 401:
            return {"error": _auth_error_message("cerebro-docs", exc)}
        if exc.status_code == 404:
            if version is not None and exc.detail != "document not found":
                return {"error": str(exc.detail)}
            return {"error": f"No document exists with id '{document_id}'."}
        return {"error": _http_error_message("cerebro-docs", exc)}

    return {"versions": versions}


# =============================================================================== flow_*


@_tool
def flow_create_category(slug: str, code: str, name: str, description: str | None = None) -> dict[str, Any]:
    """Creates a flow category (separate from document categories). Its `code` prefixes flow ids:
    code "INC" gives "INC-1", "INC-2"...

    Args:
        slug: unique id, lowercase with hyphens.
        code: unique short uppercase prefix.
        name: human-readable name.
        description: what processes belong here.
    """
    try:
        category = _flows.create_category(slug, code, name, description=description)
    except CerebroConnectionError as exc:
        return {"error": _connection_error_message("cerebro-flows", exc)}
    except CerebroAPIError as exc:
        if exc.status_code == 401:
            return {"error": _auth_error_message("cerebro-flows", exc)}
        if exc.status_code == 409:
            if "reserved" in str(exc.detail):
                return {"error": str(exc.detail)}
            return {"error": f"A category with slug '{slug}' or code '{code}' already exists."}
        return {"error": _http_error_message("cerebro-flows", exc)}

    return {"category": category}


@_tool
def flow_categories(include_archived: bool = False) -> dict[str, Any]:
    """Lists the flow categories and their `code`. Call it before flow_save if you don't know which
    category applies.

    Args:
        include_archived: also list archived ones (they have `archived_at`).
    """
    try:
        categories = _flows.list_categories(include_archived=True) if include_archived else _flows.list_categories()
    except CerebroConnectionError as exc:
        return {"error": _connection_error_message("cerebro-flows", exc)}
    except CerebroAPIError as exc:
        if exc.status_code == 401:
            return {"error": _auth_error_message("cerebro-flows", exc)}
        return {"error": _http_error_message("cerebro-flows", exc)}

    return {"categories": [_without_archive_date(c) for c in categories]}


@_tool
def flow_validate(yaml_content: str) -> dict[str, Any]:
    """Validates a flow YAML WITHOUT saving it, with the same checks as flow_save/flow_update
    (every `next`/`branches`/`checkpoint.on_reject` points to an existing step, each step has
    exactly the `next`/`branches`/`terminal: true` its type requires, etc.). Use it while
    drafting; it returns the first problem found.

    Args:
        yaml_content: the complete YAML.
    """
    try:
        _flows.validate_flow(yaml_content)
    except CerebroConnectionError as exc:
        return {"error": _connection_error_message("cerebro-flows", exc)}
    except CerebroAPIError as exc:
        if exc.status_code == 401:
            return {"error": _auth_error_message("cerebro-flows", exc)}
        if exc.status_code == 422:
            return {"error": str(exc.detail)}
        return {"error": _http_error_message("cerebro-flows", exc)}

    return {"valid": True}


@_tool
def flow_save(category: str, yaml_content: str, code: str | None = None) -> dict[str, Any]:
    """Saves a NEW flow (validated like flow_validate). To change an existing one use flow_update.

    Args:
        category: slug of an existing category (see flow_categories).
        yaml_content: the complete YAML.
        code: optional id, only as "{category-code}-{n}"; generated if omitted (preferred).
    """
    try:
        flow = _flows.create_flow(category, yaml_content, code=code)
    except CerebroConnectionError as exc:
        return {"error": _connection_error_message("cerebro-flows", exc)}
    except CerebroAPIError as exc:
        if exc.status_code == 401:
            return {"error": _auth_error_message("cerebro-flows", exc)}
        if exc.status_code == 404:
            try:
                categories = _flows.list_categories()
            except (CerebroConnectionError, CerebroAPIError):
                categories = []
            return {
                "error": (
                    f"The category '{category}' does not exist. Available categories:\n"
                    f"{_format_category_list(categories)}\n\n"
                    f"Pick one of these, or create it first with flow_create_category(slug='{category}', ...)."
                )
            }
        if exc.status_code in (409, 422):
            return {"error": str(exc.detail)}
        return {"error": _http_error_message("cerebro-flows", exc)}

    return {"flow": _without_body(flow, "yaml_content")}


@_tool
def flow_get(code: str) -> dict[str, Any]:
    """Reads a flow's full definition (YAML), to inspect or edit it. NEVER use it to execute a flow:
    that is flow_start/flow_next.

    Args:
        code: flow id, e.g. "INC-22".
    """
    try:
        flow = _flows.get_flow(code)
    except CerebroConnectionError as exc:
        return {"error": _connection_error_message("cerebro-flows", exc)}
    except CerebroAPIError as exc:
        if exc.status_code == 401:
            return {"error": _auth_error_message("cerebro-flows", exc)}
        if exc.status_code == 404:
            return {"error": f"No flow exists with code '{code}'."}
        return {"error": _http_error_message("cerebro-flows", exc)}

    return {"flow": flow}


@_tool
def flow_diagram(code: str, version: int | None = None) -> dict[str, Any]:
    """Mermaid flowchart of a flow, to show or review it with a person. NOT for executing it (use
    flow_start/flow_next).

    Args:
        code: flow id, e.g. "INC-22".
        version: saved version number (default: current).
    """
    try:
        return _flows.get_flow_diagram(code, version=version)
    except CerebroConnectionError as exc:
        return {"error": _connection_error_message("cerebro-flows", exc)}
    except CerebroAPIError as exc:
        if exc.status_code == 401:
            return {"error": _auth_error_message("cerebro-flows", exc)}
        if exc.status_code == 404:
            what = f"flow '{code}'" if version is None else f"version {version} of flow '{code}'"
            return {"error": f"No {what} exists."}
        return {"error": _http_error_message("cerebro-flows", exc)}


@_tool
def flow_list(
    category: str | None = None, limit: int = 20, offset: int = 0, include_archived: bool = False
) -> dict[str, Any]:
    """Lists flow definitions (summaries, no YAML), most recent first.

    Args:
        category: optional category slug.
        limit: page size (default 20, max 100).
        offset: results to skip.
        include_archived: also list archived flows.
    """
    try:
        extra = {"include_archived": True} if include_archived else {}
        flows = _flows.list_flows(category=category, limit=limit, offset=offset, view="summary", **extra)
    except CerebroConnectionError as exc:
        return {"error": _connection_error_message("cerebro-flows", exc)}
    except CerebroAPIError as exc:
        if exc.status_code == 401:
            return {"error": _auth_error_message("cerebro-flows", exc)}
        if exc.status_code == 403:
            return {"error": f"You do not have access to the category '{category}'."}
        return {"error": _http_error_message("cerebro-flows", exc)}

    return {"flows": flows}


@_tool
def flow_update(code: str, yaml_content: str) -> dict[str, Any]:
    """Replaces the whole YAML of a flow as a new version (the previous one is kept). Runs already
    started keep the version they started with.

    Args:
        code: flow id.
        yaml_content: the complete new YAML.
    """
    try:
        flow = _flows.update_flow(code, yaml_content)
    except CerebroConnectionError as exc:
        return {"error": _connection_error_message("cerebro-flows", exc)}
    except CerebroAPIError as exc:
        if exc.status_code == 401:
            return {"error": _auth_error_message("cerebro-flows", exc)}
        if exc.status_code == 404:
            return {"error": f"No flow exists with code '{code}'."}
        if exc.status_code == 422:
            return {"error": str(exc.detail)}
        return {"error": _http_error_message("cerebro-flows", exc)}

    return {"flow": _without_body(flow, "yaml_content")}


@_tool
def flow_archive(code: str | None = None, category: str | None = None, restore: bool = False) -> dict[str, Any]:
    """Archives a flow or a whole flow category, or restores it. Archived: left out of lists, no
    edits and no new runs (runs in progress go on); nothing is deleted. Only its creator or an
    admin.

    Args:
        code: flow id.
        category: or a category slug.
        restore: true to restore.
    """
    if (code is None) == (category is None):
        return {"error": "give either code or category."}
    try:
        if category is not None:
            change = _flows.unarchive_category if restore else _flows.archive_category
            return {"category": _without_archive_date(change(category))}
        change = _flows.unarchive_flow if restore else _flows.archive_flow
        flow = change(code)
    except CerebroConnectionError as exc:
        return {"error": _connection_error_message("cerebro-flows", exc)}
    except CerebroAPIError as exc:
        if exc.status_code == 401:
            return {"error": _auth_error_message("cerebro-flows", exc)}
        if exc.status_code == 404:
            what = f"category with slug '{category}'" if category is not None else f"flow with code '{code}'"
            return {"error": f"No {what} exists."}
        if exc.status_code in (403, 409):
            return {"error": str(exc.detail)}
        return {"error": _http_error_message("cerebro-flows", exc)}

    return {"flow": _without_body(flow, "yaml_content")}


@_tool
def flow_delete(code: str) -> dict[str, Any]:
    """Deletes a flow with its version history and recorded runs. IRREVERSIBLE: confirm with the
    user if in doubt.

    Args:
        code: flow id.
    """
    try:
        return _flows.delete_flow(code)
    except CerebroConnectionError as exc:
        return {"error": _connection_error_message("cerebro-flows", exc)}
    except CerebroAPIError as exc:
        if exc.status_code == 401:
            return {"error": _auth_error_message("cerebro-flows", exc)}
        if exc.status_code == 404:
            return {"error": f"No flow exists with code '{code}'."}
        return {"error": _http_error_message("cerebro-flows", exc)}


@_tool
def flow_start(code: str) -> dict[str, Any]:
    """Starts a run of a flow. Always run flows this way, never by reading flow_get, so no
    checkpoint is skipped.

    1. Keep the returned `run_id`; every following call needs it.
    2. The first `step` is usually "__prerequisites__": check you have its `tools_required`
       (ToolSearch if deferred). If one is missing, tell the user and do NOT continue.
    3. Advance with flow_next; after a "decision" step, pass `decision`.
    4. A `checkpoint` blocks until flow_approve_checkpoint or flow_reject_checkpoint.
    5. `status: "completed"` is success; its `step` closes the flow: do what it says.

    Args:
        code: flow id, e.g. "INC-22".
    """
    try:
        return _flows.start_flow(code)
    except CerebroConnectionError as exc:
        return {"error": _connection_error_message("cerebro-flows", exc)}
    except CerebroAPIError as exc:
        if exc.status_code == 401:
            return {"error": _auth_error_message("cerebro-flows", exc)}
        if exc.status_code == 404:
            return {"error": f"No flow exists with code '{code}'."}
        return {"error": _http_error_message("cerebro-flows", exc)}


@_tool
def flow_next(run_id: str, decision: str | None = None) -> dict[str, Any]:
    """Advances a run to its next step (protocol in flow_start). Fails while the current step has an
    unresolved checkpoint.

    Args:
        run_id: from flow_start.
        decision: one of the current step's `branches` keys, only if it is a "decision".
    """
    try:
        return _flows.next_step(run_id, decision=decision)
    except CerebroConnectionError as exc:
        return {"error": _connection_error_message("cerebro-flows", exc)}
    except CerebroAPIError as exc:
        if exc.status_code == 401:
            return {"error": _auth_error_message("cerebro-flows", exc)}
        if exc.status_code == 404:
            return {"error": f"run_id '{run_id}' does not exist or expired due to inactivity."}
        if exc.status_code in (409, 422):
            return {"error": str(exc.detail)}
        return {"error": _http_error_message("cerebro-flows", exc)}


@_tool
def flow_approve_checkpoint(run_id: str) -> dict[str, Any]:
    """Approves the current step's checkpoint, unblocking flow_next. This is the highest-consequence
    action in a flow: if unsure the user would approve this step, confirm with them BEFORE calling.

    Args:
        run_id: the run.
    """
    try:
        return _flows.approve_checkpoint(run_id)
    except CerebroConnectionError as exc:
        return {"error": _connection_error_message("cerebro-flows", exc)}
    except CerebroAPIError as exc:
        if exc.status_code == 401:
            return {"error": _auth_error_message("cerebro-flows", exc)}
        if exc.status_code == 404:
            return {"error": f"run_id '{run_id}' does not exist or expired due to inactivity."}
        if exc.status_code == 409:
            return {"error": str(exc.detail)}
        return {"error": _http_error_message("cerebro-flows", exc)}


@_tool
def flow_reject_checkpoint(run_id: str, reason: str) -> dict[str, Any]:
    """Rejects the current step's checkpoint: the run jumps to its `checkpoint.on_reject` step
    (it does not end).

    Args:
        run_id: the run.
        reason: why (kept in the run's audit history).
    """
    try:
        return _flows.reject_checkpoint(run_id, reason)
    except CerebroConnectionError as exc:
        return {"error": _connection_error_message("cerebro-flows", exc)}
    except CerebroAPIError as exc:
        if exc.status_code == 401:
            return {"error": _auth_error_message("cerebro-flows", exc)}
        if exc.status_code == 404:
            return {"error": f"run_id '{run_id}' does not exist or expired due to inactivity."}
        if exc.status_code == 409:
            return {"error": str(exc.detail)}
        return {"error": _http_error_message("cerebro-flows", exc)}


@_tool
def flow_abort(run_id: str, reason: str | None = None) -> dict[str, Any]:
    """Ends an in-progress run as `aborted`, IRREVERSIBLE (unlike rejecting a checkpoint). Use it
    when the user decides not to continue the process.

    Args:
        run_id: the run.
        reason: optional, kept in the audit history.
    """
    try:
        return _flows.abort_run(run_id, reason=reason)
    except CerebroConnectionError as exc:
        return {"error": _connection_error_message("cerebro-flows", exc)}
    except CerebroAPIError as exc:
        if exc.status_code == 401:
            return {"error": _auth_error_message("cerebro-flows", exc)}
        if exc.status_code == 404:
            return {"error": f"run_id '{run_id}' does not exist."}
        if exc.status_code == 409:
            return {"error": str(exc.detail)}
        return {"error": _http_error_message("cerebro-flows", exc)}


# =============================================================================== auth_*


@_tool
def auth_create_user(name: str, email: str | None = None, access_level: str = "user") -> dict[str, Any]:
    """Creates an identity (person or service). Admin token; if rejected for that, don't retry with
    other arguments. It grants NO module access: that comes from a group (auth_add_group_member)
    with scopes (auth_set_group_scopes).

    Args:
        name: unique name.
        email: optional, normally omitted for a service/bot.
        access_level: permission tier, "user" (default), "owner" or "admin". Tokens created with
            `user=name` inherit it.
    """
    try:
        user = _auth.create_user(name, email=email, access_level=access_level)
    except CerebroConnectionError as exc:
        return {"error": _connection_error_message("cerebro-auth", exc)}
    except CerebroAPIError as exc:
        if exc.status_code == 401:
            return {"error": _auth_error_message("cerebro-auth", exc)}
        return {"error": _http_error_message("cerebro-auth", exc)}

    return {"user": user}


@_tool
def auth_list_users() -> dict[str, Any]:
    """Lists identities and their `access_level`: use it to get exact names before
    auth_add_group_member or auth_create_token(user=...), or to audit.
    """
    try:
        users = _auth.list_users()
    except CerebroConnectionError as exc:
        return {"error": _connection_error_message("cerebro-auth", exc)}
    except CerebroAPIError as exc:
        if exc.status_code == 401:
            return {"error": _auth_error_message("cerebro-auth", exc)}
        return {"error": _http_error_message("cerebro-auth", exc)}

    return {"users": users}


@_tool
def auth_create_group(slug: str, name: str) -> dict[str, Any]:
    """Creates a group, the unit that grants module access. It starts with NO permissions: set them
    with auth_set_group_scopes and add users with auth_add_group_member.

    Args:
        slug: unique id, lowercase with hyphens.
        name: human-readable name.
    """
    try:
        group = _auth.create_group(slug, name)
    except CerebroConnectionError as exc:
        return {"error": _connection_error_message("cerebro-auth", exc)}
    except CerebroAPIError as exc:
        if exc.status_code == 401:
            return {"error": _auth_error_message("cerebro-auth", exc)}
        if exc.status_code == 409:
            return {"error": f"A group with slug '{slug}' already exists."}
        return {"error": _http_error_message("cerebro-auth", exc)}

    return {"group": group}


@_tool
def auth_set_group_scopes(
    group_slug: str,
    allowed_modules: list[str],
    module_scopes: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Sets what a group's owner-level members access, and lets user-level members READ (never
    change), whoever created it, what `module_scopes` names; a module granted whole shows them
    nothing of others. REPLACES the current scopes at once; an owner token keeps what it was
    created with unless it fully inherits.

    Args:
        group_slug: existing group.
        allowed_modules: any of "memory", "docs", "flows", "planner", "hooks", "calendar".
        module_scopes: e.g. {"memory": {"contexts": ["project-x"]}}, {"planner": {"projects":
            ["web"]}} or {"calendar": {"calendars": [id]}}. What it adds must exist.
    """
    try:
        group = _auth.set_group_scopes(group_slug, allowed_modules, module_scopes=module_scopes)
    except CerebroConnectionError as exc:
        return {"error": _connection_error_message("cerebro-auth", exc)}
    except CerebroAPIError as exc:
        if exc.status_code == 401:
            return {"error": _auth_error_message("cerebro-auth", exc)}
        if exc.status_code == 404:
            return {"error": f"No group exists with slug '{group_slug}'."}
        if exc.status_code == 422:
            return {"error": f"cerebro-auth rejected the scopes: {exc.detail}"}
        return {"error": _http_error_message("cerebro-auth", exc)}

    return {"group": group}


@_tool
def auth_add_group_member(group_slug: str, user: str) -> dict[str, Any]:
    """Adds an existing user to a group, granting them its default scopes (inherited by owner-level
    users and their tokens, see auth_create_token). A user-level member gains read access to
    everything in the contexts or categories the group names, so check what it names first.
    Requires an admin token; if rejected for that, don't retry with other arguments.

    Args:
        group_slug: existing group.
        user: existing user name.
    """
    try:
        group = _auth.add_group_member(group_slug, user)
    except CerebroConnectionError as exc:
        return {"error": _connection_error_message("cerebro-auth", exc)}
    except CerebroAPIError as exc:
        if exc.status_code == 401:
            return {"error": _auth_error_message("cerebro-auth", exc)}
        if exc.status_code == 404:
            return {"error": f"The group '{group_slug}' or the user '{user}' does not exist."}
        return {"error": _http_error_message("cerebro-auth", exc)}

    return {"group": group}


@_tool
def auth_create_token(
    name: str,
    scopes: list[str],
    allowed_modules: list[str] | None = None,
    module_scopes: dict[str, Any] | None = None,
    user: str | None = None,
    access_level: str | None = None,
) -> dict[str, Any]:
    """Issues a new API token, a live credential: wrong scoping under- or over-grants access.

    Pass EXACTLY ONE of `user` or `access_level`:
    - `access_level`: token with NO user (service), "owner" or "admin" (never "user": pass `user`
      for that). "owner" requires `allowed_modules`.
    - `user`: an existing user, with their tier. "owner": omit `allowed_modules`/`module_scopes`
      to inherit what their groups grant now (usual); given, they may only NARROW it. "user":
      omitting `allowed_modules` gives every module: their own content, plus reading what their
      groups name.

    Administrators (level or user "admin") are never limited: omit `allowed_modules` and
    `module_scopes`, or the API rejects the call.

    `allowed_modules`, the coarse gate: "memory", "docs", "flows", "planner", "calendar", "hooks"
    (administrators only); one left out is inaccessible whatever `module_scopes` says.
    `module_scopes` is the fine gate inside allowed modules, e.g.
    {"memory": {"contexts": ["project-x"]}}. `scopes`: the operations allowed within cerebro-auth.

    The secret (`token.value`) is shown ONLY in this response, never again: if it is for someone
    else, hand it over now; if lost, revoke it and create another.

    Args:
        name: unique token name.
        scopes: action-level scopes.
        user: excludes `access_level`.
    """
    try:
        token = _auth.create_token(
            name,
            scopes,
            allowed_modules=allowed_modules,
            module_scopes=module_scopes,
            user=user,
            access_level=access_level,
        )
    except CerebroConnectionError as exc:
        return {"error": _connection_error_message("cerebro-auth", exc)}
    except CerebroAPIError as exc:
        if exc.status_code == 401:
            return {"error": _auth_error_message("cerebro-auth", exc)}
        if exc.status_code == 404:
            return {"error": f"The user '{user}' does not exist."}
        if exc.status_code == 409:
            return {"error": f"A token named '{name}' already exists."}
        if exc.status_code == 422:
            return {"error": f"cerebro-auth rejected the token: {exc.detail}"}
        return {"error": _http_error_message("cerebro-auth", exc)}

    return {"token": token}


@_tool
def auth_list_tokens() -> dict[str, Any]:
    """Lists tokens with their scopes, modules, user/access level (never the secret, which cannot be
    recovered). Use it to audit access before revoking stale or over-privileged tokens.
    """
    try:
        tokens = _auth.list_tokens()
    except CerebroConnectionError as exc:
        return {"error": _connection_error_message("cerebro-auth", exc)}
    except CerebroAPIError as exc:
        if exc.status_code == 401:
            return {"error": _auth_error_message("cerebro-auth", exc)}
        return {"error": _http_error_message("cerebro-auth", exc)}

    return {"tokens": tokens}


@_tool
def auth_revoke_token(name: str) -> dict[str, Any]:
    """Revokes a token by name, IMMEDIATELY and IRREVERSIBLY: whoever uses it loses access, and only
    a new token (auth_create_token) replaces it. For leaked or unneeded tokens. Confirm with the
    user first if it might break something in use, unless they already asked to revoke this
    specific token.

    Args:
        name: token name.
    """
    try:
        return _auth.revoke_token(name)
    except CerebroConnectionError as exc:
        return {"error": _connection_error_message("cerebro-auth", exc)}
    except CerebroAPIError as exc:
        if exc.status_code == 401:
            return {"error": _auth_error_message("cerebro-auth", exc)}
        if exc.status_code == 404:
            return {"error": f"No token exists named '{name}'."}
        return {"error": _http_error_message("cerebro-auth", exc)}


def main() -> None:
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
