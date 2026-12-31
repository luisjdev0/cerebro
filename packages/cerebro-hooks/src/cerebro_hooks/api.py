"""FastAPI app: hooks (a webhook or a command, on a schedule), their run history, the scripts a
command hook can run, and health.

The whole module is for administrators, reads included (auth.py). The scheduler runs inside this
process (scheduler.py); commands run in a separate container, the runner.
"""

import json
import logging
import re
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any, Literal
from uuid import UUID, uuid4

import asyncpg
import httpx
from fastapi import Depends, FastAPI, Header, HTTPException, Path, Query, Request, status
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator

from cerebro_hooks import cron, execute, secretbox
from cerebro_hooks.auth import Principal, get_principal, require_write
from cerebro_hooks.config import Settings, get_settings, require_api_token
from cerebro_hooks.db import apply_migrations, check_health, create_pool
from cerebro_hooks.scheduler import AlreadyRunning, Busy, Scheduler, hook_from_row

logger = logging.getLogger("cerebro_hooks.api")

Kind = Literal["webhook", "command"]
Method = Literal["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD"]
RunStatus = Literal["running", "success", "failed"]

MAX_NAME_CHARS = 100
MAX_DESCRIPTION_CHARS = 4000
MAX_URL_CHARS = 2000
MAX_HEADERS = 50
MAX_HEADER_CHARS = 8000
MAX_BODY_CHARS = 100_000
MAX_COMMAND_CHARS = 8000
MAX_ARGS = 50
MAX_ARG_CHARS = 2000
MAX_SCRIPT_BYTES = 64 * 1024
MAX_TIMEOUT_SECONDS = 3600
MAX_TEST_TIMEOUT_SECONDS = 300  # a test holds its request open
DEFAULT_TIMEOUT = {"webhook": 30, "command": 300}
PREVIEW_RUNS = 3

HEADER_NAME = re.compile(r"^[A-Za-z0-9!#$%&'*+.^_`|~-]+$")
HEADER_VALUE = re.compile(r"^[\t\x20-\x7e]*$")
SCRIPT_NAME = r"^[A-Za-z0-9][A-Za-z0-9._-]*\.sh$"
# Set by the HTTP client from the URL and the body; a value of our own would corrupt the request.
FORBIDDEN_HEADERS = ("content-length", "transfer-encoding")


# --------------------------------------------------------------------------- models


class StrictIn(BaseModel):
    """Base for INPUT models: an unknown field is a 422, never silently ignored."""

    model_config = ConfigDict(extra="forbid")

    @model_validator(mode="before")
    @classmethod
    def _no_nul(cls, values: Any) -> Any:
        def has_nul(value: Any) -> bool:
            if isinstance(value, str):
                return "\x00" in value
            if isinstance(value, list):
                return any(has_nul(v) for v in value)
            if isinstance(value, dict):
                return any(has_nul(v) for v in value.values())
            return False

        if has_nul(values):
            raise ValueError("text cannot contain NUL characters")
        return values


Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_NAME_CHARS)]
Description = Annotated[str, StringConstraints(max_length=MAX_DESCRIPTION_CHARS)]
Url = Annotated[str, StringConstraints(strip_whitespace=True, max_length=MAX_URL_CHARS)]
Body = Annotated[str, StringConstraints(max_length=MAX_BODY_CHARS)]
Command = Annotated[str, StringConstraints(min_length=1, max_length=MAX_COMMAND_CHARS)]
Arg = Annotated[str, StringConstraints(max_length=MAX_ARG_CHARS)]
Cron = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Zone = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


def _check_name(value: str | None) -> str | None:
    """A name is also a path segment of the API."""
    if value is None:
        return value
    if any(c in value for c in "/?#\\") or not value.isprintable() or value in (".", ".."):
        raise ValueError("a name cannot contain / \\ ? # or control characters, and cannot be . or ..")
    try:
        UUID(value)
    except ValueError:
        return value
    raise ValueError("a name cannot look like an id")


class HeaderIn(StrictIn):
    name: str = Field(min_length=1, max_length=200, description="Header name.")
    value: str | None = Field(
        default=None,
        max_length=MAX_HEADER_CHARS,
        description="Value, printable ASCII. Leave it out to keep the stored value of a secret header.",
    )
    secret: bool = Field(default=False, description="Stored encrypted and never returned or logged.")

    @field_validator("name")
    @classmethod
    def _name(cls, value: str) -> str:
        if not HEADER_NAME.match(value):
            raise ValueError("not a valid header name")
        if value.lower() in FORBIDDEN_HEADERS:
            raise ValueError(f"'{value}' is set by the service")
        return value

    @field_validator("value")
    @classmethod
    def _value(cls, value: str | None) -> str | None:
        if value is not None and not HEADER_VALUE.match(value):
            raise ValueError("a header value takes printable ASCII characters only, on one line")
        return value


class DefinitionIn(StrictIn):
    """What a run does: the fields shared by creating, editing and testing."""

    timeout_seconds: int | None = Field(
        default=None,
        ge=1,
        le=MAX_TIMEOUT_SECONDS,
        description="Longest a run (each attempt of a webhook) may take. 30 for a webhook and 300 for a command when missing.",
    )
    method: Method | None = Field(default=None, description="Webhook: HTTP method. POST when missing.")
    url: Url | None = Field(default=None, description="Webhook: http or https URL. Internal addresses are allowed.")
    headers: list[HeaderIn] | None = Field(default=None, max_length=MAX_HEADERS, description="Webhook: request headers, the whole list.")
    body: Body | None = Field(default=None, description="Webhook: request body, sent as it is.")
    retries: int | None = Field(default=None, ge=0, le=3, description="Webhook: extra attempts after a connection error, a timeout, a 429 or a 5xx.")
    command: Command | None = Field(default=None, description="Command: a bash command line. Give this or `script`.")
    script: str | None = Field(default=None, max_length=200, description="Command: name or id of an uploaded script. Give this or `command`.")
    args: list[Arg] | None = Field(default=None, max_length=MAX_ARGS, description="Command: arguments of the script.")


class HookCreate(DefinitionIn):
    name: Name = Field(description="Unique name.")
    description: Description | None = Field(default=None, description="What the hook is for.")
    kind: Kind = Field(description="`webhook` calls a URL; `command` runs in the runner. It cannot be changed.")
    enabled: bool = Field(default=True, description="Whether the schedule is active.")
    cron: Cron | None = Field(default=None, description="Repeating: 5-field cron expression. Give this or `run_at`.")
    run_at: datetime | None = Field(default=None, description="Once: date and time, in the future. Without an offset it is read in `timezone`.")
    timezone: Zone = Field(default="UTC", description="IANA time zone of the schedule, such as Europe/Madrid.")

    _check = field_validator("name")(_check_name)


class HookUpdate(DefinitionIn):
    """Only the fields given change. Giving `cron` clears `run_at` and the other way round, as do
    `command` and `script`."""

    name: Name | None = Field(default=None, description="New name.")
    description: Description | None = Field(default=None, description="New description; null or empty clears it.")
    enabled: bool | None = Field(default=None, description="Turn the schedule on or off.")
    cron: Cron | None = Field(default=None, description="New cron expression.")
    run_at: datetime | None = Field(default=None, description="New date and time of a single run, in the future.")
    timezone: Zone | None = Field(default=None, description="New IANA time zone.")

    _check = field_validator("name")(_check_name)


class HookTest(DefinitionIn):
    kind: Kind = Field(description="`webhook` or `command`.")
    secrets_from: str | None = Field(
        default=None,
        max_length=200,
        description=(
            "Name or id of a saved hook whose stored secrets fill the secret headers sent without a value. "
            "Only when `url` has the same scheme, host and port as the saved one."
        ),
    )


class ScheduleIn(StrictIn):
    cron: Cron | None = Field(default=None, description="5-field cron expression. Give this or `run_at`.")
    run_at: datetime | None = Field(default=None, description="Single date and time. Without an offset it is read in `timezone`.")
    timezone: Zone = Field(default="UTC", description="IANA time zone.")


class ScriptCreate(StrictIn):
    name: str = Field(max_length=MAX_NAME_CHARS, pattern=SCRIPT_NAME, description="Unique file name ending in `.sh`.")
    content: str = Field(min_length=1, description=f"The script, run with bash. At most {MAX_SCRIPT_BYTES} bytes.")


class ScriptReplace(StrictIn):
    content: str = Field(min_length=1, description=f"The new script. At most {MAX_SCRIPT_BYTES} bytes.")


class HeaderOut(BaseModel):
    name: str
    value: str | None  # null when secret
    secret: bool


class RunSummary(BaseModel):
    id: UUID
    trigger: Literal["schedule", "manual"]
    scheduled_for: datetime | None
    status: RunStatus
    started_at: datetime
    finished_at: datetime | None
    attempts: int
    http_status: int | None
    exit_code: int | None
    error: str | None


class RunOut(RunSummary):
    output: str | None


class RunList(BaseModel):
    items: list[RunSummary]
    total: int


class HookSummary(BaseModel):
    id: UUID
    name: str
    kind: Kind
    enabled: bool
    cron: str | None
    run_at: datetime | None
    timezone: str
    next_run_at: datetime | None
    last_run_status: RunStatus | None
    last_run_at: datetime | None


class HookOut(HookSummary):
    description: str | None
    timeout_seconds: int
    method: str | None
    url: str | None
    headers: list[HeaderOut]
    body: str | None
    retries: int
    command: str | None
    script: str | None
    args: list[str]
    created_by: str | None
    created_at: datetime
    updated_at: datetime


class HookList(BaseModel):
    items: list[HookSummary]
    total: int


class HookDeleteOut(BaseModel):
    id: UUID
    status: str


class TestOut(BaseModel):
    status: Literal["success", "failed"]
    attempts: int
    http_status: int | None
    exit_code: int | None
    output: str | None
    error: str | None
    duration_ms: int


class PreviewOut(BaseModel):
    next: list[datetime]


class StatsOut(BaseModel):
    hooks: int
    active: int
    disabled: int
    running: int
    failures_24h: int


class RunnerOut(BaseModel):
    available: bool
    detail: str | None


class ScriptSummary(BaseModel):
    id: UUID
    name: str
    size_bytes: int
    used_by: list[str]
    created_by: str | None
    created_at: datetime
    updated_at: datetime


class ScriptOut(ScriptSummary):
    content: str


class ScriptList(BaseModel):
    items: list[ScriptSummary]
    total: int


class ScriptDeleteOut(BaseModel):
    name: str
    status: str


# --------------------------------------------------------------------------- definitions


def invalid(detail: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=detail)


def utc_now() -> datetime:
    return datetime.now(UTC)


def aware(moment: datetime, tz_name: str) -> datetime:
    """A time without an offset is read in the hook's zone."""
    try:
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=cron.zone(tz_name))
        return moment.astimezone(UTC)
    except OverflowError as exc:
        raise invalid("run_at is out of range") from exc


def next_runs(expression: str | None, run_at: datetime | None, tz_name: str, count: int) -> list[datetime]:
    """The next `count` run times of a schedule; 422 when it cannot be used."""
    if (expression is None) == (run_at is None):
        raise invalid("give exactly one of cron or run_at")
    try:
        cron.zone(tz_name)
        if expression is None:
            moment = aware(run_at, tz_name)
            if moment <= utc_now():
                raise invalid("run_at must be in the future")
            return [moment]
        parsed = cron.parse(expression)
        found: list[datetime] = []
        after = utc_now()
        for _ in range(count):
            after = parsed.next_after(after, tz_name)
            found.append(after)
        return found
    except (cron.CronError, OverflowError) as exc:
        raise invalid(str(exc)) from exc


def parse_url(url: str) -> httpx.URL:
    try:
        parsed = httpx.URL(url)
    except (httpx.InvalidURL, ValueError, UnicodeError) as exc:
        raise invalid("url is not a valid URL") from exc
    if parsed.scheme not in ("http", "https") or not parsed.host:
        raise invalid("url must be an http or https URL with a host")
    if parsed.userinfo:
        raise invalid("url cannot carry a user or password: send them in a secret Authorization header")
    return parsed


def build_headers(given: list[HeaderIn], stored: list[dict[str, Any]], settings: Settings) -> list[dict[str, Any]]:
    """The headers to store: secret values encrypted, or the stored one when none is sent."""
    kept = {h["name"].lower(): h["value"] for h in stored if h["secret"]}
    built, seen = [], set()
    for header in given:
        lower = header.name.lower()
        if lower in seen:
            raise invalid(f"header '{header.name}' is repeated")
        seen.add(lower)
        if header.value is None:
            if not header.secret or lower not in kept:
                raise invalid(f"header '{header.name}' needs a value")
            value = kept[lower]
        elif header.secret:
            try:
                value = secretbox.encrypt(settings.hooks_secret_key, header.value)
            except secretbox.SecretError as exc:
                raise invalid(str(exc)) from exc
        else:
            value = header.value
        built.append({"name": header.name, "value": value, "secret": header.secret})
    return built


def check_kept_secrets(current: dict[str, Any], url: str | None, headers: list[HeaderIn] | None) -> None:
    """A stored secret stays with the server it was saved for: moving the URL to another scheme, host
    or port asks for the value again."""
    if not url or url == current["url"]:
        return
    if execute.origin(parse_url(url)) == execute.origin(httpx.URL(current["url"])):
        return
    if headers is None:
        kept = any(h["secret"] for h in current["headers"])
    else:
        kept = any(h.secret and h.value is None for h in headers)
    if kept:
        raise invalid("the url points to another server: send the values of the secret headers again")


WEBHOOK_FIELDS = ("method", "url", "headers", "body", "retries")
COMMAND_FIELDS = ("command", "script", "args")


def check_fields(kind: str, given: dict[str, Any]) -> None:
    other = COMMAND_FIELDS if kind == "webhook" else WEBHOOK_FIELDS
    foreign = [name for name in other if given.get(name) not in (None, [], "", 0)]
    if foreign:
        raise invalid(f"a {kind} hook does not take: {', '.join(foreign)}")


async def find_script(db: asyncpg.Pool | asyncpg.Connection, ref: str, *, lock: str = "") -> asyncpg.Record | None:
    try:
        return await db.fetchrow(f"SELECT * FROM scripts WHERE id = $1 {lock}", UUID(ref))
    except ValueError:
        return await db.fetchrow(f"SELECT * FROM scripts WHERE name = $1 {lock}", ref)


async def find_hook(db: asyncpg.Pool | asyncpg.Connection, ref: str, *, lock: str = "") -> dict[str, Any]:
    try:
        row = await db.fetchrow(f"SELECT * FROM hooks WHERE id = $1 {lock}", UUID(ref))
    except ValueError:
        row = await db.fetchrow(f"SELECT * FROM hooks WHERE name = $1 {lock}", ref)
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"hook '{ref}' not found")
    return hook_from_row(row)


async def definition(
    db: asyncpg.Pool | asyncpg.Connection,
    settings: Settings,
    kind: str,
    values: dict[str, Any],
    stored_headers: list[dict[str, Any]],
) -> dict[str, Any]:
    """The columns of what a run does, checked. `values` holds the fields of `DefinitionIn`;
    `headers` as `HeaderIn`, or None to keep `stored_headers`."""
    check_fields(kind, values)
    columns: dict[str, Any] = {
        "timeout_seconds": values.get("timeout_seconds") or DEFAULT_TIMEOUT[kind],
        "method": None,
        "url": None,
        "headers": [],
        "body": None,
        "retries": 0,
        "command": None,
        "script_id": None,
        "script_args": [],
    }
    if kind == "webhook":
        if not values.get("url"):
            raise invalid("a webhook hook needs a url")
        parse_url(values["url"])
        headers = values.get("headers")
        columns.update(
            method=values.get("method") or "POST",
            url=values["url"],
            headers=stored_headers if headers is None else build_headers(headers, stored_headers, settings),
            body=values.get("body"),
            retries=values.get("retries") or 0,
        )
        return columns
    command, script = values.get("command"), values.get("script")
    if (command is None) == (script is None):
        raise invalid("a command hook needs exactly one of command or script")
    if command is not None:
        if values.get("args"):
            raise invalid("args go with a script; put them in the command line")
        if not command.strip():
            raise invalid("command cannot be blank")
        columns["command"] = command.replace("\r\n", "\n")
        return columns
    found = await find_script(db, script, lock="FOR SHARE")
    if found is None:
        raise invalid(f"script '{script}' not found")
    columns.update(script_id=found["id"], script_args=values.get("args") or [])
    return columns


# --------------------------------------------------------------------------- reading


HOOK_SELECT = """
    SELECT h.*, s.name AS script_name, l.status AS last_run_status, l.started_at AS last_run_at
    FROM hooks h
    LEFT JOIN scripts s ON s.id = h.script_id
    LEFT JOIN LATERAL (
        SELECT status, started_at FROM runs r WHERE r.hook_id = h.id ORDER BY r.started_at DESC, r.id LIMIT 1
    ) l ON true
"""


def hook_out(row: asyncpg.Record) -> dict[str, Any]:
    hook = hook_from_row(row)
    hook["headers"] = [
        {"name": h["name"], "value": None if h["secret"] else h["value"], "secret": h["secret"]} for h in hook["headers"]
    ]
    hook["script"] = hook.pop("script_name")
    hook["args"] = list(hook.pop("script_args"))
    return hook


async def read_hook(db: asyncpg.Pool | asyncpg.Connection, hook_id: UUID) -> dict[str, Any]:
    return hook_out(await db.fetchrow(f"{HOOK_SELECT} WHERE h.id = $1", hook_id))


SCRIPT_SELECT = """
    SELECT s.*, ARRAY(SELECT h.name FROM hooks h WHERE h.script_id = s.id ORDER BY h.name) AS used_by
    FROM scripts s
"""


def script_bytes(content: str) -> tuple[str, int]:
    """Unix line endings (bash does not take the others) and the size, checked."""
    content = content.replace("\r\n", "\n")
    try:
        size = len(content.encode("utf-8"))
    except UnicodeError as exc:
        raise invalid("the script is not valid text") from exc
    if size > MAX_SCRIPT_BYTES:
        raise invalid(f"a script cannot be larger than {MAX_SCRIPT_BYTES} bytes")
    return content, size


async def require_script(db: asyncpg.Pool | asyncpg.Connection, ref: str, *, lock: str = "") -> asyncpg.Record:
    row = await find_script(db, ref, lock=lock)
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"script '{ref}' not found")
    return row


def duplicate(what: str, name: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"there is already a {what} named '{name}'")


# --------------------------------------------------------------------------- app


HookRef = Annotated[str, Path(description="Name or id of the hook.")]
ScriptRef = Annotated[str, Path(description="Name or id of the script.")]


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        require_api_token(settings.api_token)
        pool = await create_pool(settings)
        applied = await apply_migrations(pool, settings)
        if applied:
            logger.info("applied migrations: %s", applied)

        app.state.pool = pool
        app.state.settings = settings
        app.state.scheduler = Scheduler(pool, settings)
        if settings.hooks_scheduler:
            app.state.scheduler.start()
        try:
            yield
        finally:
            await app.state.scheduler.stop()
            await pool.close()

    # No Swagger or ReDoc pages: they load scripts from a CDN on the portal's origin. The API reference
    # is /docs/api of the documentation site; /openapi.json stays.
    app = FastAPI(title="cerebro-hooks", version="0.1.0", lifespan=lifespan, docs_url=None, redoc_url=None)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        # Without the rejected input: it may be a secret header value.
        errors = [{key: e[key] for key in ("type", "loc", "msg") if key in e} for e in exc.errors()]
        return JSONResponse({"detail": jsonable_encoder(errors)}, status_code=422)

    def get_pool(request: Request) -> asyncpg.Pool:
        return request.app.state.pool

    def get_scheduler(request: Request) -> Scheduler:
        return request.app.state.scheduler

    def created_by_name(
        principal: Annotated[Principal, Depends(get_principal)],
        x_agent_name: Annotated[str | None, Header(description=(
            "Name of the calling agent, recorded as the author. Only used with the root token; any "
            "other token is recorded under its own name."
        ))] = None,
    ) -> str:
        if not principal.is_root:
            return principal.name
        return x_agent_name or "unknown"

    Pool = Annotated[asyncpg.Pool, Depends(get_pool)]
    Runs = Annotated[Scheduler, Depends(get_scheduler)]
    Reader = Annotated[Principal, Depends(get_principal)]
    Writer = Annotated[Principal, Depends(require_write)]
    Author = Annotated[str, Depends(created_by_name)]

    # ---------------------------------------------------------------- service and insights

    @app.get(
        "/health",
        tags=["Service"],
        summary="Check that the service is up",
        description="Answers `ok` when the service can reach its database. Needs no token.",
    )
    async def health(request: Request) -> dict[str, Any]:
        if not await check_health(request.app.state.pool):
            raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="database unreachable")
        return {"status": "ok"}

    @app.get(
        "/stats",
        response_model=StatsOut,
        tags=["Insights"],
        summary="Get hook statistics",
        description=(
            "Counts of hooks, of the active ones (enabled, with a next run), of runs in progress and of failed "
            "runs that ended in the last 24 hours (among the runs still kept)."
        ),
    )
    async def get_stats(pool: Pool, principal: Reader):
        row = await pool.fetchrow(
            """
            SELECT
              (SELECT count(*) FROM hooks) AS hooks,
              (SELECT count(*) FROM hooks WHERE enabled AND next_run_at IS NOT NULL) AS active,
              (SELECT count(*) FROM hooks WHERE NOT enabled) AS disabled,
              (SELECT count(*) FROM runs WHERE status = 'running') AS running,
              (SELECT count(*) FROM runs WHERE status = 'failed' AND finished_at > now() - interval '24 hours') AS failures_24h
            """
        )
        return dict(row)

    @app.get(
        "/runner",
        response_model=RunnerOut,
        tags=["Insights"],
        summary="Check the command runner",
        description="Whether command hooks can run now, and why not. The runner is a separate container, off by default.",
    )
    async def get_runner(scheduler: Runs, principal: Reader):
        detail = await execute.check_runner(settings, transport=scheduler.runner_transport)
        return {"available": detail is None, "detail": detail}

    @app.post(
        "/schedule/preview",
        response_model=PreviewOut,
        tags=["Insights"],
        summary="Preview a schedule",
        description="The next 3 run times (one for `run_at`) of a schedule that need not be saved, in UTC.",
    )
    async def preview_schedule(body: ScheduleIn, principal: Reader):
        return {"next": next_runs(body.cron, body.run_at, body.timezone, PREVIEW_RUNS)}

    # ---------------------------------------------------------------- hooks

    @app.get(
        "/hooks",
        response_model=HookList,
        tags=["Hooks"],
        summary="List hooks",
        description="Every hook by name, with its schedule, next run and the outcome of its last one.",
    )
    async def list_hooks(
        pool: Pool,
        principal: Reader,
        kind: Annotated[Kind | None, Query(description="Only this kind.")] = None,
        enabled: Annotated[bool | None, Query(description="Only enabled, or only disabled.")] = None,
    ):
        params: list[Any] = []
        filters = ["true"]
        if kind is not None:
            params.append(kind)
            filters.append(f"h.kind = ${len(params)}")
        if enabled is not None:
            params.append(enabled)
            filters.append(f"h.enabled = ${len(params)}")
        rows = await pool.fetch(f"{HOOK_SELECT} WHERE {' AND '.join(filters)} ORDER BY lower(h.name)", *params)
        return {"items": [hook_out(r) for r in rows], "total": len(rows)}

    @app.post(
        "/hooks",
        response_model=HookOut,
        status_code=status.HTTP_201_CREATED,
        tags=["Hooks"],
        summary="Create a hook",
        description=(
            "Saves a webhook or command hook with its schedule. A command hook can be saved while the runner "
            "is off; its runs fail until it is on."
        ),
    )
    async def create_hook(body: HookCreate, pool: Pool, principal: Writer, author: Author):
        following = next_runs(body.cron, body.run_at, body.timezone, 1)[0]
        values = dict(body)
        async with pool.acquire() as conn, conn.transaction():
            columns = await definition(conn, settings, body.kind, values, [])
            columns.update(
                name=body.name,
                description=body.description or None,
                kind=body.kind,
                enabled=body.enabled,
                cron=body.cron,
                run_at=None if body.run_at is None else aware(body.run_at, body.timezone),
                timezone=body.timezone,
                next_run_at=following if body.enabled else None,
                headers=json.dumps(columns["headers"]),
                created_by=author,
                created_by_user_id=principal.user_id,
            )
            placeholders = ", ".join(f"${i}" for i in range(1, len(columns) + 1))
            try:
                hook_id = await conn.fetchval(
                    f"INSERT INTO hooks ({', '.join(columns)}) VALUES ({placeholders}) RETURNING id", *columns.values()
                )
            except asyncpg.UniqueViolationError as exc:
                raise duplicate("hook", body.name) from exc
            return await read_hook(conn, hook_id)

    @app.post(
        "/hooks/test",
        response_model=TestOut,
        tags=["Hooks"],
        summary="Test a definition",
        description=(
            "Runs a webhook or command definition once, without retries, waits for it and returns the result. "
            f"Nothing is saved. The timeout is at most {MAX_TEST_TIMEOUT_SECONDS} seconds."
        ),
    )
    async def test_hook(body: HookTest, pool: Pool, scheduler: Runs, principal: Writer):
        values = dict(body)
        stored: list[dict[str, Any]] = []
        if body.secrets_from is not None:
            saved = await find_hook(pool, body.secrets_from)
            wants_stored = any(h.secret and h.value is None for h in body.headers or [])
            if wants_stored:
                if not body.url or not saved["url"] or execute.origin(parse_url(body.url)) != execute.origin(httpx.URL(saved["url"])):
                    raise invalid("stored secrets are only used with the scheme, host and port they were saved for")
                stored = saved["headers"]
        columns = await definition(pool, settings, body.kind, values, stored)
        timeout = min(columns["timeout_seconds"], MAX_TEST_TIMEOUT_SECONDS)
        hook = {**columns, "id": uuid4(), "name": "test", "kind": body.kind, "retries": 0, "timeout_seconds": timeout}
        started = utc_now()
        try:
            outcome = await scheduler.test(hook)
        except Busy as exc:
            raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, detail="too many tests are running") from exc
        return {
            "status": "success" if outcome.ok else "failed",
            "attempts": outcome.attempts,
            "http_status": outcome.http_status,
            "exit_code": outcome.exit_code,
            "output": outcome.output,
            "error": outcome.error,
            "duration_ms": (utc_now() - started) // timedelta(milliseconds=1),
        }

    @app.get(
        "/hooks/{hook}",
        response_model=HookOut,
        tags=["Hooks"],
        summary="Get a hook",
        description="One hook with its definition. Secret header values are never returned.",
    )
    async def get_hook(hook: HookRef, pool: Pool, principal: Reader):
        return await read_hook(pool, (await find_hook(pool, hook))["id"])

    @app.patch(
        "/hooks/{hook}",
        response_model=HookOut,
        tags=["Hooks"],
        summary="Update a hook",
        description=(
            "Changes the fields given, also to enable or disable it. `headers` is the whole list; a secret "
            "header sent without a value keeps the stored one. The next run is computed again when the "
            "schedule changes or the hook is enabled."
        ),
    )
    async def update_hook(hook: HookRef, body: HookUpdate, pool: Pool, principal: Writer):
        given = body.model_fields_set
        async with pool.acquire() as conn, conn.transaction():
            current = await find_hook(conn, hook, lock="FOR UPDATE")
            kind = current["kind"]
            check_fields(kind, dict(body))
            values: dict[str, Any] = {
                name: current[name] for name in ("timeout_seconds", "method", "url", "body", "retries", "command")
            }
            values["script"] = None if current["script_id"] is None else str(current["script_id"])
            values["args"] = list(current["script_args"])
            values["headers"] = None
            for name in DefinitionIn.model_fields:
                if name in given:
                    values[name] = getattr(body, name)
            if "command" in given and body.command is not None and "script" not in given:
                values.update(script=None, args=[] if "args" not in given else body.args)
            if "script" in given and body.script is not None and "command" not in given:
                values["command"] = None
            if kind == "webhook":
                values.update(script=None, args=None)
                if "headers" in given and body.headers is None:
                    values["headers"] = []
                check_kept_secrets(current, values["url"], values["headers"])
            else:
                values.update(method=None, url=None, body=None, retries=None)
            columns = await definition(conn, settings, kind, values, current["headers"])

            expression, run_at = current["cron"], current["run_at"]
            tz_name = body.timezone or current["timezone"]
            if body.cron is not None and body.run_at is not None:
                raise invalid("give exactly one of cron or run_at")
            if body.cron is not None:
                expression, run_at = body.cron, None
            if body.run_at is not None:
                expression, run_at = None, aware(body.run_at, tz_name)
            enabled = current["enabled"] if body.enabled is None else body.enabled
            changed = (expression, run_at, tz_name) != (current["cron"], current["run_at"], current["timezone"])
            following = current["next_run_at"] if enabled else None
            if changed or (enabled and not current["enabled"]):
                if enabled or body.cron is not None or body.run_at is not None:
                    computed = next_runs(expression, run_at, tz_name, 1)[0]
                    following = computed if enabled else None
                else:  # a disabled hook whose time zone changed: its date may be long past
                    try:
                        cron.zone(tz_name)
                    except cron.CronError as exc:
                        raise invalid(str(exc)) from exc

            columns.update(
                name=body.name or current["name"],
                description=(body.description or None) if "description" in given else current["description"],
                enabled=enabled,
                cron=expression,
                run_at=run_at,
                timezone=tz_name,
                next_run_at=following,
                headers=json.dumps(columns["headers"]),
            )
            assignments = ", ".join(f"{name} = ${i}" for i, name in enumerate(columns, start=2))
            try:
                await conn.execute(
                    f"UPDATE hooks SET {assignments}, updated_at = now() WHERE id = $1", current["id"], *columns.values()
                )
            except asyncpg.UniqueViolationError as exc:
                raise duplicate("hook", columns["name"]) from exc
            return await read_hook(conn, current["id"])

    @app.delete(
        "/hooks/{hook}",
        response_model=HookDeleteOut,
        tags=["Hooks"],
        summary="Delete a hook",
        description="Deletes the hook and its run history. A run in progress is given up.",
    )
    async def delete_hook(hook: HookRef, pool: Pool, principal: Writer):
        found = await find_hook(pool, hook)
        await pool.execute("DELETE FROM hooks WHERE id = $1", found["id"])
        return {"id": found["id"], "status": "deleted"}

    # ---------------------------------------------------------------- runs

    @app.post(
        "/hooks/{hook}/run",
        response_model=RunOut,
        status_code=status.HTTP_202_ACCEPTED,
        tags=["Runs"],
        summary="Run a hook now",
        description=(
            "Starts a run in the background, without changing the schedule; it works on a disabled hook too. "
            "Read the run to see how it ends. 409 while the hook is already running."
        ),
    )
    async def run_hook(hook: HookRef, pool: Pool, scheduler: Runs, principal: Writer):
        found = await find_hook(pool, hook)
        try:
            run = await scheduler.run_now(found["id"])
        except AlreadyRunning as exc:
            raise HTTPException(status.HTTP_409_CONFLICT, detail=f"hook '{found['name']}' is already running") from exc
        except Busy as exc:
            raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, detail="too many runs are in progress, try again") from exc
        return dict(run)

    @app.get(
        "/hooks/{hook}/runs",
        response_model=RunList,
        tags=["Runs"],
        summary="List the runs of a hook",
        description="The runs kept, newest first, without their output. Only the last ones of each hook are kept.",
    )
    async def list_runs(
        hook: HookRef,
        pool: Pool,
        principal: Reader,
        limit: Annotated[int, Query(ge=1, le=200, description="Most runs to return.")] = 20,
    ):
        found = await find_hook(pool, hook)
        rows = await pool.fetch(
            "SELECT * FROM runs WHERE hook_id = $1 ORDER BY started_at DESC, id LIMIT $2", found["id"], limit
        )
        total = await pool.fetchval("SELECT count(*) FROM runs WHERE hook_id = $1", found["id"])
        return {"items": [dict(r) for r in rows], "total": total}

    @app.get(
        "/hooks/{hook}/runs/{run_id}",
        response_model=RunOut,
        tags=["Runs"],
        summary="Get a run",
        description="One run with its response body or command output, truncated.",
    )
    async def get_run(
        hook: HookRef,
        run_id: Annotated[UUID, Path(description="Id of the run.")],
        pool: Pool,
        principal: Reader,
    ):
        found = await find_hook(pool, hook)
        row = await pool.fetchrow("SELECT * FROM runs WHERE id = $1 AND hook_id = $2", run_id, found["id"])
        if row is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="run not found")
        return dict(row)

    # ---------------------------------------------------------------- scripts

    @app.get(
        "/scripts",
        response_model=ScriptList,
        tags=["Scripts"],
        summary="List scripts",
        description="The uploaded scripts, without their content, with the hooks that use each one.",
    )
    async def list_scripts(pool: Pool, principal: Reader):
        rows = await pool.fetch(f"{SCRIPT_SELECT} ORDER BY lower(s.name)")
        return {"items": [dict(r) for r in rows], "total": len(rows)}

    @app.post(
        "/scripts",
        response_model=ScriptOut,
        status_code=status.HTTP_201_CREATED,
        tags=["Scripts"],
        summary="Upload a script",
        description="Stores a shell script in the database. Windows line endings are converted.",
    )
    async def create_script(body: ScriptCreate, pool: Pool, principal: Writer, author: Author):
        content, size = script_bytes(body.content)
        try:
            script_id = await pool.fetchval(
                "INSERT INTO scripts (name, content, size_bytes, created_by, created_by_user_id) "
                "VALUES ($1, $2, $3, $4, $5) RETURNING id",
                body.name,
                content,
                size,
                author,
                principal.user_id,
            )
        except asyncpg.UniqueViolationError as exc:
            raise duplicate("script", body.name) from exc
        return dict(await pool.fetchrow(f"{SCRIPT_SELECT} WHERE s.id = $1", script_id))

    @app.get(
        "/scripts/{script}",
        response_model=ScriptOut,
        tags=["Scripts"],
        summary="Get a script",
        description="One script with its content.",
    )
    async def get_script(script: ScriptRef, pool: Pool, principal: Reader):
        found = await require_script(pool, script)
        return dict(await pool.fetchrow(f"{SCRIPT_SELECT} WHERE s.id = $1", found["id"]))

    @app.put(
        "/scripts/{script}",
        response_model=ScriptOut,
        tags=["Scripts"],
        summary="Replace a script",
        description="Replaces the content; the hooks that use it run the new one from their next run.",
    )
    async def replace_script(script: ScriptRef, body: ScriptReplace, pool: Pool, principal: Writer):
        content, size = script_bytes(body.content)
        found = await require_script(pool, script)
        await pool.execute(
            "UPDATE scripts SET content = $2, size_bytes = $3, updated_at = now() WHERE id = $1", found["id"], content, size
        )
        return dict(await pool.fetchrow(f"{SCRIPT_SELECT} WHERE s.id = $1", found["id"]))

    @app.delete(
        "/scripts/{script}",
        response_model=ScriptDeleteOut,
        tags=["Scripts"],
        summary="Delete a script",
        description="409 while a hook uses it.",
    )
    async def delete_script(script: ScriptRef, pool: Pool, principal: Writer):
        found = await require_script(pool, script)
        try:
            await pool.execute("DELETE FROM scripts WHERE id = $1", found["id"])
        except asyncpg.ForeignKeyViolationError as exc:
            row = await pool.fetchrow(f"{SCRIPT_SELECT} WHERE s.id = $1", found["id"])
            used = ", ".join(row["used_by"]) if row else ""
            raise HTTPException(
                status.HTTP_409_CONFLICT, detail=f"script '{found['name']}' is used by: {used}"
            ) from exc
        return {"name": found["name"], "status": "deleted"}

    return app


app = create_app()
