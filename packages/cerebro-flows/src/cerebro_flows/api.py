"""FastAPI app: categories, flow definitions (CRUD + versioning) and the "traffic
light" execution engine (luisjdev-pendientes/cerebro-flows).

Auth: every endpoint except /health requires `Authorization: Bearer <API_TOKEN>`.
Tokens are resolved against the shared `cerebro_auth` schema (owned by the
`cerebro-auth` service) - see `auth.py` for the full resolution algorithm. Token
management itself (create/list/revoke) no longer lives in this service.
"""

import json
import logging
import re
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from typing import Annotated, Any, Literal
from uuid import UUID

import asyncpg
from fastapi import Depends, FastAPI, Header, HTTPException, Path, Query, Request, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from cerebro_flows import engine
from cerebro_flows.diagram import flow_references, flow_to_mermaid
from cerebro_flows.auth import (
    Principal,
    get_principal,
    require_admin,
    require_scope,
)
from cerebro_flows.config import Settings, get_settings, require_api_token
from cerebro_flows.db import apply_migrations, check_health, create_pool, create_redis
from cerebro_flows.schema import InvalidFlowSchemaError, validate_flow_yaml, validate_submitted_flow_yaml

logger = logging.getLogger("cerebro_flows.api")

# Contents returned by one full listing or version history; a single item always fits.
MAX_RESPONSE_CHARS = 5_000_000


# --------------------------------------------------------------------------- models


class StrictIn(BaseModel):
    """Same criterion as cerebro-docs: an unknown field is a 422, it is never
    silently ignored."""

    model_config = ConfigDict(extra="forbid")


class CategoryCreate(StrictIn):
    slug: str = Field(
        min_length=1,
        max_length=100,
        description="Unique identifier used in URLs. It is referenced by token and group scopes.",
    )
    code: str = Field(
        min_length=1,
        max_length=20,
        description="Short prefix of the flow codes, such as `OPS`. Stored in upper case.",
    )
    name: str = Field(min_length=1, max_length=500, description="Display name.")
    description: str | None = Field(default=None, max_length=4000, description="What the category holds.")


class CategoryOut(BaseModel):
    id: UUID
    slug: str
    code: str
    name: str
    description: str | None
    created_at: datetime
    updated_at: datetime
    archived_at: datetime | None = None


class RunLogEntry(BaseModel):
    seq: int
    created_at: datetime
    run_id: UUID
    flow_code: str
    event_type: str
    step_id: str | None
    payload: dict[str, Any] | None


class RunLogOut(BaseModel):
    items: list[RunLogEntry]
    next: str | None  # pass as `before` (a `seq`) to read the next, older page


class CategoryUpdate(StrictIn):
    """Only the display data. The slug (tokens scope by it) and the code (flow ids like
    OPS-1 are built from it) never change."""

    name: str | None = Field(default=None, min_length=1, max_length=500, description="New display name.")
    description: str | None = Field(default=None, max_length=4000, description="New description; an empty string clears it.")


class CategoryDeleteOut(BaseModel):
    slug: str
    status: str
    flows_deleted: int


class FlowValidateIn(StrictIn):
    yaml_content: str = Field(min_length=1, description="Flow definition in YAML. Up to 256 KB, without anchors or aliases.")


class FlowCreate(StrictIn):
    category: str = Field(min_length=1, max_length=100, description="Slug of an existing category.")
    yaml_content: str = Field(min_length=1, description="Flow definition in YAML. Up to 256 KB, without anchors or aliases.")
    code: str | None = Field(
        default=None,
        max_length=40,
        description="`<category code>-<number>`, such as `OPS-7`. Assigned from the category when missing.",
    )


class FlowUpdate(StrictIn):
    yaml_content: str = Field(min_length=1, description="New definition in YAML, saved as the next version. Up to 256 KB, without anchors or aliases.")


class FlowOut(BaseModel):
    id: UUID
    code: str
    category: str
    name: str
    description: str | None
    status: str
    current_version: int
    yaml_content: str
    created_by: str | None
    created_at: datetime
    updated_at: datetime


class ActivityDay(BaseModel):
    date: str  # YYYY-MM-DD (UTC)
    created: int  # flow definitions created
    updated: int  # flow runs started


class ActivityResponse(BaseModel):
    days: list[ActivityDay]
    years: list[int] = []  # calendar years (UTC) with visible activity, newest first


class CategoryCount(BaseModel):
    slug: str
    name: str
    code: str  # the category's flow-code prefix, e.g. "OPS" in OPS-1
    count: int


class StatsOut(BaseModel):
    categories: int
    flows: int
    runs: int
    flows_by_category: list[CategoryCount] = []


class FlowListSummary(BaseModel):
    """A `view=summary` row of `GET /flows`: no `yaml_content`, only its length in characters."""

    id: UUID
    code: str
    category: str
    name: str
    description: str | None
    status: str
    current_version: int
    size_chars: int
    created_by: str | None
    created_at: datetime
    updated_at: datetime


class FlowSummary(BaseModel):
    id: UUID
    code: str
    category: str
    name: str
    description: str | None
    status: str
    current_version: int
    created_by: str | None
    created_at: datetime
    updated_at: datetime


class FlowBrowseResponse(BaseModel):
    items: list[FlowSummary]
    total: int


class FlowVersionOut(BaseModel):
    version_number: int
    yaml_content: str
    created_at: datetime


class FlowVersionSummary(BaseModel):
    """A `view=summary` row of `GET /flows/{code}/versions`."""

    version_number: int
    size_chars: int
    created_at: datetime


class FlowDiagramOut(BaseModel):
    code: str
    version: int
    format: str
    diagram: str


class FlowReferenceOut(BaseModel):
    ref: str
    kind: Literal["metadata", "prompt"]
    step_id: str | None = None


class RunSummary(BaseModel):
    run_id: UUID
    flow_code: str
    flow_name: str
    category: str
    definition_version: int
    status: str  # in_progress | completed | aborted
    started_at: datetime
    completed_at: datetime | None
    current_step_id: str | None = None  # only while in progress and not expired
    awaiting_approval: bool = False  # current step has a required checkpoint nobody approved
    expired: bool = False  # still in_progress in the DB, but its Redis pointer expired


class RunBrowseResponse(BaseModel):
    items: list[RunSummary]
    total: int


class RunEventOut(BaseModel):
    event_type: str
    step_id: str | None
    payload: Any = None
    created_at: datetime


class DecisionIn(StrictIn):
    decision: str | None = Field(default=None, max_length=1000, description="Branch to follow. Required on a decision step.")


class ReasonIn(StrictIn):
    reason: str = Field(min_length=1, max_length=4000, description="Why the checkpoint is rejected.")


class OptionalReasonIn(StrictIn):
    reason: str | None = Field(default=None, max_length=4000, description="Why the run is aborted.")


class RunStateOut(BaseModel):
    run_id: str
    status: str
    step: Any = None


# --------------------------------------------------------------------------- app wiring


class CategorySize(BaseModel):
    category: str
    flows: int
    chars: int  # YAML of the current versions
    history_chars: int  # YAML of the older versions


class FlowsSizeTotals(BaseModel):
    flows: int
    chars: int
    history_chars: int


class LargestFlow(BaseModel):
    code: str
    name: str
    size_chars: int


class FlowsSizeOut(BaseModel):
    categories: list[CategorySize]
    totals: FlowsSizeTotals
    top: list[LargestFlow]


# What is not archived, on `flow_definitions f` joined to `flow_categories c`: the flow itself, then
# its category.
_CURRENT = ["f.status = 'active'", "c.archived_at IS NULL"]


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        require_api_token(settings.api_token)
        pool = await create_pool(settings)
        redis_client = create_redis(settings)
        applied = await apply_migrations(pool, settings)
        if applied:
            logger.info("applied migrations: %s", applied)

        app.state.pool = pool
        app.state.redis = redis_client
        app.state.settings = settings
        try:
            yield
        finally:
            await redis_client.aclose()
            await pool.close()

    # No Swagger or ReDoc pages: they load scripts from a CDN on the portal's origin. The API reference
    # is /docs/api of the documentation site; /openapi.json stays.
    app = FastAPI(title="cerebro-flows", version="0.1.0", lifespan=lifespan, docs_url=None, redoc_url=None)

    @app.exception_handler(engine.RunBusyError)
    async def run_busy(request: Request, exc: engine.RunBusyError) -> JSONResponse:
        return JSONResponse(status_code=status.HTTP_409_CONFLICT, content={"detail": str(exc)})

    # ---------------------------------------------------------------- dependencies

    def get_pool(request: Request) -> asyncpg.Pool:
        return request.app.state.pool

    def get_redis(request: Request):
        return request.app.state.redis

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

    def require_category_allowed(principal: Principal, slug: str) -> None:
        if not principal.category_allowed(slug):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"token '{principal.name}' is not allowed to access category '{slug}'",
            )

    def require_owner_allowed(
        principal: Principal, owner_user_id: UUID | None, *, detail: str = "flow not found"
    ) -> None:
        """The ownership gate (`principal.owner_filter`), separate from and
        additional to `require_category_allowed`. A definition outside the
        principal's ownership scope is treated as not found (same as excluding it
        from GET /flows), so its existence isn't leaked to callers who can't list it.
        Call it before the category gate, whose 403 would reveal that the flow exists;
        `detail` is the endpoint's own not-found message."""
        owner_filter = principal.owner_filter
        if owner_filter is None:
            return
        if "user_id" in owner_filter:
            allowed = owner_user_id == owner_filter["user_id"]
        else:
            allowed = owner_user_id in owner_filter["user_id_in"]
        if not allowed:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=detail)

    def read_condition(principal: Principal, params: list[Any]) -> str | None:
        """The ownership gate for reading, on `flow_definitions f` joined to `flow_categories c`:
        the owner filter, widened to the categories shared with a `user` by a group."""
        owner_filter = principal.owner_filter
        if owner_filter is None:
            return None
        if "user_id" in owner_filter:
            params.append(owner_filter["user_id"])
            own = f"f.owner_user_id = ${len(params)}"
        else:
            params.append(owner_filter["user_id_in"])
            own = f"f.owner_user_id = ANY(${len(params)}::uuid[])"
        if not principal.shared_categories:
            return own
        params.append(sorted(principal.shared_categories))
        return f"({own} OR c.slug = ANY(${len(params)}::text[]))"

    def require_readable(
        principal: Principal, owner_user_id: UUID | None, slug: str, *, detail: str = "flow not found"
    ) -> None:
        if slug not in principal.shared_categories:
            require_owner_allowed(principal, owner_user_id, detail=detail)

    def require_writable(
        principal: Principal, owner_user_id: UUID | None, slug: str, *, detail: str = "flow not found"
    ) -> None:
        """Changing or running a flow takes ownership: one the caller can only read is a 403."""
        if slug in principal.shared_categories and owner_user_id != principal.user_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="you can read this flow, but only its owner can change or run it",
            )
        require_owner_allowed(principal, owner_user_id, detail=detail)

    def listed_condition(principal: Principal, params: list[Any]) -> str | None:
        """Which categories (`c`) a `user` is told about: those they created, hold flows in, or
        a group grants by name. Using one by its exact slug is not limited by this."""
        if principal.access_level != "user" or principal.user_id is None:
            return None
        params.append(principal.user_id)
        user = len(params)
        params.append(sorted(principal.shared_categories))
        return (
            f"(c.created_by_user_id = ${user} OR c.slug = ANY(${len(params)}::text[]) OR EXISTS "
            f"(SELECT 1 FROM flow_definitions f WHERE f.category_id = c.id AND f.owner_user_id = ${user}))"
        )

    async def require_unreserved(db: asyncpg.Pool, principal: Principal, slug: str) -> None:
        """A slug that a group's access names can only be given to a category by an admin."""
        if principal.access_level == "admin":
            return
        if await db.fetchval(
            "SELECT EXISTS (SELECT 1 FROM cerebro_auth.group_scopes "
            "WHERE module_scopes -> 'flows' -> 'categories' ? $1)",
            slug,
        ):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"category slug '{slug}' is reserved by a group's access - only an admin can use it",
            )

    def refuse_archived_category(slug: str) -> None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"category '{slug}' is archived - no flow in it can be created, edited or started until "
                "it is restored (POST /categories/{slug}/unarchive)"
            ),
        )

    def require_flow_active(code: str, flow_status: str, category: str, category_archived_at: datetime | None) -> None:
        """409 when the flow or its category is archived."""
        if category_archived_at is not None:
            refuse_archived_category(category)
        if flow_status == "archived":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"flow '{code}' is archived - restore it first (POST /flows/{code}/unarchive)",
            )

    async def require_response_size(pool: asyncpg.Pool, sql: str, params: list[Any], advice: str) -> None:
        """413 when the `yaml_content` of the rows of `sql` is too much for one response."""
        row = await pool.fetchrow(
            f"SELECT count(*) AS n, coalesce(sum(char_length(yaml_content)), 0) AS chars FROM ({sql}) AS page", *params
        )
        if row["n"] > 1 and row["chars"] > MAX_RESPONSE_CHARS:
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail=f"{row['chars']} characters of YAML, over the limit of {MAX_RESPONSE_CHARS} - {advice}",
            )

    def row_to_flow_out(row: asyncpg.Record | dict[str, Any]) -> dict[str, Any]:
        data = dict(row)
        data.pop("category_id", None)
        return data

    # ---------------------------------------------------------------- health / stats

    @app.get(
        "/health",
        tags=["Service"],
        summary="Check that the service is up",
        description="Answers `ok` when the service can reach its database. Needs no token.",
    )
    async def health(request: Request) -> dict[str, Any]:
        ok = await check_health(request.app.state.pool, request.app.state.redis)
        if not ok:
            raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="database or redis unreachable")
        return {"status": "ok"}

    @app.get(
        "/stats",
        response_model=StatsOut,
        tags=["Insights"],
        summary="Get flow statistics",
        description="Counts of categories, flows and runs visible to the token.",
    )
    async def get_stats(
        pool: Annotated[asyncpg.Pool, Depends(get_pool)],
        principal: Annotated[Principal, Depends(require_scope("read"))],
        include_archived: Annotated[bool, Query(description="Also include archived flows and categories.")] = False,
    ):
        # Categories have no owner; flows and runs are counted through the same category
        # scope and ownership gate as the listings (a run belongs to its definition).
        category_params: list[Any] = []
        category_filters: list[str] = [] if include_archived else ["c.archived_at IS NULL"]
        if principal.allowed_categories is not None:
            category_params.append(list(principal.allowed_categories))
            category_filters.append(f"c.slug = ANY(${len(category_params)}::text[])")
        listed = listed_condition(principal, category_params)
        if listed:
            category_filters.append(listed)
        categories = await pool.fetchval(
            "SELECT count(*) FROM flow_categories c"
            + (f" WHERE {' AND '.join(category_filters)}" if category_filters else ""),
            *category_params,
        )
        params: list[Any] = []
        filters = _scope_filters(principal, params)
        if not include_archived:
            filters += _CURRENT
        where = f"WHERE {' AND '.join(filters)}" if filters else ""
        visible = "FROM flow_definitions f JOIN flow_categories c ON c.id = f.category_id"
        flows = await pool.fetchval(f"SELECT count(*) {visible} {where}", *params)
        runs = await pool.fetchval(f"SELECT count(*) {visible} JOIN flow_runs r ON r.definition_id = f.id {where}", *params)
        # Per-category breakdown (portal pie chart).
        rows = await pool.fetch(
            f"""
            SELECT c.slug, c.name, c.code, count(*)::int AS count
            FROM flow_definitions f JOIN flow_categories c ON c.id = f.category_id
            {where} GROUP BY c.slug, c.name, c.code ORDER BY count(*) DESC, c.name
            """,
            *params,
        )
        return StatsOut(
            categories=categories,
            flows=flows,
            runs=runs,
            flows_by_category=[CategoryCount(**dict(r)) for r in rows],
        )

    # ---------------------------------------------------------------- size

    @app.get(
        "/size",
        response_model=FlowsSizeOut,
        tags=["Insights"],
        summary="Get stored size",
        description="Characters of flow YAML per category, in total, and the largest flows.",
    )
    async def get_size(
        pool: Annotated[asyncpg.Pool, Depends(get_pool)],
        principal: Annotated[Principal, Depends(require_scope("read"))],
        category: Annotated[str | None, Query(description="Only this category (slug).")] = None,
        top: Annotated[int, Query(ge=1, le=50, description="How many of the largest items to list.")] = 10,
        include_archived: Annotated[bool, Query(description="Also include archived flows and categories.")] = False,
    ):
        """Size in characters of the stored flow YAML, per category (largest first) and in
        total, plus the `top` largest flows. Same visibility as `GET /flows`: a `category`
        outside the token's scope is a 403, and the ownership gate applies."""
        if category is not None:
            require_category_allowed(principal, category)
        params: list[Any] = []
        filters = _scope_filters(principal, params)
        if category is not None:
            params.append(category)
            filters.append(f"c.slug = ${len(params)}")
        if not include_archived:
            # Naming an archived category still shows what it holds; a flow archived on its own does not.
            filters += _CURRENT if category is None else _CURRENT[:1]
        where = f"WHERE {' AND '.join(filters)}" if filters else ""

        rows = await pool.fetch(
            f"""
            SELECT c.slug AS category, count(*) AS flows,
                   coalesce(sum(s.chars), 0)::bigint AS chars,
                   coalesce(sum(s.history_chars), 0)::bigint AS history_chars
            FROM flow_definitions f
            JOIN flow_categories c ON c.id = f.category_id
            LEFT JOIN LATERAL (
                SELECT sum(char_length(v.yaml_content)) FILTER (WHERE v.version_number = f.current_version) AS chars,
                       sum(char_length(v.yaml_content)) FILTER (WHERE v.version_number <> f.current_version)
                           AS history_chars
                FROM flow_definition_versions v WHERE v.definition_id = f.id
            ) s ON true
            {where}
            GROUP BY c.slug
            ORDER BY chars DESC, c.slug
            """,
            *params,
        )
        largest = await pool.fetch(
            f"""
            SELECT f.code, f.name, char_length(v.yaml_content) AS size_chars
            FROM flow_definitions f
            JOIN flow_categories c ON c.id = f.category_id
            JOIN flow_definition_versions v ON v.definition_id = f.id AND v.version_number = f.current_version
            {where}
            ORDER BY size_chars DESC, f.code
            LIMIT ${len(params) + 1}
            """,
            *params,
            top,
        )
        categories = [CategorySize(**dict(r)) for r in rows]
        totals = {field: sum(getattr(c, field) for c in categories) for field in FlowsSizeTotals.model_fields}
        return FlowsSizeOut(
            categories=categories,
            totals=FlowsSizeTotals(**totals),
            top=[LargestFlow(**dict(r)) for r in largest],
        )

    # ---------------------------------------------------------------- activity

    @app.get(
        "/activity",
        response_model=ActivityResponse,
        tags=["Insights"],
        summary="Get activity per day",
        description="Flows created and runs started on each day with activity, and the years that have any.",
    )
    async def activity(
        pool: Annotated[asyncpg.Pool, Depends(get_pool)],
        principal: Annotated[Principal, Depends(require_scope("read"))],
        days: Annotated[int, Query(ge=1, le=730, description="Size of the rolling window in days. Ignored when `year` is given.")] = 365,
        year: Annotated[int | None, Query(ge=2000, le=2100, description="Calendar year (UTC) to report instead of the rolling window.")] = None,
    ):
        """Per-day counts of flow definitions created (`created`) and runs started
        (`updated`), for the last `days` days or for the calendar `year` (days without
        activity are omitted), plus the years that have any visible activity. Honors
        the token's category scope and the ownership gate on definitions."""
        # `year` (calendar year, UTC) overrides the rolling `days` window.
        if year is not None:
            start, end = datetime(year, 1, 1, tzinfo=timezone.utc), datetime(year + 1, 1, 1, tzinfo=timezone.utc)
        else:
            end = datetime.now(timezone.utc) + timedelta(days=1)
            start = end - timedelta(days=days + 1)

        def scope(params: list[Any]) -> str:
            filters: list[str] = list(_CURRENT)
            if principal.allowed_categories is not None:
                params.append(list(principal.allowed_categories))
                filters.append(f"c.slug = ANY(${len(params)}::text[])")
            owned = read_condition(principal, params)
            if owned:
                filters.append(owned)
            return "".join(f" AND {f}" for f in filters)

        params: list[Any] = [start, end]
        extra = scope(params)
        rows = await pool.fetch(
            f"""
            WITH ev AS (
                SELECT (f.created_at AT TIME ZONE 'UTC')::date AS day, 1 AS created, 0 AS updated
                FROM flow_definitions f JOIN flow_categories c ON c.id = f.category_id
                WHERE f.created_at >= $1 AND f.created_at < $2{extra}
                UNION ALL
                SELECT (r.started_at AT TIME ZONE 'UTC')::date, 0, 1
                FROM flow_runs r
                JOIN flow_definitions f ON f.id = r.definition_id
                JOIN flow_categories c ON c.id = f.category_id
                WHERE r.started_at >= $1 AND r.started_at < $2{extra}
            )
            SELECT day, sum(created)::int AS created, sum(updated)::int AS updated
            FROM ev GROUP BY day ORDER BY day
            """,
            *params,
        )
        year_params: list[Any] = []
        year_extra = scope(year_params)
        year_rows = await pool.fetch(
            f"""
            SELECT DISTINCT y FROM (
                SELECT extract(year FROM f.created_at AT TIME ZONE 'UTC')::int AS y
                FROM flow_definitions f JOIN flow_categories c ON c.id = f.category_id WHERE true{year_extra}
                UNION
                SELECT extract(year FROM r.started_at AT TIME ZONE 'UTC')::int
                FROM flow_runs r
                JOIN flow_definitions f ON f.id = r.definition_id
                JOIN flow_categories c ON c.id = f.category_id WHERE true{year_extra}
            ) t ORDER BY y DESC
            """,
            *year_params,
        )
        return ActivityResponse(
            days=[ActivityDay(date=r["day"].isoformat(), created=r["created"], updated=r["updated"]) for r in rows],
            years=[r["y"] for r in year_rows],
        )

    # ---------------------------------------------------------------- categories

    @app.post(
        "/categories",
        status_code=status.HTTP_201_CREATED,
        response_model=CategoryOut,
        tags=["Categories"],
        summary="Create a category",
        description="Creates a category of flows. Its code is the prefix of the flow codes.",
    )
    async def create_category(
        body: CategoryCreate,
        pool: Annotated[asyncpg.Pool, Depends(get_pool)],
        principal: Annotated[Principal, Depends(require_scope("write"))],
    ):
        require_category_allowed(principal, body.slug)
        await require_unreserved(pool, principal, body.slug)
        try:
            row = await pool.fetchrow(
                """
                INSERT INTO flow_categories (slug, code, name, description, created_by_user_id)
                VALUES ($1, $2, $3, $4, $5)
                RETURNING id, slug, code, name, description, created_at, updated_at, archived_at
                """,
                body.slug,
                body.code.upper(),
                body.name,
                body.description,
                principal.user_id,
            )
        except asyncpg.UniqueViolationError as exc:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"category slug '{body.slug}' or code '{body.code}' already exists",
            ) from exc
        return dict(row)

    @app.patch(
        "/categories/{slug}",
        response_model=CategoryOut,
        tags=["Categories"],
        summary="Edit a category",
        description="Changes the name or description. Only its creator or an admin can.",
    )
    async def update_category(
        slug: Annotated[str, Path(description="Slug of the category.")],
        body: CategoryUpdate,
        pool: Annotated[asyncpg.Pool, Depends(get_pool)],
        principal: Annotated[Principal, Depends(require_scope("write"))],
    ):
        """Edits a category's name/description (portal-only, no client/MCP/CLI mirror). Only
        the user who created the category, or an admin, can."""
        require_category_allowed(principal, slug)
        sets: list[str] = []
        params: list[Any] = []
        if body.name is not None:
            params.append(body.name)
            sets.append(f"name = ${len(params)}")
        if body.description is not None:
            params.append(body.description.strip() or None)
            sets.append(f"description = ${len(params)}")
        if not sets:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="nothing to update")
        params.append(slug)
        async with pool.acquire() as conn:
            async with conn.transaction():
                old = await conn.fetchrow(
                    "SELECT created_by_user_id FROM flow_categories WHERE slug = $1 FOR UPDATE", slug
                )
                if old is None:
                    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"category '{slug}' not found")
                if not principal.may_modify(old["created_by_user_id"]):
                    raise HTTPException(
                        status_code=status.HTTP_403_FORBIDDEN,
                        detail=f"only the user who created category '{slug}', or an admin, can modify it",
                    )
                row = await conn.fetchrow(
                    f"""
                    UPDATE flow_categories SET {", ".join(sets)}, updated_at = now() WHERE slug = ${len(params)}
                    RETURNING id, slug, code, name, description, created_at, updated_at, archived_at
                    """,
                    *params,
                )
        return dict(row)

    async def set_category_archived(
        pool: asyncpg.Pool, principal: Principal, slug: str, archived: bool
    ) -> dict[str, Any]:
        require_category_allowed(principal, slug)
        async with pool.acquire() as conn:
            async with conn.transaction():
                old = await conn.fetchrow(
                    "SELECT created_by_user_id FROM flow_categories WHERE slug = $1 FOR UPDATE", slug
                )
                if old is None:
                    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"category '{slug}' not found")
                if not principal.may_modify(old["created_by_user_id"]):
                    raise HTTPException(
                        status_code=status.HTTP_403_FORBIDDEN,
                        detail=f"only the user who created category '{slug}', or an admin, can modify it",
                    )
                # Archiving twice keeps the first date.
                row = await conn.fetchrow(
                    "UPDATE flow_categories SET archived_at = CASE WHEN $2 THEN coalesce(archived_at, now()) END, "
                    "updated_at = now() WHERE slug = $1 "
                    "RETURNING id, slug, code, name, description, created_at, updated_at, archived_at",
                    slug,
                    archived,
                )
        return dict(row)

    @app.post(
        "/categories/{slug}/archive",
        response_model=CategoryOut,
        tags=["Categories"],
        summary="Archive a category",
        description=(
            "Takes a category and its flows out of listings, and refuses new, edited or started flows in "
            "it. Nothing is deleted and runs in progress go on. Only its creator or an admin can."
        ),
    )
    async def archive_category(
        slug: Annotated[str, Path(description="Slug of the category.")],
        pool: Annotated[asyncpg.Pool, Depends(get_pool)],
        principal: Annotated[Principal, Depends(require_scope("write"))],
    ):
        return await set_category_archived(pool, principal, slug, True)

    @app.post(
        "/categories/{slug}/unarchive",
        response_model=CategoryOut,
        tags=["Categories"],
        summary="Restore a category",
        description="Brings an archived category back. Only its creator or an admin can.",
    )
    async def unarchive_category(
        slug: Annotated[str, Path(description="Slug of the category.")],
        pool: Annotated[asyncpg.Pool, Depends(get_pool)],
        principal: Annotated[Principal, Depends(require_scope("write"))],
    ):
        return await set_category_archived(pool, principal, slug, False)

    @app.delete(
        "/categories/{slug}",
        response_model=CategoryDeleteOut,
        tags=["Categories"],
        summary="Delete a category",
        description=(
            "Permanently deletes a category. It fails with 409 while it has flows, unless "
            "`force=true`, which deletes them with their versions and runs. Admins only."
        ),
    )
    async def delete_category(
        slug: Annotated[str, Path(description="Slug of the category.")],
        pool: Annotated[asyncpg.Pool, Depends(get_pool)],
        principal: Annotated[Principal, Depends(require_admin())],
        force: Annotated[bool, Query(description="Also permanently delete its flows, versions and runs.")] = False,
    ):
        """409 while the category still has flows, unless `?force=true`: the FKs' ON DELETE
        CASCADE then remove its flows, their versions and their runs. `admin`-only, like
        deleting a docs category or a memory context (destructive)."""
        require_category_allowed(principal, slug)
        async with pool.acquire() as conn:
            async with conn.transaction():
                category_id = await conn.fetchval("SELECT id FROM flow_categories WHERE slug = $1 FOR UPDATE", slug)
                if category_id is None:
                    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"category '{slug}' not found")
                count = await conn.fetchval("SELECT count(*) FROM flow_definitions WHERE category_id = $1", category_id)
                if count > 0 and not force:
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail=(
                            f"category '{slug}' still has {count} flows - "
                            "pass ?force=true to hard-delete them (with their versions and runs) along with the category"
                        ),
                    )
                await conn.execute("DELETE FROM flow_categories WHERE id = $1", category_id)
        return {"slug": slug, "status": "deleted", "flows_deleted": count}

    @app.get(
        "/categories",
        response_model=list[CategoryOut],
        tags=["Categories"],
        summary="List categories",
        description="Lists the flow categories the token can see.",
    )
    async def list_categories(
        pool: Annotated[asyncpg.Pool, Depends(get_pool)],
        principal: Annotated[Principal, Depends(require_scope("read"))],
        include_archived: Annotated[bool, Query(description="Also list archived categories.")] = False,
    ):
        params: list[Any] = []
        conditions = [c for c in (listed_condition(principal, params),) if c]
        if not include_archived:
            conditions.append("c.archived_at IS NULL")
        rows = await pool.fetch(
            "SELECT c.id, c.slug, c.code, c.name, c.description, c.created_at, c.updated_at, c.archived_at "
            f"FROM flow_categories c {'WHERE ' + ' AND '.join(conditions) if conditions else ''} ORDER BY c.created_at",
            *params,
        )
        return [dict(r) for r in rows if principal.category_allowed(r["slug"])]

    # ---------------------------------------------------------------- flow definitions: validate/create/read/list

    @app.post(
        "/flows/validate",
        tags=["Flows"],
        summary="Validate a flow",
        description="Checks a flow definition without saving it. Errors name the step and field at fault.",
    )
    async def validate_flow(body: FlowValidateIn, principal: Annotated[Principal, Depends(require_scope("write"))]):
        try:
            validate_submitted_flow_yaml(body.yaml_content)
        except InvalidFlowSchemaError as exc:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
        return {"valid": True}

    @app.post(
        "/flows",
        status_code=status.HTTP_201_CREATED,
        response_model=FlowOut,
        tags=["Flows"],
        summary="Create a flow",
        description="Saves a new flow from its YAML. The code is assigned from the category unless you give one.",
    )
    async def create_flow(
        body: FlowCreate,
        pool: Annotated[asyncpg.Pool, Depends(get_pool)],
        creator: Annotated[str, Depends(created_by_name)],
        principal: Annotated[Principal, Depends(require_scope("write"))],
    ):
        require_category_allowed(principal, body.category)
        try:
            parsed = validate_submitted_flow_yaml(body.yaml_content)
        except InvalidFlowSchemaError as exc:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc

        async with pool.acquire() as conn:
            async with conn.transaction():
                category = await conn.fetchrow(
                    "SELECT id, slug, code, archived_at FROM flow_categories WHERE slug = $1 FOR UPDATE",
                    body.category,
                )
                if category is None:
                    raise HTTPException(
                        status_code=status.HTTP_404_NOT_FOUND,
                        detail=f"category '{body.category}' does not exist - create it first with flow_create_category",
                    )

                if category["archived_at"] is not None:
                    refuse_archived_category(category["slug"])

                # Codes are unique across categories, so each category only uses its own prefix:
                # nobody can take the codes another category is going to be given. Flows saved
                # before this rule keep whatever code they have.
                numbered = re.compile(rf"{re.escape(category['code'])}-([0-9]{{1,18}})")
                if body.code:
                    match = numbered.fullmatch(body.code)
                    if match is None or len(match.group(1)) > 9:
                        raise HTTPException(
                            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                            detail=(
                                f"the code of a flow in category '{category['slug']}' must be "
                                f"'{category['code']}-<number>' (up to 9 digits) - leave it out to get the next one"
                            ),
                        )
                    code = body.code
                else:
                    existing_codes = await conn.fetch(
                        "SELECT code, category_id FROM flow_definitions WHERE starts_with(code, $1)",
                        f"{category['code']}-",
                    )
                    used: set[int] = set()
                    last = 0
                    for row in existing_codes:
                        match = numbered.fullmatch(row["code"])
                        if match is None:
                            continue
                        used.add(int(match.group(1)))
                        if row["category_id"] == category["id"] and len(match.group(1)) <= 9:
                            last = max(last, int(match.group(1)))
                    next_seq = last + 1
                    while next_seq in used:  # taken by a flow saved before codes were checked
                        next_seq += 1
                    code = f"{category['code']}-{next_seq}"

                try:
                    def_row = await conn.fetchrow(
                        """
                        INSERT INTO flow_definitions (category_id, code, name, description, created_by, owner_user_id)
                        VALUES ($1, $2, $3, $4, $5, $6)
                        RETURNING id, category_id, code, name, description, status, current_version, created_by, created_at, updated_at
                        """,
                        category["id"],
                        code,
                        parsed.metadata.name,
                        parsed.metadata.description,
                        creator,
                        principal.user_id,
                    )
                except asyncpg.UniqueViolationError as exc:
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail=f"a flow with code '{code}' already exists (GET /flows/{code}) - use PATCH /flows/{{code}} (flow_update) to edit it",
                    ) from exc

                await conn.execute(
                    "INSERT INTO flow_definition_versions (definition_id, version_number, yaml_content) VALUES ($1, 1, $2)",
                    def_row["id"],
                    body.yaml_content,
                )

        return row_to_flow_out({**dict(def_row), "category": category["slug"], "yaml_content": body.yaml_content})

    async def _fetch_flow(pool: asyncpg.Pool, code: str) -> asyncpg.Record | None:
        return await pool.fetchrow(
            """
            SELECT f.id, f.code, c.slug AS category, f.name, f.description, f.status, f.current_version,
                   f.created_by, f.owner_user_id, f.created_at, f.updated_at, v.yaml_content
            FROM flow_definitions f
            JOIN flow_categories c ON c.id = f.category_id
            JOIN flow_definition_versions v ON v.definition_id = f.id AND v.version_number = f.current_version
            WHERE f.code = $1
            """,
            code,
        )

    # ---------------------------------------------------------------- portal listings
    # Consumed by cerebro-portal only (paginated/sortable/searchable, with a total), so
    # there is deliberately no client/MCP/CLI mirror -- same stance as cerebro-docs'
    # `GET /documents/browse`. Registered before `/flows/{code}` so `browse` is not
    # taken for a flow code.

    def _scope_filters(principal: Principal, params: list[Any]) -> list[str]:
        """Category scope + ownership gate on the flow definition (`f`) joined to its category (`c`)."""
        filters: list[str] = []
        if principal.allowed_categories is not None:
            params.append(list(principal.allowed_categories))
            filters.append(f"c.slug = ANY(${len(params)}::text[])")
        owned = read_condition(principal, params)
        if owned:
            filters.append(owned)
        return filters

    @app.get(
        "/flows/browse",
        response_model=FlowBrowseResponse,
        tags=["Flows"],
        summary="Browse flows",
        description="Paginated, sortable and searchable list with a total, for tables.",
    )
    async def browse_flows(
        pool: Annotated[asyncpg.Pool, Depends(get_pool)],
        principal: Annotated[Principal, Depends(require_scope("read"))],
        category: Annotated[str | None, Query(description="Only this category (slug).")] = None,
        q: Annotated[str | None, Query(max_length=200, description="Part of the name, code or description.")] = None,
        sort: Annotated[Literal["updated_at", "created_at", "code", "name", "category"], Query(description="Field to sort by.")] = "updated_at",
        order: Annotated[Literal["asc", "desc"], Query(description="Sort direction.")] = "desc",
        limit: Annotated[int, Query(ge=1, le=100, description="Maximum number of items to return.")] = 20,
        offset: Annotated[int, Query(ge=0, description="Number of items to skip, for pagination.")] = 0,
        include_archived: Annotated[bool, Query(description="Also include archived flows and categories.")] = False,
        status_: Annotated[
            Literal["archived"] | None,
            Query(alias="status", description="`archived` lists only the archived flows of categories that are not archived."),
        ] = None,
    ):
        if category is not None:
            require_category_allowed(principal, category)
        params: list[Any] = []
        filters = _scope_filters(principal, params)
        if category is not None:
            params.append(category)
            filters.append(f"c.slug = ${len(params)}")
        if status_ == "archived":
            filters += ["f.status = 'archived'", _CURRENT[1]]
        elif not include_archived:
            filters += _CURRENT if category is None else _CURRENT[:1]
        if q and q.strip():
            escaped = q.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            params.append(f"%{escaped}%")
            n = len(params)
            filters.append(f"(f.name ILIKE ${n} OR f.code ILIKE ${n} OR coalesce(f.description, '') ILIKE ${n})")
        where = (" WHERE " + " AND ".join(filters)) if filters else ""
        column = {
            "updated_at": "f.updated_at",
            "created_at": "f.created_at",
            "code": "f.code",
            "name": "lower(f.name)",
            "category": "c.slug",
        }[sort]
        direction = "ASC" if order == "asc" else "DESC"
        total = await pool.fetchval(
            f"SELECT count(*) FROM flow_definitions f JOIN flow_categories c ON c.id = f.category_id{where}", *params
        )
        rows = await pool.fetch(
            f"""
            SELECT f.id, f.code, c.slug AS category, f.name, f.description, f.status, f.current_version,
                   f.created_by, f.created_at, f.updated_at
            FROM flow_definitions f JOIN flow_categories c ON c.id = f.category_id
            {where}
            ORDER BY {column} {direction}, f.id
            LIMIT ${len(params) + 1} OFFSET ${len(params) + 2}
            """,
            *params,
            limit,
            offset,
        )
        return {"items": [dict(r) for r in rows], "total": total}

    @app.get(
        "/runs",
        response_model=RunBrowseResponse,
        tags=["Runs"],
        summary="List runs",
        description="Runs of the flows the token can see, newest first by default.",
    )
    async def browse_runs(
        pool: Annotated[asyncpg.Pool, Depends(get_pool)],
        redis_client: Annotated[Any, Depends(get_redis)],
        principal: Annotated[Principal, Depends(require_scope("read"))],
        run_status: Annotated[Literal["in_progress", "completed", "aborted", "all"], Query(alias="status", description="Only runs in this state.")] = "all",
        awaiting: Annotated[bool, Query(description="Only runs waiting for someone to approve a checkpoint.")] = False,
        flow: Annotated[str | None, Query(description="Only runs of this flow (code).")] = None,
        category: Annotated[str | None, Query(description="Only this category (slug).")] = None,
        q: Annotated[str | None, Query(max_length=200, description="Part of the flow code, flow name or run id.")] = None,
        sort: Annotated[Literal["started_at", "completed_at", "status", "flow_code"], Query(description="Field to sort by.")] = "started_at",
        order: Annotated[Literal["asc", "desc"], Query(description="Sort direction.")] = "desc",
        limit: Annotated[int, Query(ge=1, le=100, description="Maximum number of items to return.")] = 20,
        offset: Annotated[int, Query(ge=0, description="Number of items to skip, for pagination.")] = 0,
        include_archived: Annotated[bool, Query(description="Also list finished runs of archived flows. Runs in progress and runs of a named `flow` or `category` are always listed.")] = False,
    ):
        """Runs of the flows the caller can see. `q` is a case and accent insensitive substring of the
        flow code, the flow name or the run id. `awaiting=true` keeps only in-progress runs
        stopped at a checkpoint nobody approved (the approval queue); that position lives in
        Redis, so that mode is filtered in memory (capped to the 1000 most recent in-progress runs)."""
        if category is not None:
            require_category_allowed(principal, category)
        params: list[Any] = []
        filters = _scope_filters(principal, params)
        if category is not None:
            params.append(category)
            filters.append(f"c.slug = ${len(params)}")
        if flow is not None:
            params.append(flow)
            filters.append(f"f.code = ${len(params)}")
        if q and q.strip():
            escaped = q.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            params.append(f"%{escaped}%")
            n = len(params)
            filters.append(
                "("
                + " OR ".join(f"public.unaccent({column}) ILIKE public.unaccent(${n})" for column in ("f.code", "f.name", "r.run_id::text"))
                + ")"
            )
        if flow is None and category is None and not include_archived:
            filters.append(f"(r.status = 'in_progress' OR ({' AND '.join(_CURRENT)}))")
        if awaiting:
            run_status = "in_progress"
        if run_status != "all":
            params.append(run_status)
            filters.append(f"r.status = ${len(params)}")
        where = (" WHERE " + " AND ".join(filters)) if filters else ""
        base = """
            FROM flow_runs r
            JOIN flow_definitions f ON f.id = r.definition_id
            JOIN flow_categories c ON c.id = f.category_id
        """
        columns = """
            r.run_id, r.definition_id, r.definition_version, r.status, r.started_at, r.completed_at,
            f.code AS flow_code, f.name AS flow_name, c.slug AS category
        """
        sort_col = {
            "started_at": "r.started_at",
            "completed_at": "r.completed_at",
            "status": "r.status",
            "flow_code": "f.code",
        }[sort]
        direction = "ASC" if order == "asc" else "DESC"

        def shape(row: asyncpg.Record, live: dict[str, dict[str, Any]]) -> dict[str, Any]:
            item = {k: row[k] for k in ("run_id", "definition_version", "status", "started_at", "completed_at", "flow_code", "flow_name", "category")}
            item.update(live.get(str(row["run_id"]), {}))
            return item

        if awaiting:
            rows = await pool.fetch(
                f"SELECT {columns} {base}{where} ORDER BY r.started_at DESC LIMIT 1000", *params
            )
            live = await engine.describe_in_progress(pool, redis_client, [dict(r) for r in rows])
            kept = [r for r in rows if live[str(r["run_id"])]["awaiting_approval"]]
            return {"items": [shape(r, live) for r in kept[offset : offset + limit]], "total": len(kept)}

        total = await pool.fetchval(f"SELECT count(*) {base}{where}", *params)
        rows = await pool.fetch(
            f"""
            SELECT {columns} {base}{where}
            ORDER BY {sort_col} {direction} NULLS LAST, r.run_id
            LIMIT ${len(params) + 1} OFFSET ${len(params) + 2}
            """,
            *params,
            limit,
            offset,
        )
        live = await engine.describe_in_progress(pool, redis_client, [dict(r) for r in rows if r["status"] == "in_progress"])
        return {"items": [shape(r, live) for r in rows], "total": total}

    @app.get(
        "/logs",
        response_model=RunLogOut,
        tags=["Audit"],
        summary="List run events",
        description="Every event of every run, newest first. Admins only.",
    )
    async def get_logs(
        pool: Annotated[asyncpg.Pool, Depends(get_pool)],
        principal: Annotated[Principal, Depends(require_admin())],
        limit: Annotated[int, Query(ge=1, le=1000, description="Maximum number of items to return.")] = 200,
        before: Annotated[int | None, Query(ge=1, description="Cursor: pass the `next` value of the previous page to read older entries.")] = None,
        flow: Annotated[str | None, Query(description="Only events of this flow (code).")] = None,
        event_type: Annotated[str | None, Query(description="Only this kind of event.")] = None,
    ):
        """Portal-only (no client/MCP/CLI mirror): every run event across all flows (`flow_run_events`),
        newest first (insertion order), keyset-paginated by `seq`. Admin only."""
        import json

        filters: list[str] = []
        params: list[Any] = []
        for col, val in (("d.code", flow), ("e.event_type", event_type)):
            if val:
                params.append(val)
                filters.append(f"{col} = ${len(params)}")
        if before is not None:
            params.append(before)
            filters.append(f"e.seq < ${len(params)}")
        params.append(limit + 1)
        rows = await pool.fetch(
            f"""
            SELECT e.seq, e.created_at, e.run_id, d.code AS flow_code, e.event_type, e.step_id, e.payload
            FROM flow_run_events e
            JOIN flow_runs r ON r.run_id = e.run_id
            JOIN flow_definitions d ON d.id = r.definition_id
            {"WHERE " + " AND ".join(filters) if filters else ""}
            ORDER BY e.seq DESC LIMIT ${len(params)}
            """,
            *params,
        )
        more = len(rows) > limit
        items = []
        for r in rows[:limit]:
            d = dict(r)
            if isinstance(d["payload"], str):
                d["payload"] = json.loads(d["payload"])
            items.append(d)
        return {"items": items, "next": str(items[-1]["seq"]) if more and items else None}

    @app.get(
        "/runs/{run_id}/events",
        response_model=list[RunEventOut],
        tags=["Runs"],
        summary="List the events of a run",
        description="The history of one run, oldest first.",
    )
    async def run_events(
        run_id: Annotated[UUID, Path(description="Id of the run, returned when the flow was started.")],
        pool: Annotated[asyncpg.Pool, Depends(get_pool)],
        principal: Annotated[Principal, Depends(require_scope("read"))],
    ):
        """The run's audit trail, oldest first (`flow_run_events`)."""
        await _require_run_access(pool, principal, run_id, write=False)
        rows = await pool.fetch(
            "SELECT event_type, step_id, payload, created_at FROM flow_run_events WHERE run_id = $1 ORDER BY created_at, id",
            run_id,
        )
        out = []
        for r in rows:
            payload = r["payload"]
            if isinstance(payload, str):  # asyncpg does not decode jsonb by default
                payload = json.loads(payload)
            out.append({"event_type": r["event_type"], "step_id": r["step_id"], "payload": payload, "created_at": r["created_at"]})
        return out

    @app.get(
        "/flows/{code}",
        response_model=FlowOut,
        tags=["Flows"],
        summary="Get a flow",
        description="Returns a flow with the YAML of its current version.",
    )
    async def get_flow(
        code: Annotated[str, Path(description="Code of the flow, such as `OPS-1`.")],
        pool: Annotated[asyncpg.Pool, Depends(get_pool)],
        principal: Annotated[Principal, Depends(require_scope("read"))],
    ):
        row = await _fetch_flow(pool, code)
        if row is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="flow not found")
        require_readable(principal, row["owner_user_id"], row["category"])
        require_category_allowed(principal, row["category"])
        return dict(row)

    async def _flow_yaml(
        pool: asyncpg.Pool, principal: Principal, code: str, version: int | None
    ) -> tuple[int, str]:
        """(version, yaml) of a flow the caller may read; the current version when `version` is None."""
        row = await _flow_category_and_owner(pool, code)
        if row is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="flow not found")
        require_readable(principal, row["owner_user_id"], row["slug"])
        require_category_allowed(principal, row["slug"])
        found = await pool.fetchrow(
            """
            SELECT v.version_number, v.yaml_content
            FROM flow_definition_versions v JOIN flow_definitions f ON f.id = v.definition_id
            WHERE f.code = $1 AND v.version_number = coalesce($2::int, f.current_version)
            """,
            code,
            version,
        )
        if found is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"version {version} not found")
        return found["version_number"], found["yaml_content"]

    @app.get(
        "/flows/{code}/diagram",
        response_model=FlowDiagramOut,
        tags=["Flows"],
        summary="Get the diagram of a flow",
        description="Mermaid flowchart of the whole definition.",
    )
    async def flow_diagram(
        code: Annotated[str, Path(description="Code of the flow, such as `OPS-1`.")],
        pool: Annotated[asyncpg.Pool, Depends(get_pool)],
        principal: Annotated[Principal, Depends(require_scope("read"))],
        format: Annotated[Literal["mermaid"], Query(description="Diagram format.")] = "mermaid",
        version: Annotated[int | None, Query(ge=1, description="Version to draw; the current one by default.")] = None,
    ):
        """Mermaid flowchart of the COMPLETE definition (for people; execution still reveals one step at a time)."""
        number, text = await _flow_yaml(pool, principal, code, version)
        return {"code": code, "version": number, "format": format, "diagram": flow_to_mermaid(validate_flow_yaml(text))}

    @app.get(
        "/flows/{code}/references",
        response_model=list[FlowReferenceOut],
        tags=["Flows"],
        summary="List the references of a flow",
        description="Documents that the current definition points at.",
    )
    async def flow_refs(
        code: Annotated[str, Path(description="Code of the flow, such as `OPS-1`.")],
        pool: Annotated[asyncpg.Pool, Depends(get_pool)],
        principal: Annotated[Principal, Depends(require_scope("read"))],
    ):
        """cerebro-docs URIs the current definition points at (metadata references and delegate prompts)."""
        _, text = await _flow_yaml(pool, principal, code, None)
        return flow_references(validate_flow_yaml(text))

    @app.get(
        "/flows/{code}/versions",
        response_model=list[FlowVersionSummary] | list[FlowVersionOut],
        tags=["Flows"],
        summary="List the versions of a flow",
        description="Every saved version of the definition, newest first.",
    )
    async def flow_versions(
        code: Annotated[str, Path(description="Code of the flow, such as `OPS-1`.")],
        pool: Annotated[asyncpg.Pool, Depends(get_pool)],
        principal: Annotated[Principal, Depends(require_scope("read"))],
        view: Annotated[Literal["full", "summary"], Query(description="`summary` returns sizes instead of the YAML.")] = "full",
        version: Annotated[int | None, Query(ge=1, description="Return only this version number.")] = None,
    ):
        """Every saved version of the definition, newest first. `view=summary` omits
        `yaml_content` and adds `size_chars`; `version` returns only that version number."""
        row = await _flow_category_and_owner(pool, code)
        if row is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="flow not found")
        require_readable(principal, row["owner_user_id"], row["slug"])
        require_category_allowed(principal, row["slug"])
        body_column = "char_length(v.yaml_content) AS size_chars" if view == "summary" else "v.yaml_content"
        params: list[Any] = [code]
        version_filter = ""
        if version is not None:
            params.append(version)
            version_filter = "AND v.version_number = $2"
        sql = f"""
            SELECT v.version_number, {body_column}, v.created_at
            FROM flow_definition_versions v JOIN flow_definitions f ON f.id = v.definition_id
            WHERE f.code = $1 {version_filter} ORDER BY v.version_number DESC
        """
        if view == "full":
            await require_response_size(pool, sql, params, "use view=summary and read one with `version`")
        rows = await pool.fetch(sql, *params)
        if version is not None and not rows:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"version {version} not found")
        return [dict(r) for r in rows]

    @app.get(
        "/flows",
        response_model=list[FlowOut] | list[FlowListSummary],
        tags=["Flows"],
        summary="List flows",
        description="Flows, most recently updated first.",
    )
    async def list_flows(
        pool: Annotated[asyncpg.Pool, Depends(get_pool)],
        principal: Annotated[Principal, Depends(require_scope("read"))],
        category: Annotated[str | None, Query(description="Only this category (slug).")] = None,
        limit: Annotated[int, Query(ge=1, le=100, description="Maximum number of items to return.")] = 20,
        offset: Annotated[int, Query(ge=0, description="Number of items to skip, for pagination.")] = 0,
        view: Annotated[Literal["full", "summary"], Query(description="`summary` returns the size instead of the YAML.")] = "full",
        include_archived: Annotated[bool, Query(description="Also include archived flows and categories.")] = False,
    ):
        """`view=summary` omits `yaml_content` and adds its length as `size_chars`."""
        if category is not None:
            require_category_allowed(principal, category)

        filters: list[str] = []
        params: list[Any] = []
        if category is not None:
            params.append(category)
            filters.append(f"c.slug = ${len(params)}")
        elif principal.allowed_categories is not None:
            params.append(list(principal.allowed_categories))
            filters.append(f"c.slug = ANY(${len(params)}::text[])")

        owned = read_condition(principal, params)
        if owned:
            filters.append(owned)
        if not include_archived:
            filters += _CURRENT if category is None else _CURRENT[:1]

        where_clause = (" WHERE " + " AND ".join(filters)) if filters else ""

        params.append(limit)
        limit_param = len(params)
        params.append(offset)
        offset_param = len(params)

        body_column = "char_length(v.yaml_content) AS size_chars" if view == "summary" else "v.yaml_content"
        sql = f"""
            SELECT f.id, f.code, c.slug AS category, f.name, f.description, f.status, f.current_version,
                   f.created_by, f.created_at, f.updated_at, {body_column}
            FROM flow_definitions f
            JOIN flow_categories c ON c.id = f.category_id
            JOIN flow_definition_versions v ON v.definition_id = f.id AND v.version_number = f.current_version
            {where_clause}
            ORDER BY f.updated_at DESC
            LIMIT ${limit_param} OFFSET ${offset_param}
        """
        if view == "full":
            await require_response_size(pool, sql, params, "use view=summary or a smaller `limit`")
        rows = await pool.fetch(sql, *params)
        return [dict(r) for r in rows]

    # ---------------------------------------------------------------- flow definitions: write (versioned)

    @app.patch(
        "/flows/{code}",
        response_model=FlowOut,
        tags=["Flows"],
        summary="Update a flow",
        description="Saves new YAML as the next version. Runs already started keep their version.",
    )
    async def update_flow(
        code: Annotated[str, Path(description="Code of the flow, such as `OPS-1`.")],
        body: FlowUpdate,
        pool: Annotated[asyncpg.Pool, Depends(get_pool)],
        principal: Annotated[Principal, Depends(require_scope("write"))],
    ):
        try:
            parsed = validate_submitted_flow_yaml(body.yaml_content)
        except InvalidFlowSchemaError as exc:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc

        async with pool.acquire() as conn:
            async with conn.transaction():
                old = await conn.fetchrow(
                    """
                    SELECT f.id, c.slug AS category, f.current_version, f.owner_user_id, f.status, c.archived_at
                    FROM flow_definitions f JOIN flow_categories c ON c.id = f.category_id
                    WHERE f.code = $1
                    FOR UPDATE OF f
                    """,
                    code,
                )
                if old is None:
                    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="flow not found")
                require_writable(principal, old["owner_user_id"], old["category"])
                require_category_allowed(principal, old["category"])
                require_flow_active(code, old["status"], old["category"], old["archived_at"])

                next_version = old["current_version"] + 1
                await conn.execute(
                    "INSERT INTO flow_definition_versions (definition_id, version_number, yaml_content) VALUES ($1, $2, $3)",
                    old["id"],
                    next_version,
                    body.yaml_content,
                )
                await conn.execute(
                    """
                    UPDATE flow_definitions
                    SET current_version = $1, name = $2, description = $3, updated_at = now()
                    WHERE id = $4
                    """,
                    next_version,
                    parsed.metadata.name,
                    parsed.metadata.description,
                    old["id"],
                )

        row = await _fetch_flow(pool, code)
        return dict(row)

    async def set_flow_status(
        pool: asyncpg.Pool, principal: Principal, code: str, new_status: str
    ) -> dict[str, Any]:
        async with pool.acquire() as conn:
            async with conn.transaction():
                row = await conn.fetchrow(
                    """
                    SELECT f.id, c.slug AS category, f.owner_user_id, c.archived_at
                    FROM flow_definitions f JOIN flow_categories c ON c.id = f.category_id
                    WHERE f.code = $1
                    FOR UPDATE OF f
                    """,
                    code,
                )
                if row is None:
                    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="flow not found")
                require_writable(principal, row["owner_user_id"], row["category"])
                require_category_allowed(principal, row["category"])
                if not principal.may_modify(row["owner_user_id"]):
                    raise HTTPException(
                        status_code=status.HTTP_403_FORBIDDEN,
                        detail=f"only the user who created flow '{code}', or an admin, can archive or restore it",
                    )
                if row["archived_at"] is not None:
                    refuse_archived_category(row["category"])
                await conn.execute(
                    "UPDATE flow_definitions SET status = $1, updated_at = now() WHERE id = $2", new_status, row["id"]
                )
        return dict(await _fetch_flow(pool, code))

    @app.post(
        "/flows/{code}/archive",
        response_model=FlowOut,
        tags=["Flows"],
        summary="Archive a flow",
        description=(
            "Takes a flow out of listings and refuses to edit it or start new runs. Runs in progress go "
            "on, and nothing is deleted. Only its creator or an admin can."
        ),
    )
    async def archive_flow(
        code: Annotated[str, Path(description="Code of the flow, such as `OPS-1`.")],
        pool: Annotated[asyncpg.Pool, Depends(get_pool)],
        principal: Annotated[Principal, Depends(require_scope("write"))],
    ):
        return await set_flow_status(pool, principal, code, "archived")

    @app.post(
        "/flows/{code}/unarchive",
        response_model=FlowOut,
        tags=["Flows"],
        summary="Restore a flow",
        description="Brings an archived flow back. Only its creator or an admin can.",
    )
    async def unarchive_flow(
        code: Annotated[str, Path(description="Code of the flow, such as `OPS-1`.")],
        pool: Annotated[asyncpg.Pool, Depends(get_pool)],
        principal: Annotated[Principal, Depends(require_scope("write"))],
    ):
        return await set_flow_status(pool, principal, code, "active")

    @app.delete(
        "/flows/{code}",
        tags=["Flows"],
        summary="Delete a flow",
        description="Permanently deletes a flow with its versions and runs.",
    )
    async def delete_flow(
        code: Annotated[str, Path(description="Code of the flow, such as `OPS-1`.")],
        pool: Annotated[asyncpg.Pool, Depends(get_pool)],
        principal: Annotated[Principal, Depends(require_scope("write"))],
    ):
        async with pool.acquire() as conn:
            async with conn.transaction():
                row = await conn.fetchrow(
                    """
                    SELECT f.id, c.slug AS category, f.owner_user_id
                    FROM flow_definitions f JOIN flow_categories c ON c.id = f.category_id
                    WHERE f.code = $1
                    FOR UPDATE OF f
                    """,
                    code,
                )
                if row is None:
                    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="flow not found")
                require_writable(principal, row["owner_user_id"], row["category"])
                require_category_allowed(principal, row["category"])
                await conn.execute("DELETE FROM flow_definitions WHERE id = $1", row["id"])
        return {"code": code, "status": "deleted"}

    # ---------------------------------------------------------------- execution engine

    async def _flow_category_and_owner(pool: asyncpg.Pool, code: str) -> asyncpg.Record | None:
        return await pool.fetchrow(
            """
            SELECT c.slug, f.owner_user_id, f.status, c.archived_at
            FROM flow_definitions f JOIN flow_categories c ON c.id = f.category_id
            WHERE f.code = $1
            """,
            code,
        )

    async def _require_run_access(
        pool: asyncpg.Pool, principal: Principal, run_id: UUID, *, write: bool = True
    ) -> None:
        """Category gate + ownership gate of the run's flow definition (same rules as
        the definition itself). A run outside the principal's ownership scope is
        reported as not found, so its existence is not leaked."""
        row = await pool.fetchrow(
            """
            SELECT c.slug, f.owner_user_id FROM flow_runs r
            JOIN flow_definitions f ON f.id = r.definition_id
            JOIN flow_categories c ON c.id = f.category_id
            WHERE r.run_id = $1
            """,
            run_id,
        )
        if row is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"run_id '{run_id}' not found")
        gate = require_writable if write else require_readable
        gate(principal, row["owner_user_id"], row["slug"], detail=f"run_id '{run_id}' not found")
        require_category_allowed(principal, row["slug"])

    @app.post(
        "/flows/{code}/start",
        response_model=RunStateOut,
        tags=["Runs"],
        summary="Start a run",
        description="Starts a run of the current version and returns its first step.",
    )
    async def start_flow(
        code: Annotated[str, Path(description="Code of the flow, such as `OPS-1`.")],
        pool: Annotated[asyncpg.Pool, Depends(get_pool)],
        redis_client: Annotated[Any, Depends(get_redis)],
        principal: Annotated[Principal, Depends(require_scope("write"))],
    ):
        info = await _flow_category_and_owner(pool, code)
        if info is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"flow '{code}' not found")
        require_writable(principal, info["owner_user_id"], info["slug"], detail=f"flow '{code}' not found")
        require_category_allowed(principal, info["slug"])
        require_flow_active(code, info["status"], info["slug"], info["archived_at"])
        try:
            return await engine.start_run(pool, redis_client, settings, code)
        except engine.FlowNotFoundError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    @app.post(
        "/runs/{run_id}/next",
        response_model=RunStateOut,
        tags=["Runs"],
        summary="Advance to the next step",
        description=(
            "Moves the run forward. A decision step needs `decision`; a pending checkpoint must be "
            "approved or rejected first."
        ),
    )
    async def next_step(
        run_id: Annotated[UUID, Path(description="Id of the run, returned when the flow was started.")],
        body: DecisionIn,
        pool: Annotated[asyncpg.Pool, Depends(get_pool)],
        redis_client: Annotated[Any, Depends(get_redis)],
        principal: Annotated[Principal, Depends(require_scope("write"))],
    ):
        await _require_run_access(pool, principal, run_id)
        try:
            return await engine.advance(pool, redis_client, settings, str(run_id), decision=body.decision)
        except engine.RunNotFoundError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
        except engine.RunAlreadyFinishedError as exc:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
        except engine.CheckpointPendingError as exc:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
        except engine.InvalidDecisionError as exc:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc

    @app.post(
        "/runs/{run_id}/approve-checkpoint",
        response_model=RunStateOut,
        tags=["Runs"],
        summary="Approve a checkpoint",
        description="Approves the checkpoint of the current step, so the run can advance.",
    )
    async def approve_checkpoint(
        run_id: Annotated[UUID, Path(description="Id of the run, returned when the flow was started.")],
        pool: Annotated[asyncpg.Pool, Depends(get_pool)],
        redis_client: Annotated[Any, Depends(get_redis)],
        principal: Annotated[Principal, Depends(require_scope("write"))],
    ):
        await _require_run_access(pool, principal, run_id)
        try:
            return await engine.approve_checkpoint(pool, redis_client, settings, str(run_id))
        except engine.RunNotFoundError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
        except engine.RunAlreadyFinishedError as exc:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
        except engine.NotAtCheckpointError as exc:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc

    @app.post(
        "/runs/{run_id}/reject-checkpoint",
        response_model=RunStateOut,
        tags=["Runs"],
        summary="Reject a checkpoint",
        description="Rejects the checkpoint and sends the run to the step set for rejections.",
    )
    async def reject_checkpoint(
        run_id: Annotated[UUID, Path(description="Id of the run, returned when the flow was started.")],
        body: ReasonIn,
        pool: Annotated[asyncpg.Pool, Depends(get_pool)],
        redis_client: Annotated[Any, Depends(get_redis)],
        principal: Annotated[Principal, Depends(require_scope("write"))],
    ):
        await _require_run_access(pool, principal, run_id)
        try:
            return await engine.reject_checkpoint(pool, redis_client, settings, str(run_id), body.reason)
        except engine.RunNotFoundError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
        except engine.RunAlreadyFinishedError as exc:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
        except engine.NotAtCheckpointError as exc:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc

    @app.post(
        "/runs/{run_id}/abort",
        response_model=RunStateOut,
        tags=["Runs"],
        summary="Abort a run",
        description="Ends a run in progress for good.",
    )
    async def abort_run(
        run_id: Annotated[UUID, Path(description="Id of the run, returned when the flow was started.")],
        body: OptionalReasonIn,
        pool: Annotated[asyncpg.Pool, Depends(get_pool)],
        redis_client: Annotated[Any, Depends(get_redis)],
        principal: Annotated[Principal, Depends(require_scope("write"))],
    ):
        await _require_run_access(pool, principal, run_id)
        try:
            return await engine.abort_run(pool, redis_client, str(run_id), body.reason)
        except engine.RunNotFoundError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
        except engine.RunAlreadyFinishedError as exc:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc

    @app.get(
        "/runs/{run_id}",
        response_model=RunStateOut,
        tags=["Runs"],
        summary="Get the state of a run",
        description="Returns the status and current step of a run without advancing it.",
    )
    async def get_run(
        run_id: Annotated[UUID, Path(description="Id of the run, returned when the flow was started.")],
        pool: Annotated[asyncpg.Pool, Depends(get_pool)],
        redis_client: Annotated[Any, Depends(get_redis)],
        principal: Annotated[Principal, Depends(require_scope("read"))],
    ):
        await _require_run_access(pool, principal, run_id, write=False)
        try:
            return await engine.get_run_state(pool, redis_client, str(run_id))
        except engine.RunNotFoundError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    return app


app = create_app()
