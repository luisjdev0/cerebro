"""FastAPI app: contexts, memories (CRUD + hybrid search), audit log, health.

Auth: every endpoint except /health requires `Authorization: Bearer <API_TOKEN>`.
The optional `X-Agent-Name` header identifies the calling agent for the audit log and
memory.source (default "unknown").
"""

import asyncio
import logging
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from typing import Annotated, Any, Literal
from uuid import UUID

import asyncpg
from fastapi import Depends, FastAPI, Header, HTTPException, Path, Query, Request, status
from fastapi.responses import JSONResponse
from pydantic import AfterValidator, AwareDatetime, BaseModel, Field, model_validator

from cerebro_memory.auth import (
    Principal,
    get_principal,
    require_admin,
    require_scope,
)
from cerebro_memory.config import Settings, get_settings, require_api_token
from cerebro_memory.context_engine import (
    DisambiguationAlreadyResolvedError,
    DisambiguationNotFoundError,
    ScopeDecision,
    decide_scope,
    listed_condition,
    owner_condition,
    resolve_disambiguation,
)
from cerebro_memory.db import apply_migrations, check_health, create_pool
from cerebro_memory.embeddings import EmbeddingProvider, build_embedding_provider
from cerebro_memory.graph import (
    RELATION_VOCAB,
    DuplicateEdgeError,
    EdgeNotFoundError,
    InvalidRelationError,
    MemoryNotFoundError,
    add_edge,
    delete_edge,
    get_related,
    get_search_related,
    get_timeline,
)
from cerebro_memory.graph import UnknownContextError as GraphUnknownContextError
from cerebro_memory.retrieval import (
    CONTEXT_ARCHIVED_AT,
    CONTEXT_LIVE,
    NOT_EXPIRED,
    UnknownContextError,
    hybrid_search,
    owned_memory_condition,
)
from cerebro_memory.security import credential_rejection_message, find_credential_leak

logger = logging.getLogger("cerebro_memory.api")

MemoryType = Literal["semantic", "episodic", "procedural", "decision"]
EdgeRelation = Literal["relates_to", "caused_by", "part_of", "contradicts", "follows"]

TITLE_TRUNCATE_LEN = 80


# --------------------------------------------------------------------------- models


# Limits on what can be written; stored rows are returned whatever their size.
MAX_CONTENT_CHARS = 20_000
MAX_TITLE_CHARS = 500
MAX_NAME_CHARS = 500
MAX_DESCRIPTION_CHARS = 4000
MAX_SOURCE_CHARS = 500
MAX_NOTE_CHARS = 4000
MAX_QUERY_CHARS = 2000
# Compaction: summaries and replaced memories per call, and the content of one batch.
MAX_SUMMARIES = 50
MAX_REPLACED = 500
COMPACTION_BATCH_CHARS = 12_000
# How long a short-term memory lasts, and the most that can be asked for.
SHORT_TERM_DAYS = 7
MAX_EXPIRY_DAYS = 3650


def _check_expires_at(value: datetime | None) -> datetime | None:
    if value is not None:
        now = datetime.now(timezone.utc)
        if value <= now:
            raise ValueError("expires_at must be in the future")
        if value > now + timedelta(days=MAX_EXPIRY_DAYS):
            raise ValueError(f"expires_at must be at most {MAX_EXPIRY_DAYS} days from now")
    return value


# An exact expiry: with a time zone, in the future, and no further than the days allow.
ExpiresAt = Annotated[AwareDatetime | None, AfterValidator(_check_expires_at)]


def _one_expiry(model: BaseModel) -> None:
    """Giving both ways of saying when something expires is ambiguous, even with a null."""
    if {"expires_at", "expires_in_days"} <= model.model_fields_set:
        raise ValueError("give either expires_at or expires_in_days, not both")


class ContextCreate(BaseModel):
    slug: str = Field(
        min_length=1,
        max_length=100,
        description="Unique identifier used in URLs. It is referenced by token and group scopes.",
    )
    name: str = Field(min_length=1, max_length=MAX_NAME_CHARS, description="Display name.")
    kind: str = Field(min_length=1, max_length=100, description="Free label for the sort of context, such as `project` or `client`.")
    description: str | None = Field(
        default=None,
        max_length=MAX_DESCRIPTION_CHARS,
        description="What belongs in this context. It helps search choose it.",
    )
    expires_at: ExpiresAt = Field(
        default=None,
        description="Temporary context: when it expires and counts as archived. With a time zone, in the future.",
    )
    expires_in_days: int | None = Field(
        default=None, ge=1, le=MAX_EXPIRY_DAYS, description="Temporary context: expire this many days from now."
    )

    @model_validator(mode="after")
    def _expiry(self) -> "ContextCreate":
        _one_expiry(self)
        return self


class AuditLogEntry(BaseModel):
    id: int
    created_at: datetime
    agent: str
    action: str
    memory_id: UUID | None
    detail: dict[str, Any] | None


class AuditLogOut(BaseModel):
    items: list[AuditLogEntry]
    next: str | None  # pass as `before` to read the next (older) page; null at the end


class ContextOut(BaseModel):
    id: UUID
    slug: str
    name: str
    kind: str
    description: str | None
    created_at: datetime
    archived_at: datetime | None = None  # the expiry date, once an expiring context has expired
    expires_at: datetime | None = None  # null = permanent


class MemoryCreate(BaseModel):
    content: str = Field(min_length=1, max_length=MAX_CONTENT_CHARS, description="The memory itself, best in one to three sentences.")
    context: str = Field(min_length=1, max_length=100, description="Slug of an existing context.")
    type: MemoryType = Field(description="Kind of memory.")
    title: str | None = Field(default=None, max_length=MAX_TITLE_CHARS, description="Short title. Taken from the content when missing.")
    importance: float | None = Field(default=None, ge=0.0, le=1.0, description="Weight from 0 to 1; 0.5 when missing.")
    source: str | None = Field(
        default=None,
        max_length=MAX_SOURCE_CHARS,
        description="Where it came from, as the client tells it. Kept in `client_source`: `source` is always the caller.",
    )
    occurred_at: datetime | None = Field(default=None, description="When the event happened.")
    short_term: bool = Field(default=False, description="Keep it only for 7 days.")
    expires_in_days: int | None = Field(
        default=None, ge=1, le=MAX_EXPIRY_DAYS, description="Keep it only this many days; overrides `short_term`."
    )
    expires_at: ExpiresAt = Field(
        default=None,
        description="Keep it only until this moment, with a time zone. Not with `expires_in_days` or `short_term`.",
    )

    @model_validator(mode="after")
    def _expiry(self) -> "MemoryCreate":
        _one_expiry(self)
        if self.expires_at is not None and self.short_term:
            raise ValueError("give either expires_at or short_term, not both")
        return self


class MemoryUpdate(BaseModel):
    """Every field is optional, but at least one must be given. A new `content`
    stores a new version (the old row becomes superseded); changes limited to
    metadata (title, type, importance, confidence, occurred_at) are made in place."""

    content: str | None = Field(
        default=None,
        min_length=1,
        max_length=MAX_CONTENT_CHARS,
        description="New content. Creates a new version of the memory.",
    )
    title: str | None = Field(default=None, min_length=1, max_length=MAX_TITLE_CHARS, description="New title.")
    type: MemoryType | None = Field(default=None, description="New kind of memory.")
    importance: float | None = Field(default=None, ge=0.0, le=1.0, description="New weight from 0 to 1.")
    confidence: float | None = Field(default=None, ge=0.0, le=1.0, description="How certain it is, from 0 to 1.")
    occurred_at: datetime | None = Field(default=None, description="New date of the event; null clears it.")
    expires_in_days: int | None = Field(
        default=None,
        ge=1,
        le=MAX_EXPIRY_DAYS,
        description="Expires this many days from now; null makes it permanent.",
    )
    expires_at: ExpiresAt = Field(
        default=None,
        description="Expires at this moment, with a time zone; null makes it permanent. Not with `expires_in_days`.",
    )

    @model_validator(mode="after")
    def _expiry(self) -> "MemoryUpdate":
        _one_expiry(self)
        return self


class ContextUpdate(BaseModel):
    """The slug is immutable: token scopes and group scopes reference it."""

    name: str | None = Field(default=None, min_length=1, max_length=MAX_NAME_CHARS, description="New display name.")
    kind: str | None = Field(default=None, min_length=1, max_length=100, description="New kind.")
    description: str | None = Field(default=None, max_length=MAX_DESCRIPTION_CHARS, description="New description.")
    expires_at: ExpiresAt = Field(
        default=None,
        description="Expires at this moment, with a time zone; null makes it permanent. Not with `expires_in_days`.",
    )
    expires_in_days: int | None = Field(
        default=None,
        ge=1,
        le=MAX_EXPIRY_DAYS,
        description="Expires this many days from now; null makes it permanent.",
    )

    @model_validator(mode="after")
    def _expiry(self) -> "ContextUpdate":
        _one_expiry(self)
        return self


class MemoryOut(BaseModel):
    id: UUID
    context: str
    type: str
    title: str
    content: str
    importance: float
    confidence: float
    source: str | None
    client_source: str | None = None
    status: str
    superseded_by: UUID | None
    occurred_at: datetime | None
    created_at: datetime
    updated_at: datetime
    expires_at: datetime | None = None  # null = permanent


class CompactionItem(BaseModel):
    id: UUID
    type: str
    title: str
    content: str
    importance: float
    occurred_at: datetime | None
    created_at: datetime
    owner: str | None = None  # only when the context holds memories of several owners


class CompactionRecord(BaseModel):
    id: UUID
    created_at: datetime
    created_by: str
    summaries: int
    replaced: int


class CompactionBatch(BaseModel):
    context: str
    total: int  # active memories the caller may compact
    chars: int  # their content, in characters
    items: list[CompactionItem]
    next: UUID | None  # pass as `after` to read the next batch; null at the end
    compactions: list[CompactionRecord] | None = None  # recent ones that can be undone; first batch only


class CompactionMemory(BaseModel):
    id: UUID
    title: str
    content: str
    status: str


class CompactionDetailSummary(CompactionMemory):
    replaces: list[CompactionMemory]


class CompactionDetail(BaseModel):
    id: UUID
    created_at: datetime
    created_by: str
    summaries: list[CompactionDetailSummary]


class CompactionSummaryIn(BaseModel):
    content: str = Field(min_length=1, max_length=MAX_CONTENT_CHARS, description="The summary memory.")
    type: MemoryType = Field(description="Kind of memory.")
    title: str | None = Field(default=None, max_length=MAX_TITLE_CHARS, description="Short title. Taken from the content when missing.")
    importance: float | None = Field(default=None, ge=0.0, le=1.0, description="Weight from 0 to 1; the highest of the replaced ones when missing.")
    replaces: list[UUID] = Field(min_length=1, max_length=MAX_REPLACED, description="Ids of the memories this summary replaces.")


class CompactionApply(BaseModel):
    summaries: list[CompactionSummaryIn] = Field(min_length=1, max_length=MAX_SUMMARIES, description="Summaries to create.")
    dry_run: bool = Field(default=False, description="Only check and show what would happen; nothing is written.")


class ReplacedMemory(BaseModel):
    id: UUID
    title: str


class CompactionSummaryOut(BaseModel):
    id: UUID | None  # null in a preview
    type: str
    title: str
    importance: float
    replaces: list[ReplacedMemory]


class CompactionResult(BaseModel):
    compaction_id: UUID | None  # null in a preview
    dry_run: bool
    replaced: int
    created: int
    chars_before: int
    chars_after: int
    summaries: list[CompactionSummaryOut]


class CompactionUndoOut(BaseModel):
    compaction_id: UUID
    restored: int
    archived: int  # summaries taken out of use


class MemoryListResponse(BaseModel):
    items: list[MemoryOut]
    total: int  # rows matching the filters (ignoring limit/offset)


class MemorySearchResult(MemoryOut):
    score: float


class ScopeDecisionOut(BaseModel):
    mode: str  # "explicit" | "all" | "auto" | "ambiguous"
    context: str | None = None
    candidates: list[dict[str, Any]] | None = None
    disambiguation_id: str | None = None
    results_by_candidate: dict[str, list[MemorySearchResult]] | None = None


class RelatedNeighbor(BaseModel):
    edge_id: UUID | None
    relation: str
    direction: str  # "outgoing" | "incoming"
    note: str | None
    created_by: str | None
    created_at: datetime | None
    virtual: bool  # True only for the derived 'supersedes' chain (never in memory_edges)
    memory: MemoryOut


class SearchRelatedNeighbor(RelatedNeighbor):
    cross_context: bool


class MemorySearchResponse(BaseModel):
    results: list[MemorySearchResult]
    scope_decision: ScopeDecisionOut
    related: list[SearchRelatedNeighbor] | None = None


class DisambiguationResolveIn(BaseModel):
    context: str = Field(min_length=1, max_length=100, description="Slug of the context the search was about.")


class DisambiguationResolveOut(BaseModel):
    id: str
    query: str
    chosen_context: str
    resolved_by: str
    learned_terms: list[str]


class ContextMemoryCount(BaseModel):
    context: str
    status: str
    count: int


class DisambiguationStats(BaseModel):
    total: int
    auto: int
    agent: int
    user: int
    local_model: int  # Phase 4 (plan_v2.md SS8), OFF by default - see README
    unresolved: int


class PreferenceOut(BaseModel):
    context: str
    term: str
    weight: float


class StatsOut(BaseModel):
    memories_by_context: list[ContextMemoryCount]
    disambiguations: DisambiguationStats
    preferences_learned: list[PreferenceOut]


class ContextSize(BaseModel):
    context: str
    active_memories: int
    active_chars: int
    inactive_chars: int  # archived and superseded memories


class MemorySizeTotals(BaseModel):
    active_memories: int
    active_chars: int
    inactive_chars: int


class MemorySizeOut(BaseModel):
    contexts: list[ContextSize]
    totals: MemorySizeTotals


class ContextDeleteOut(BaseModel):
    slug: str
    status: str
    memories_deleted: int


class DisambiguationExportRow(BaseModel):
    query: str
    candidates: list[dict[str, Any]]
    chosen_context: str | None
    resolved_by: str | None
    created_at: datetime


# --------------------------------------------------------------------------- Phase 3: lightweight graph


class EdgeCreate(BaseModel):
    to_memory: UUID = Field(description="Id of the memory to link to.")
    relation: EdgeRelation = Field(description="Kind of relation.")
    note: str | None = Field(default=None, max_length=MAX_NOTE_CHARS, description="Why they are related.")


class EdgeOut(BaseModel):
    id: UUID
    from_memory: UUID
    to_memory: UUID
    relation: str
    note: str | None
    created_by: str
    created_at: datetime


class RelatedResponse(BaseModel):
    memory_id: UUID
    related: list[RelatedNeighbor]


class TimelineItem(MemoryOut):
    effective_date: datetime


class TimelineResponse(BaseModel):
    items: list[TimelineItem]


class ActivityDay(BaseModel):
    date: str  # YYYY-MM-DD (UTC)
    created: int
    updated: int


class ActivityResponse(BaseModel):
    days: list[ActivityDay]
    years: list[int] = []  # calendar years (UTC) with visible activity, newest first


# --------------------------------------------------------------------------- app wiring


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        require_api_token(settings.api_token)
        pool = await create_pool(settings)
        applied = await apply_migrations(pool, settings)
        if applied:
            logger.info("applied migrations: %s", applied)
        provider = build_embedding_provider(settings.embedding_model, settings.embedding_dimension)

        app.state.pool = pool
        app.state.settings = settings
        app.state.embedding_provider = provider
        try:
            yield
        finally:
            await pool.close()

    # No Swagger or ReDoc pages: they load scripts from a CDN on the portal's origin. The API reference
    # is /docs/api of the documentation site; /openapi.json stays.
    app = FastAPI(title="cerebro-memory", version="1.0.0", lifespan=lifespan, docs_url=None, redoc_url=None)

    @app.exception_handler(asyncio.TimeoutError)
    async def too_slow(request: Request, exc: asyncio.TimeoutError) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={"detail": "the query took too long - search for fewer or more specific words"},
        )

    # ---------------------------------------------------------------- dependencies

    def get_pool(request: Request) -> asyncpg.Pool:
        return request.app.state.pool

    def get_embedding_provider(request: Request) -> EmbeddingProvider:
        return request.app.state.embedding_provider

    def get_settings_dep(request: Request) -> Settings:
        return request.app.state.settings

    def agent_name(
        principal: Annotated[Principal, Depends(get_principal)],
        x_agent_name: Annotated[str | None, Header(description=(
            "Name of the calling agent, recorded as the author. Only used with the root token; any "
            "other token is recorded under its own name."
        ))] = None,
    ) -> str:
        """Identity used for `memory.source` / `audit_log.agent`. A named token's
        `name` is the real (non-self-declared) identity and always wins (plan_v2.md
        SS9: "el name del token pisa X-Agent-Name"). The root token has no fixed
        identity of its own, so it falls back to the caller-supplied header (default
        "unknown"), same as Fase 1."""
        if not principal.is_root:
            return principal.name
        return x_agent_name or "unknown"

    async def log_audit(
        pool: asyncpg.Pool,
        *,
        agent: str,
        action: str,
        memory_id: UUID | None,
        detail: dict[str, Any],
    ) -> None:
        import json

        await pool.execute(
            "INSERT INTO audit_log (agent, action, memory_id, detail) VALUES ($1, $2, $3, $4::jsonb)",
            agent,
            action,
            memory_id,
            json.dumps(detail, default=str),
        )

    def row_to_memory_out(row: asyncpg.Record | dict[str, Any]) -> dict[str, Any]:
        data = dict(row)
        data.pop("context_id", None)
        return data

    async def context_slug_of_memory(pool: asyncpg.Pool, memory_id: UUID) -> str | None:
        """Context slug of `memory_id`, or None if it does not exist. Used to check
        `Principal.allowed_contexts` against a memory reached by id (edges, related)
        without needing its full row."""
        return await pool.fetchval(
            "SELECT c.slug FROM memories m JOIN contexts c ON c.id = m.context_id WHERE m.id = $1", memory_id
        )

    def listed_for(principal: Principal) -> tuple[UUID, list[str]] | None:
        """For a `user`, what limits the contexts they are told about (`listed_condition`)."""
        if principal.access_level != "user" or principal.user_id is None:
            return None
        return principal.user_id, sorted(principal.shared_contexts | principal.space_contexts)

    async def require_unreserved(pool: asyncpg.Pool, principal: Principal, slug: str) -> None:
        """A slug that a group's access names can only be given to a context by an admin."""
        if principal.access_level == "admin":
            return
        if await pool.fetchval(
            "SELECT EXISTS (SELECT 1 FROM cerebro_auth.group_scopes "
            "WHERE module_scopes -> 'memory' -> 'contexts' ? $1)",
            slug,
        ):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"context slug '{slug}' is reserved by a group's access - only an admin can use it",
            )

    def refuse_archived(slug: str) -> None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"context '{slug}' is archived - nothing can be created or edited in it until it is "
                "restored (POST /contexts/{slug}/unarchive)"
            ),
        )

    async def require_context_active(
        db: asyncpg.Pool | asyncpg.Connection, context_id: UUID
    ) -> None:
        """409 when the context is archived."""
        row = await db.fetchrow(
            f"SELECT c.slug, {CONTEXT_ARCHIVED_AT} AS archived_at FROM contexts c WHERE c.id = $1", context_id
        )
        if row is not None and row["archived_at"] is not None:
            refuse_archived(row["slug"])

    def require_context_allowed(principal: Principal, ctx_slug: str | None, *, memory_id: UUID | str) -> None:
        """403 if `ctx_slug` is not None and outside `principal.allowed_contexts`. A
        None slug (memory not found) is deliberately NOT an error here - callers let
        the underlying 404 (memory truly missing) surface on its own so a restricted
        token can't distinguish "doesn't exist" from "exists but forbidden" through
        this check alone."""
        if ctx_slug is not None and not principal.context_allowed(ctx_slug):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"token '{principal.name}' is not allowed to access context '{ctx_slug}' (memory {memory_id})",
            )

    def default_title(content: str) -> str:
        return content if len(content) <= TITLE_TRUNCATE_LEN else content[: TITLE_TRUNCATE_LEN - 1].rstrip() + "…"

    def expiry_in(days: int | None) -> datetime | None:
        return None if days is None else datetime.now(timezone.utc) + timedelta(days=days)

    context_columns = (
        "c.id, c.slug, c.name, c.kind, c.description, c.created_at, "
        f"{CONTEXT_ARCHIVED_AT} AS archived_at, c.expires_at"
    )

    def expired(expires_at: datetime | None) -> bool:
        return expires_at is not None and expires_at <= datetime.now(timezone.utc)

    def readable(principal: Principal, owner_user_id: UUID | None, ctx_slug: str | None) -> bool:
        return ctx_slug in principal.shared_contexts or writable(principal, owner_user_id, ctx_slug)

    def writable(principal: Principal, owner_user_id: UUID | None, ctx_slug: str | None) -> bool:
        """The ownership gate for changing a memory: its owner's side, or anyone who can use the
        project that owns its context."""
        return ctx_slug in principal.space_contexts or owner_allows(principal, owner_user_id)

    def refuse_project_context(slug: str, project: str) -> None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"context '{slug}' belongs to the project '{project}': it is archived, restored and "
                "deleted with the project, and cannot be given an expiry"
            ),
        )

    def owner_allows(principal: Principal, owner_user_id: UUID | None) -> bool:
        """True if `principal.owner_filter` (Change 3, ownership gate - separate from
        and additional to the module/context gate) does not exclude a memory whose
        `owner_user_id` column is `owner_user_id`. `None` filter means unrestricted. A
        memory with no owner (`owner_user_id IS NULL` - created by root/a service
        token) is never matched by a `user_id`/`user_id_in` filter, same as the SQL
        `owner_user_id = $N` / `= ANY($N)` filters used in search/timeline."""
        if principal.owner_filter is None:
            return True
        if owner_user_id is None:
            return False
        if "user_id" in principal.owner_filter:
            return owner_user_id == principal.owner_filter["user_id"]
        if "user_id_in" in principal.owner_filter:
            return owner_user_id in principal.owner_filter["user_id_in"]
        return True

    async def require_owned_memory(
        pool: asyncpg.Pool, principal: Principal, *memory_ids: UUID, detail: str | None = None, write: bool = True
    ) -> None:
        """Ownership gate for memories reached by id: 404 (with `detail`, the endpoint's own
        not-found message) both when one does not exist and when the caller cannot see it. With
        `write`, one the caller can only read (shared context) is a 403. Call it before the
        context gate, whose 403 would reveal that the memory exists."""
        if principal.owner_filter is None:
            return
        read_only = False
        for memory_id in memory_ids:
            row = await pool.fetchrow(
                "SELECT m.owner_user_id, c.slug AS context FROM memories m JOIN contexts c ON c.id = m.context_id "
                "WHERE m.id = $1",
                memory_id,
            )
            if row is None or not readable(principal, row["owner_user_id"], row["context"]):
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND, detail=detail or f"memory '{memory_id}' not found"
                )
            read_only = read_only or not writable(principal, row["owner_user_id"], row["context"])
        if write and read_only:
            raise_read_only()

    def raise_read_only() -> None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="you can read this memory, but only its owner can change it",
        )

    # ---------------------------------------------------------------- health

    @app.get(
        "/health",
        tags=["Service"],
        summary="Check that the service is up",
        description="Answers `ok` when the service can reach its database. Needs no token.",
    )
    async def health(request: Request) -> dict[str, Any]:
        ok = await check_health(request.app.state.pool)
        if not ok:
            raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="database unreachable")
        return {"status": "ok"}

    # ---------------------------------------------------------------- contexts

    @app.post(
        "/contexts",
        status_code=status.HTTP_201_CREATED,
        response_model=ContextOut,
        tags=["Contexts"],
        summary="Create a context",
        description=(
            "Creates a context, the project or area of life that memories are filed under. The slug "
            "must be unique. With an expiry it is a temporary context, which counts as archived from "
            "that moment on."
        ),
    )
    async def create_context(
        body: ContextCreate,
        pool: Annotated[asyncpg.Pool, Depends(get_pool)],
        principal: Annotated[Principal, Depends(require_scope("write"))],
    ):
        if not principal.context_allowed(body.slug):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"token '{principal.name}' is not allowed to create context '{body.slug}'",
            )
        await require_unreserved(pool, principal, body.slug)
        try:
            row = await pool.fetchrow(
                f"""
                INSERT INTO contexts AS c (slug, name, kind, description, created_by_user_id, expires_at)
                VALUES ($1, $2, $3, $4, $5, $6)
                RETURNING {context_columns}
                """,
                body.slug,
                body.name,
                body.kind,
                body.description,
                principal.user_id,
                body.expires_at or expiry_in(body.expires_in_days),
            )
        except asyncpg.UniqueViolationError as exc:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"context slug '{body.slug}' already exists",
            ) from exc
        return dict(row)

    @app.patch(
        "/contexts/{slug}",
        response_model=ContextOut,
        tags=["Contexts"],
        summary="Edit a context",
        description=(
            "Changes the name, kind, description or expiry of a context. Only the user who created "
            "it, or an admin, can. The slug never changes. A new expiry, or none, brings an expired "
            "context back."
        ),
    )
    async def update_context(
        slug: Annotated[str, Path(description="Slug of the context.")],
        body: ContextUpdate,
        pool: Annotated[asyncpg.Pool, Depends(get_pool)],
        principal: Annotated[Principal, Depends(require_scope("write"))],
    ):
        """Edits a context. Only the user who created it, or an admin, can."""
        changes = body.model_dump(exclude_unset=True)
        if "expires_in_days" in changes:
            changes["expires_at"] = expiry_in(changes.pop("expires_in_days"))
        if not changes or ("name" in changes and changes["name"] is None) or ("kind" in changes and changes["kind"] is None):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="provide at least one of name, kind, description, expires_at, expires_in_days",
            )
        if not principal.context_allowed(slug):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"token '{principal.name}' is not allowed to modify context '{slug}'",
            )
        # Column names come from the model's own fields, never from the request.
        sets = ", ".join(f"{col} = ${i}" for i, col in enumerate(changes, start=2))
        async with pool.acquire() as conn:
            async with conn.transaction():
                old = await conn.fetchrow(
                    "SELECT created_by_user_id, project_slug FROM contexts WHERE slug = $1 FOR UPDATE", slug
                )
                if old is None:
                    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"context '{slug}' not found")
                # The members of its project may also describe a project's context.
                member = slug in principal.space_contexts and set(changes) <= {"name", "description"}
                if not member and not principal.may_modify(old["created_by_user_id"]):
                    raise HTTPException(
                        status_code=status.HTTP_403_FORBIDDEN,
                        detail=f"only the user who created context '{slug}', or an admin, can modify it",
                    )
                if old["project_slug"] is not None and changes.get("expires_at") is not None:
                    refuse_project_context(slug, old["project_slug"])
                row = await conn.fetchrow(
                    f"UPDATE contexts AS c SET {sets} WHERE slug = $1 RETURNING {context_columns}",
                    slug,
                    *changes.values(),
                )
        return dict(row)

    @app.get(
        "/contexts",
        response_model=list[ContextOut],
        tags=["Contexts"],
        summary="List contexts",
        description="Lists the contexts the token can see, oldest first. Archived ones are left out unless you ask.",
    )
    async def list_contexts(
        pool: Annotated[asyncpg.Pool, Depends(get_pool)],
        principal: Annotated[Principal, Depends(require_scope("read"))],
        include_archived: Annotated[bool, Query(description="Also list archived contexts.")] = False,
    ):
        params: list[Any] = []
        conditions = [c for c in (listed_condition(listed_for(principal), params),) if c]
        if not include_archived:
            conditions.append(CONTEXT_LIVE)
        rows = await pool.fetch(
            f"SELECT {context_columns} FROM contexts c "
            f"{'WHERE ' + ' AND '.join(conditions) if conditions else ''} ORDER BY c.created_at",
            *params,
        )
        return [dict(r) for r in rows if principal.context_allowed(r["slug"])]

    async def set_context_archived(
        pool: asyncpg.Pool, agent: str, principal: Principal, slug: str, archived: bool
    ) -> dict[str, Any]:
        if not principal.context_allowed(slug):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"token '{principal.name}' is not allowed to modify context '{slug}'",
            )
        async with pool.acquire() as conn:
            async with conn.transaction():
                old = await conn.fetchrow(
                    "SELECT created_by_user_id, project_slug FROM contexts WHERE slug = $1 FOR UPDATE", slug
                )
                if old is None:
                    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"context '{slug}' not found")
                if old["project_slug"] is not None and (
                    slug in principal.space_contexts or principal.may_modify(old["created_by_user_id"])
                ):
                    refuse_project_context(slug, old["project_slug"])
                if not principal.may_modify(old["created_by_user_id"]):
                    raise HTTPException(
                        status_code=status.HTTP_403_FORBIDDEN,
                        detail=f"only the user who created context '{slug}', or an admin, can modify it",
                    )
                # Archiving twice keeps the first date (the expiry, for an expired context). Restoring
                # an expired context makes it permanent; an expiry still ahead stays.
                row = await conn.fetchrow(
                    "UPDATE contexts AS c SET archived_at = CASE WHEN $2 THEN "
                    f"coalesce({CONTEXT_ARCHIVED_AT}, now()) END, "
                    "expires_at = CASE WHEN $2 OR c.expires_at > now() THEN c.expires_at END "
                    f"WHERE c.slug = $1 RETURNING {context_columns}",
                    slug,
                    archived,
                )
        await log_audit(
            pool,
            agent=agent,
            action="archive_context" if archived else "unarchive_context",
            memory_id=None,
            detail={"context": slug},
        )
        return dict(row)

    @app.post(
        "/contexts/{slug}/archive",
        response_model=ContextOut,
        tags=["Contexts"],
        summary="Archive a context",
        description=(
            "Takes a context out of listings, searches and automatic scoping, and refuses new or edited "
            "memories in it. Nothing is deleted: naming it still returns its memories. Only its creator "
            "or an admin can."
        ),
    )
    async def archive_context(
        slug: Annotated[str, Path(description="Slug of the context.")],
        pool: Annotated[asyncpg.Pool, Depends(get_pool)],
        agent: Annotated[str, Depends(agent_name)],
        principal: Annotated[Principal, Depends(require_scope("write"))],
    ):
        return await set_context_archived(pool, agent, principal, slug, True)

    @app.post(
        "/contexts/{slug}/unarchive",
        response_model=ContextOut,
        tags=["Contexts"],
        summary="Restore a context",
        description=(
            "Brings an archived context back. An expired one becomes permanent. Only its creator or an "
            "admin can."
        ),
    )
    async def unarchive_context(
        slug: Annotated[str, Path(description="Slug of the context.")],
        pool: Annotated[asyncpg.Pool, Depends(get_pool)],
        agent: Annotated[str, Depends(agent_name)],
        principal: Annotated[Principal, Depends(require_scope("write"))],
    ):
        return await set_context_archived(pool, agent, principal, slug, False)

    # ---------------------------------------------------------------- compaction

    async def compaction_context(db: asyncpg.Pool | asyncpg.Connection, principal: Principal, slug: str) -> UUID:
        if not principal.context_allowed(slug):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"token '{principal.name}' is not allowed to access context '{slug}'",
            )
        row = await db.fetchrow(f"SELECT c.id, {CONTEXT_ARCHIVED_AT} AS archived_at FROM contexts c WHERE c.slug = $1", slug)
        if row is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"context '{slug}' not found")
        if row["archived_at"] is not None:
            refuse_archived(slug)
        return row["id"]

    @app.get(
        "/contexts/{slug}/compaction",
        response_model=CompactionBatch,
        tags=["Memories"],
        summary="Read memories to compact",
        description=(
            "The active memories of a context that the caller may change, oldest first, in batches "
            "small enough for a model to summarize."
        ),
    )
    async def read_compaction_batch(
        slug: Annotated[str, Path(description="Slug of the context.")],
        pool: Annotated[asyncpg.Pool, Depends(get_pool)],
        principal: Annotated[Principal, Depends(require_scope("read"))],
        limit: Annotated[int, Query(ge=1, le=200, description="Maximum number of memories in the batch.")] = 50,
        after: Annotated[UUID | None, Query(description="The `next` of the previous batch.")] = None,
    ):
        context_id = await compaction_context(pool, principal, slug)
        params: list[Any] = [context_id]
        filters = ["m.context_id = $1", "m.status = 'active'", NOT_EXPIRED]
        # Only what can be written: the ownership gate, not the wider read one.
        owned = owned_memory_condition(principal.write_filter, params)
        if owned:
            filters.append(owned)
        base = f"FROM memories m JOIN contexts c ON c.id = m.context_id WHERE {' AND '.join(filters)}"
        totals = await pool.fetchrow(
            "SELECT count(*) AS total, coalesce(sum(char_length(m.content)), 0) AS chars, "
            f"count(DISTINCT coalesce(m.owner_user_id::text, '')) AS owners {base}",
            *params,
        )
        page = base
        page_params = list(params)
        if after is not None:
            page_params.append(after)
            page += (
                f" AND (m.created_at, m.id) > (SELECT created_at, id FROM memories "
                f"WHERE id = ${len(page_params)} AND context_id = $1)"
            )
        rows = await pool.fetch(
            "SELECT m.id, m.type, m.title, m.content, m.importance, m.occurred_at, m.created_at, m.owner_user_id "
            f"{page} ORDER BY m.created_at, m.id LIMIT ${len(page_params) + 1}",
            *page_params,
            limit + 1,
        )
        items: list[CompactionItem] = []
        size = 0
        for row in rows[:limit]:
            size += len(row["content"])
            if items and size > COMPACTION_BATCH_CHARS:
                break
            data = dict(row)
            owner = data.pop("owner_user_id")
            if totals["owners"] > 1:
                data["owner"] = str(owner)[:8] if owner else "none"
            items.append(CompactionItem(**data))
        recent = None
        if after is None:
            record_params: list[Any] = [context_id]
            record_filters = ["k.context_id = $1", "k.undone_at IS NULL"]
            mine = owned_memory_condition(principal.write_filter, record_params)
            if mine:
                record_filters.append(mine)
            recent = [
                CompactionRecord(**dict(r))
                for r in await pool.fetch(
                    f"""
                    SELECT k.id, k.created_at, k.created_by, count(DISTINCT m.id) AS summaries,
                           count(o.id) AS replaced
                    FROM compactions k
                    JOIN memories m ON m.compaction_id = k.id
                    JOIN contexts c ON c.id = m.context_id
                    LEFT JOIN memories o ON o.superseded_by = m.id
                    WHERE {' AND '.join(record_filters)}
                    GROUP BY k.id
                    ORDER BY k.created_at DESC
                    LIMIT 5
                    """,
                    *record_params,
                )
            ]
        return CompactionBatch(
            context=slug,
            total=totals["total"],
            chars=totals["chars"],
            items=items,
            next=items[-1].id if items and len(items) < len(rows) else None,
            compactions=recent,
        )

    @app.post(
        "/contexts/{slug}/compaction",
        response_model=CompactionResult,
        tags=["Memories"],
        summary="Compact memories",
        description=(
            "Creates summary memories that each replace a list of active memories of the context. The "
            "replaced ones become superseded, not deleted, all in one step. With `dry_run` nothing is "
            "written. The caller must be able to change every replaced memory."
        ),
    )
    async def apply_compaction(
        slug: Annotated[str, Path(description="Slug of the context.")],
        body: CompactionApply,
        pool: Annotated[asyncpg.Pool, Depends(get_pool)],
        provider: Annotated[EmbeddingProvider, Depends(get_embedding_provider)],
        agent: Annotated[str, Depends(agent_name)],
        principal: Annotated[Principal, Depends(require_scope("write"))],
    ):
        ids = [i for summary in body.summaries for i in summary.replaces]
        if len(ids) != len(set(ids)):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="each memory can be replaced only once"
            )
        if len(ids) > MAX_REPLACED:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"at most {MAX_REPLACED} memories can be replaced at once",
            )
        for summary in body.summaries:
            for text in (summary.content, summary.title):
                leak = find_credential_leak(text) if text else None
                if leak is not None:
                    raise HTTPException(
                        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=credential_rejection_message(leak)
                    )
        context_id = await compaction_context(pool, principal, slug)
        vectors = [] if body.dry_run else [await provider.embed_passage(s.content) for s in body.summaries]

        compaction_id = None
        async with pool.acquire() as conn:
            async with conn.transaction():
                rows = await conn.fetch(
                    """
                    SELECT m.id, m.context_id, c.slug AS context, m.title, m.content, m.importance,
                           m.occurred_at, m.status, m.owner_user_id, m.expires_at
                    FROM memories m JOIN contexts c ON c.id = m.context_id
                    WHERE m.id = ANY($1::uuid[]) ORDER BY m.id FOR UPDATE OF m
                    """,
                    ids,
                )
                found = {r["id"]: r for r in rows}
                # What the caller cannot see is reported as missing before anything else about it.
                for memory_id in ids:
                    row = found.get(memory_id)
                    if (
                        row is None
                        or not principal.context_allowed(row["context"])
                        or not readable(principal, row["owner_user_id"], row["context"])
                    ):
                        raise HTTPException(
                            status_code=status.HTTP_404_NOT_FOUND, detail=f"memory '{memory_id}' not found"
                        )
                for memory_id in ids:
                    row = found[memory_id]
                    if not writable(principal, row["owner_user_id"], row["context"]):
                        raise_read_only()
                    if row["context_id"] != context_id:
                        raise HTTPException(
                            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                            detail=f"memory {memory_id} is not in context '{slug}'",
                        )
                    if row["status"] != "active":
                        raise HTTPException(
                            status_code=status.HTTP_409_CONFLICT,
                            detail=f"memory {memory_id} is '{row['status']}', not 'active' - cannot compact",
                        )
                    if expired(row["expires_at"]):
                        raise HTTPException(
                            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                            detail=f"memory {memory_id} has expired - make it permanent first",
                        )
                planned = []
                for summary in body.summaries:
                    originals = [found[i] for i in summary.replaces]
                    # A summary belongs to whoever owned what it replaces, so it cannot mix owners.
                    if len({o["owner_user_id"] for o in originals}) > 1:
                        raise HTTPException(
                            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                            detail="a summary cannot replace memories of different owners",
                        )
                    planned.append(
                        {
                            "id": None,
                            "type": summary.type,
                            "title": summary.title or default_title(summary.content),
                            "importance": summary.importance
                            if summary.importance is not None
                            else max(o["importance"] for o in originals),
                            "occurred_at": max((o["occurred_at"] for o in originals if o["occurred_at"]), default=None),
                            "owner_user_id": originals[0]["owner_user_id"],
                            # It expires only if everything it replaces does, with the last of them.
                            "expires_at": max(o["expires_at"] for o in originals)
                            if all(o["expires_at"] for o in originals)
                            else None,
                            "replaces": [{"id": o["id"], "title": o["title"]} for o in originals],
                        }
                    )
                if not body.dry_run:
                    compaction_id = await conn.fetchval(
                        "INSERT INTO compactions (context_id, owner_user_id, created_by) VALUES ($1, $2, $3) RETURNING id",
                        context_id,
                        principal.user_id,
                        agent,
                    )
                    for summary, plan, vector in zip(body.summaries, planned, vectors):
                        plan["id"] = await conn.fetchval(
                            """
                            INSERT INTO memories (context_id, type, title, content, importance, source,
                                                  occurred_at, embedding, owner_user_id, compaction_id, expires_at)
                            VALUES ($1, $2, $3, $4, $5, $6, $7, $8::vector, $9, $10, $11)
                            RETURNING id
                            """,
                            context_id,
                            plan["type"],
                            plan["title"],
                            summary.content,
                            plan["importance"],
                            agent,
                            plan["occurred_at"],
                            _vector_literal(vector),
                            plan["owner_user_id"],
                            compaction_id,
                            plan["expires_at"],
                        )
                        await conn.execute(
                            "UPDATE memories SET status = 'superseded', superseded_by = $1, updated_at = now() "
                            "WHERE id = ANY($2::uuid[])",
                            plan["id"],
                            summary.replaces,
                        )

        if not body.dry_run:
            await log_audit(
                pool,
                agent=agent,
                action="compact",
                memory_id=None,
                detail={
                    "context": slug,
                    "compaction_id": compaction_id,
                    "summaries": [p["id"] for p in planned],
                    "replaced": len(ids),
                },
            )
        return {
            "compaction_id": compaction_id,
            "dry_run": body.dry_run,
            "replaced": len(ids),
            "created": len(planned),
            "chars_before": sum(len(found[i]["content"]) for i in ids),
            "chars_after": sum(len(s.content) for s in body.summaries),
            "summaries": planned,
        }

    @app.get(
        "/contexts/{slug}/compaction/{compaction_id}",
        response_model=CompactionDetail,
        tags=["Memories"],
        summary="Read a compaction",
        description=(
            "What a compaction did: each summary with the memories it replaced, as far as the caller "
            "can read them. It fails with 409 once the compaction was undone."
        ),
    )
    async def read_compaction(
        slug: Annotated[str, Path(description="Slug of the context.")],
        compaction_id: Annotated[UUID, Path(description="The `compaction_id` of the compaction.")],
        pool: Annotated[asyncpg.Pool, Depends(get_pool)],
        principal: Annotated[Principal, Depends(require_scope("read"))],
    ):
        """Portal-only, no client-side logic: the MCP tools and the CLI have the dry run for this."""
        if not principal.context_allowed(slug):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"token '{principal.name}' is not allowed to access context '{slug}'",
            )
        missing = HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"compaction '{compaction_id}' not found")
        record = await pool.fetchrow(
            "SELECT k.created_at, k.created_by, k.undone_at FROM compactions k "
            "JOIN contexts c ON c.id = k.context_id WHERE k.id = $1 AND c.slug = $2",
            compaction_id,
            slug,
        )
        if record is None:
            raise missing

        async def readable_memories(condition: str, value: Any) -> list[asyncpg.Record]:
            params: list[Any] = [value]
            filters = [condition]
            owned = owned_memory_condition(principal.read_filter, params)
            if owned:
                filters.append(owned)
            return await pool.fetch(
                "SELECT m.id, m.title, m.content, m.status, m.superseded_by FROM memories m "
                f"JOIN contexts c ON c.id = m.context_id WHERE {' AND '.join(filters)} ORDER BY m.created_at, m.id",
                *params,
            )

        summaries = await readable_memories("m.compaction_id = $1", compaction_id)
        if not summaries:
            raise missing
        if record["undone_at"] is not None:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="this compaction was already undone")
        replaced = await readable_memories("m.superseded_by = ANY($1::uuid[])", [s["id"] for s in summaries])
        return {
            "id": compaction_id,
            "created_at": record["created_at"],
            "created_by": record["created_by"],
            "summaries": [
                {**dict(s), "replaces": [dict(r) for r in replaced if r["superseded_by"] == s["id"]]}
                for s in summaries
            ],
        }

    @app.post(
        "/contexts/{slug}/compaction/{compaction_id}/undo",
        response_model=CompactionUndoOut,
        tags=["Memories"],
        summary="Undo a compaction",
        description=(
            "Brings the replaced memories back and archives the summaries. It fails with 409 if it was "
            "already undone or a summary has since been changed or forgotten."
        ),
    )
    async def undo_compaction(
        slug: Annotated[str, Path(description="Slug of the context.")],
        compaction_id: Annotated[UUID, Path(description="The `compaction_id` of the compaction.")],
        pool: Annotated[asyncpg.Pool, Depends(get_pool)],
        agent: Annotated[str, Depends(agent_name)],
        principal: Annotated[Principal, Depends(require_scope("write"))],
    ):
        context_id = await compaction_context(pool, principal, slug)
        missing = HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"compaction '{compaction_id}' not found")
        async with pool.acquire() as conn:
            async with conn.transaction():
                record = await conn.fetchrow(
                    "SELECT undone_at FROM compactions WHERE id = $1 AND context_id = $2 FOR UPDATE",
                    compaction_id,
                    context_id,
                )
                if record is None:
                    raise missing
                summaries = await conn.fetch(
                    "SELECT id, status, owner_user_id FROM memories WHERE compaction_id = $1 ORDER BY id FOR UPDATE",
                    compaction_id,
                )
                if any(not readable(principal, s["owner_user_id"], slug) for s in summaries):
                    raise missing
                if any(not writable(principal, s["owner_user_id"], slug) for s in summaries):
                    raise_read_only()
                if record["undone_at"] is not None:
                    raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="this compaction was already undone")
                if not summaries or any(s["status"] != "active" for s in summaries):
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail="a summary was changed or forgotten since - this compaction cannot be undone",
                    )
                summary_ids = [s["id"] for s in summaries]
                restored = await conn.fetch(
                    "UPDATE memories SET status = 'active', superseded_by = NULL, updated_at = now() "
                    "WHERE superseded_by = ANY($1::uuid[]) AND status = 'superseded' RETURNING id",
                    summary_ids,
                )
                # What was forgotten after the compaction stays forgotten.
                await conn.execute(
                    "UPDATE memories SET superseded_by = NULL WHERE superseded_by = ANY($1::uuid[])", summary_ids
                )
                await conn.execute(
                    "UPDATE memories SET status = 'archived', updated_at = now() WHERE id = ANY($1::uuid[])",
                    summary_ids,
                )
                await conn.execute("UPDATE compactions SET undone_at = now() WHERE id = $1", compaction_id)
        await log_audit(
            pool,
            agent=agent,
            action="undo_compaction",
            memory_id=None,
            detail={"context": slug, "compaction_id": compaction_id},
        )
        return {"compaction_id": compaction_id, "restored": len(restored), "archived": len(summary_ids)}

    @app.delete(
        "/contexts/{slug}",
        response_model=ContextDeleteOut,
        tags=["Contexts"],
        summary="Delete a context",
        description=(
            "Permanently deletes a context. It fails with 409 while it still has memories, unless "
            "`force=true`, which deletes them too. Admins only."
        ),
    )
    async def delete_context(
        slug: Annotated[str, Path(description="Slug of the context.")],
        pool: Annotated[asyncpg.Pool, Depends(get_pool)],
        agent: Annotated[str, Depends(agent_name)],
        principal: Annotated[Principal, Depends(require_admin())],
        force: Annotated[bool, Query(description="Also permanently delete every memory of the context.")] = False,
    ):
        """Hard-deletes a context. 409 if it still has memories (of any status),
        unless `?force=true` - in which case those memories (and, via cascade, their
        `memory_edges`) are hard-deleted first. `admin`-only (plan_v2.md SS9: token
        management-adjacent, destructive), regardless of `write` scope."""
        if not principal.context_allowed(slug):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"token '{principal.name}' is not allowed to delete context '{slug}'",
            )
        async with pool.acquire() as conn:
            async with conn.transaction():
                context = await conn.fetchrow("SELECT id, project_slug FROM contexts WHERE slug = $1 FOR UPDATE", slug)
                if context is None:
                    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"context '{slug}' not found")
                if context["project_slug"] is not None:
                    refuse_project_context(slug, context["project_slug"])
                context_id = context["id"]

                memory_count = await conn.fetchval("SELECT count(*) FROM memories WHERE context_id = $1", context_id)
                if memory_count > 0 and not force:
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail=(
                            f"context '{slug}' still has {memory_count} memories - "
                            "pass ?force=true to hard-delete them along with the context"
                        ),
                    )
                if memory_count > 0:
                    # Break the self-referencing superseded_by FK before wiping the
                    # whole context in one shot (memory_edges cascades on its own).
                    await conn.execute("UPDATE memories SET superseded_by = NULL WHERE context_id = $1", context_id)
                    await conn.execute("DELETE FROM memories WHERE context_id = $1", context_id)
                await conn.execute("DELETE FROM contexts WHERE id = $1", context_id)

        await log_audit(
            pool,
            agent=agent,
            action="delete_context",
            memory_id=None,
            detail={"context": slug, "force": force, "memories_deleted": memory_count},
        )
        return ContextDeleteOut(slug=slug, status="deleted", memories_deleted=memory_count)

    # ---------------------------------------------------------------- memories

    @app.post(
        "/memories",
        status_code=status.HTTP_201_CREATED,
        response_model=MemoryOut,
        tags=["Memories"],
        summary="Create a memory",
        description=(
            "Saves a fact, event, procedure or decision in a context. Content that looks like a "
            "password or secret is rejected."
        ),
    )
    async def create_memory(
        body: MemoryCreate,
        pool: Annotated[asyncpg.Pool, Depends(get_pool)],
        provider: Annotated[EmbeddingProvider, Depends(get_embedding_provider)],
        agent: Annotated[str, Depends(agent_name)],
        principal: Annotated[Principal, Depends(require_scope("write"))],
    ):
        if not principal.context_allowed(body.context):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"token '{principal.name}' is not allowed to write to context '{body.context}'",
            )
        leak = find_credential_leak(body.content)
        if leak is None and body.title:
            leak = find_credential_leak(body.title)
        if leak is not None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=credential_rejection_message(leak),
            )

        context_row = await pool.fetchrow(
            f"SELECT c.id, {CONTEXT_ARCHIVED_AT} AS archived_at FROM contexts c WHERE c.slug = $1", body.context
        )
        if context_row is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"unknown context '{body.context}': create it first with POST /contexts",
            )
        if context_row["archived_at"] is not None:
            refuse_archived(body.context)
        context_id = context_row["id"]

        title = body.title or default_title(body.content)
        embedding = await provider.embed_passage(body.content)
        importance = body.importance if body.importance is not None else 0.5

        # owner_user_id (Change 3): the human owner, distinct from `source` (the
        # agent/channel identifier above) - set only when this principal is tied to a
        # cerebro_auth user; NULL for the root token or a service/root-adjacent one.
        row = await pool.fetchrow(
            f"""
            WITH ins AS (
                INSERT INTO memories (context_id, type, title, content, importance, source, occurred_at, embedding, owner_user_id, client_source, expires_at)
                VALUES ($1, $2, $3, $4, $5, $6, $7, $8::vector, $9, $10, $11)
                RETURNING id, context_id, type, title, content, importance, confidence, source, client_source,
                          status, superseded_by, occurred_at, created_at, updated_at, expires_at
            )
            SELECT ins.*, c.slug AS context FROM ins JOIN contexts c ON c.id = ins.context_id
            """,
            context_id,
            body.type,
            title,
            body.content,
            importance,
            agent,
            body.occurred_at,
            _vector_literal(embedding),
            principal.user_id,
            body.source,
            body.expires_at or expiry_in(body.expires_in_days or (SHORT_TERM_DAYS if body.short_term else None)),
        )

        await log_audit(
            pool,
            agent=agent,
            action="remember",
            memory_id=row["id"],
            detail={"context": body.context, "type": body.type, "title": title},
        )
        return row_to_memory_out(row)

    @app.get(
        "/memories/search",
        response_model=MemorySearchResponse,
        tags=["Memories"],
        summary="Search memories",
        description=(
            "Searches by meaning and keywords. With `scope=auto` the context is chosen for you; if "
            "the query fits several, `results` is empty and `scope_decision` lists the candidates."
        ),
    )
    async def search_memories(
        pool: Annotated[asyncpg.Pool, Depends(get_pool)],
        provider: Annotated[EmbeddingProvider, Depends(get_embedding_provider)],
        settings_dep: Annotated[Settings, Depends(get_settings_dep)],
        agent: Annotated[str, Depends(agent_name)],
        principal: Annotated[Principal, Depends(require_scope("read"))],
        q: Annotated[str, Query(min_length=1, max_length=MAX_QUERY_CHARS, description="What to search for.")],
        context: Annotated[str | None, Query(description="Search only this context (slug).")] = None,
        scope: Annotated[str, Query(description="`auto` picks the context, `all` searches every one, or a context slug.")] = "auto",
        type: Annotated[str | None, Query(description="Only this kind of memory.")] = None,  # noqa: A002
        limit: Annotated[int, Query(ge=1, le=50, description="Maximum number of results.")] = 5,
        include_superseded: Annotated[bool, Query(description="Also return old versions that were replaced.")] = False,
        expand: Annotated[bool, Query(description="Also return, in `related`, the memories linked to the top results.")] = False,
        include_expired: Annotated[bool, Query(description="Also return expired short-term memories.")] = False,
    ):
        """Hybrid retrieval. `scope` controls the Context Engine (plan_v2.md SS7):

        - explicit `context=<slug>` (or `scope=<slug>` not equal to auto/all) filters
          directly, no engine involved - `scope_decision.mode == "explicit"`.
        - `scope=all` (default off) is the Fase 1 behavior: unfiltered hybrid search
          across every context - kept for the benchmark's control arm.
        - `scope=auto` (default) runs the Context Engine: a cheap deterministic
          preliminary scoring decides whether one context clearly dominates
          (`mode == "auto"`, results already filtered to it) or the query is
          ambiguous between 2-4 contexts (`mode == "ambiguous"`, `results` comes back
          empty on purpose - see `results_by_candidate` for a few results per
          candidate instead, and `disambiguation_id` to resolve the choice later via
          POST /disambiguations/{id}/resolve).

        `expand` (Fase 3, default False): when True, adds a separate `related` block
        with the 1-hop neighbors (memory_edges + the virtual supersedence chain) of
        the top 3 `results`, deduplicated, capped at 5. `related` is NEVER merged into
        `results` - it must not perturb retrieval metrics. Neighbors from a different
        context than the one this search resolved to (if any) are included only when
        reached via an explicit edge (`cross_context: true` on that entry) - explicit
        edges are intentional user-made bridges, not contamination.
        """
        explicit_context = context
        if explicit_context is None and scope not in ("auto", "all"):
            explicit_context = scope

        if explicit_context is not None and not principal.context_allowed(explicit_context):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"token '{principal.name}' is not allowed to search context '{explicit_context}'",
            )
        allowed_contexts = (
            list(principal.allowed_contexts) if principal.allowed_contexts is not None else None
        )

        decided_context: str | None = None

        try:
            if explicit_context is not None:
                results = await hybrid_search(
                    pool,
                    provider,
                    query=q,
                    context_slug=explicit_context,
                    type_=type,
                    limit=limit,
                    include_superseded=include_superseded,
                    include_expired=include_expired,
                    owner_filter=principal.read_filter,
                )
                scope_decision = ScopeDecisionOut(mode="explicit", context=explicit_context)
                decided_context = explicit_context

            elif scope == "all":
                results = await hybrid_search(
                    pool,
                    provider,
                    query=q,
                    context_slug=None,
                    type_=type,
                    limit=limit,
                    include_superseded=include_superseded,
                    include_expired=include_expired,
                    allowed_contexts=allowed_contexts,
                    owner_filter=principal.read_filter,
                )
                scope_decision = ScopeDecisionOut(mode="all")

            else:  # scope == "auto"
                decision: ScopeDecision = await decide_scope(
                    pool,
                    provider,
                    query=q,
                    type_=type,
                    include_superseded=include_superseded,
                    include_expired=include_expired,
                    settings=settings_dep,
                    agent=agent,
                    limit=limit,
                    allowed_contexts=allowed_contexts,
                    owner_filter=principal.read_filter,
                    owner_user_id=principal.user_id,
                    listed_for=listed_for(principal),
                )
                if decision.mode == "auto":
                    if decision.context is not None:
                        results = await hybrid_search(
                            pool,
                            provider,
                            query=q,
                            context_slug=decision.context,
                            type_=type,
                            limit=limit,
                            include_superseded=include_superseded,
                            include_expired=include_expired,
                            owner_filter=principal.read_filter,
                        )
                    else:
                        results = []
                    scope_decision = ScopeDecisionOut(
                        mode="auto",
                        context=decision.context,
                        disambiguation_id=decision.disambiguation_id,
                    )
                    decided_context = decision.context
                else:
                    results = []
                    scope_decision = ScopeDecisionOut(
                        mode="ambiguous",
                        candidates=[c.to_dict() for c in (decision.candidates or [])],
                        disambiguation_id=decision.disambiguation_id,
                        results_by_candidate={
                            slug: [row_to_memory_out(r) for r in rows]
                            for slug, rows in (decision.results_by_candidate or {}).items()
                        },
                    )
        except UnknownContextError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"unknown context '{exc}'",
            ) from exc

        related: list[dict[str, Any]] | None = None
        if expand:
            related = await get_search_related(
                pool,
                top_results=results,
                decided_context=decided_context,
                include_expired=include_expired,
            )
            if principal.allowed_contexts is not None:
                # A restricted token must never see a neighbor from a context outside
                # its allowlist, even one reached via an explicit edge (`cross_context`
                # marks an INTENTIONAL bridge for tokens that can see both sides - it
                # is not a bypass of the allowlist for tokens that can't).
                related = [r for r in related if principal.context_allowed(r["memory"]["context"])]
            if principal.owner_filter is not None:
                # Same ownership gate as `results` (Change 3): a neighbor reached via
                # an edge is not automatically "mine" just because the anchor result was.
                related = [
                    r for r in related
                    if readable(principal, r["memory"].get("owner_user_id"), r["memory"]["context"])
                ]

        await log_audit(
            pool,
            agent=agent,
            action="search",
            memory_id=None,
            detail={
                "query": q,
                "context": context,
                "scope": scope,
                "type": type,
                "limit": limit,
                "include_superseded": include_superseded,
                "result_count": len(results),
                "scope_mode": scope_decision.mode,
                "expand": expand,
                "related_count": len(related) if related is not None else None,
            },
        )
        return MemorySearchResponse(
            results=[row_to_memory_out(r) for r in results],
            scope_decision=scope_decision,
            related=related,
        )

    @app.post(
        "/disambiguations/{disambiguation_id}/resolve",
        response_model=DisambiguationResolveOut,
        tags=["Disambiguation"],
        summary="Resolve an ambiguous search",
        description="Records which context an ambiguous search was about, so later searches choose better.",
    )
    async def resolve_disambiguation_endpoint(
        disambiguation_id: Annotated[str, Path(description="The `disambiguation_id` returned by the search.")],
        body: DisambiguationResolveIn,
        pool: Annotated[asyncpg.Pool, Depends(get_pool)],
        agent: Annotated[str, Depends(agent_name)],
        principal: Annotated[Principal, Depends(require_scope("write"))],
    ):
        if not principal.context_allowed(body.context):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"token '{principal.name}' is not allowed to resolve to context '{body.context}'",
            )
        try:
            result = await resolve_disambiguation(
                pool,
                disambiguation_id=disambiguation_id,
                context_slug=body.context,
                resolved_by="agent",
                agent=agent,
                owner_filter=principal.owner_filter,
                owner_user_id=principal.user_id,
            )
        except DisambiguationNotFoundError as exc:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"no disambiguation found with id '{exc}'",
            ) from exc
        except DisambiguationAlreadyResolvedError as exc:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"disambiguation '{exc}' was already resolved",
            ) from exc
        except UnknownContextError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"unknown context '{exc}'",
            ) from exc

        await log_audit(
            pool,
            agent=agent,
            action="resolve_disambiguation",
            memory_id=None,
            detail={"disambiguation_id": disambiguation_id, "chosen_context": body.context},
        )
        return DisambiguationResolveOut(**result)

    @app.get(
        "/memories",
        response_model=MemoryListResponse,
        tags=["Memories"],
        summary="List memories",
        description=(
            "Paginated list of memories, newest first by default, with the total that matches the "
            "filters. It does not rank by meaning; use the search for that."
        ),
    )
    async def list_memories(
        pool: Annotated[asyncpg.Pool, Depends(get_pool)],
        principal: Annotated[Principal, Depends(require_scope("read"))],
        context: Annotated[str | None, Query(description="Only this context (slug).")] = None,
        type: Annotated[str | None, Query(description="Only this kind of memory.")] = None,  # noqa: A002
        status_: Annotated[Literal["active", "superseded", "archived", "all"], Query(alias="status", description="Only memories in this state; `all` for every state.")] = "active",
        sort: Annotated[Literal["created_at", "updated_at", "importance", "title", "type", "context", "expires_at"], Query(description="Field to sort by.")] = "created_at",
        order: Annotated[Literal["asc", "desc"], Query(description="Sort direction.")] = "desc",
        limit: Annotated[int, Query(ge=1, le=100, description="Maximum number of items to return.")] = 25,
        offset: Annotated[int, Query(ge=0, description="Number of items to skip, for pagination.")] = 0,
        include_archived: Annotated[bool, Query(description="Also list memories of archived contexts. Naming one in `context` lists it anyway.")] = False,
        include_expired: Annotated[bool, Query(description="Also list expired short-term memories.")] = False,
    ):
        """Paginated browse of memories (no semantic ranking -- that is `/memories/search`),
        newest first by default. Filters: `context` (slug), `type`, `status` (default
        `active`; `all` for every status). Honors the token's context scope (a restricted
        token asking for an out-of-scope `context` gets 403) and the ownership gate."""
        if context is not None and not principal.context_allowed(context):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"token '{principal.name}' is not allowed to see context '{context}'",
            )
        params: list[Any] = []
        filters: list[str] = []
        if context is not None:
            params.append(context)
            filters.append(f"c.slug = ${len(params)}")
        elif principal.allowed_contexts is not None:
            params.append(list(principal.allowed_contexts))
            filters.append(f"c.slug = ANY(${len(params)}::text[])")
        if context is None and not include_archived:
            filters.append(CONTEXT_LIVE)
        if not include_expired:
            filters.append(NOT_EXPIRED)
        if type is not None:
            params.append(type)
            filters.append(f"m.type = ${len(params)}")
        if status_ != "all":
            params.append(status_)
            filters.append(f"m.status = ${len(params)}")
        owned = owned_memory_condition(principal.read_filter, params)
        if owned:
            filters.append(owned)
        where = f"WHERE {' AND '.join(filters)}" if filters else ""
        total = await pool.fetchval(
            f"SELECT count(*) FROM memories m JOIN contexts c ON c.id = m.context_id {where}", *params
        )
        # `sort`/`order` are Literal-validated above (never user text): map to a fixed column
        sort_column = "c.slug" if sort == "context" else f"m.{sort}"
        rows = await pool.fetch(
            f"""
            SELECT m.id, c.slug AS context, m.type, m.title, m.content, m.importance, m.confidence,
                   m.source, m.client_source, m.status, m.superseded_by, m.occurred_at, m.created_at, m.updated_at, m.expires_at
            FROM memories m JOIN contexts c ON c.id = m.context_id
            {where}
            ORDER BY {sort_column} {order.upper()}{" NULLS LAST" if sort == "expires_at" else ""}, m.id
            LIMIT ${len(params) + 1} OFFSET ${len(params) + 2}
            """,
            *params,
            limit,
            offset,
        )
        return MemoryListResponse(items=[row_to_memory_out(r) for r in rows], total=total)

    @app.get(
        "/memories/{memory_id}",
        response_model=MemoryOut,
        tags=["Memories"],
        summary="Get a memory",
        description="Returns one memory by its id.",
    )
    async def get_memory(
        memory_id: Annotated[UUID, Path(description="Id of the memory.")],
        pool: Annotated[asyncpg.Pool, Depends(get_pool)],
        principal: Annotated[Principal, Depends(require_scope("read"))],
    ):
        """One memory by id, with the same context-scope and ownership checks as
        `/memories/{id}/related`."""
        await require_owned_memory(pool, principal, memory_id, write=False)
        if principal.allowed_contexts is not None:
            require_context_allowed(principal, await context_slug_of_memory(pool, memory_id), memory_id=memory_id)
        row = await pool.fetchrow(
            """
            SELECT m.id, c.slug AS context, m.type, m.title, m.content, m.importance, m.confidence,
                   m.source, m.client_source, m.status, m.superseded_by, m.occurred_at, m.created_at, m.updated_at, m.expires_at
            FROM memories m JOIN contexts c ON c.id = m.context_id WHERE m.id = $1
            """,
            memory_id,
        )
        if row is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"memory '{memory_id}' not found")
        return row_to_memory_out(row)

    @app.get(
        "/logs",
        response_model=AuditLogOut,
        tags=["Audit"],
        summary="List the audit log",
        description="Which agent did what, newest first. Includes search queries, so it is for admins only.",
    )
    async def get_logs(
        pool: Annotated[asyncpg.Pool, Depends(get_pool)],
        principal: Annotated[Principal, Depends(require_admin())],
        limit: Annotated[int, Query(ge=1, le=1000, description="Maximum number of items to return.")] = 200,
        before: Annotated[int | None, Query(ge=1, description="Cursor: pass the `next` value of the previous page to read older entries.")] = None,
        agent: Annotated[str | None, Query(description="Only entries of this agent.")] = None,
        action: Annotated[str | None, Query(description="Only this action, such as `search` or `remember`.")] = None,
    ):
        """Portal-only (no client/MCP/CLI mirror): the `audit_log` (which agent did what), newest
        first, keyset-paginated by id. Admin only: search queries are in there."""
        import json

        filters: list[str] = []
        params: list[Any] = []
        for col, val in (("agent", agent), ("action", action)):
            if val:
                params.append(val)
                filters.append(f"{col} = ${len(params)}")
        if before is not None:
            params.append(before)
            filters.append(f"id < ${len(params)}")
        params.append(limit + 1)
        rows = await pool.fetch(
            f"""
            SELECT id, created_at, agent, action, memory_id, detail FROM audit_log
            {"WHERE " + " AND ".join(filters) if filters else ""}
            ORDER BY id DESC LIMIT ${len(params)}
            """,
            *params,
        )
        more = len(rows) > limit
        items = []
        for r in rows[:limit]:
            d = dict(r)
            if isinstance(d["detail"], str):
                d["detail"] = json.loads(d["detail"])
            items.append(d)
        return {"items": items, "next": str(items[-1]["id"]) if more and items else None}

    @app.get(
        "/stats",
        response_model=StatsOut,
        tags=["Insights"],
        summary="Get memory statistics",
        description=(
            "Counts of memories by context and state, of ambiguous searches, and the preferences "
            "learned from them."
        ),
    )
    async def get_stats(
        pool: Annotated[asyncpg.Pool, Depends(get_pool)],
        principal: Annotated[Principal, Depends(require_scope("read"))],
        include_archived: Annotated[bool, Query(description="Also count archived contexts.")] = False,
    ):
        params: list[Any] = []
        conditions = [c for c in (owned_memory_condition(principal.read_filter, params),) if c]
        if not include_archived:
            conditions.append(CONTEXT_LIVE)
        owned = f"WHERE {' AND '.join(conditions)}" if conditions else ""
        memory_rows = await pool.fetch(
            f"""
            SELECT c.slug AS context,
                   CASE WHEN m.status = 'active' AND NOT {NOT_EXPIRED} THEN 'expired' ELSE m.status END AS status,
                   count(*) AS count
            FROM memories m JOIN contexts c ON c.id = m.context_id
            {owned}
            GROUP BY 1, 2
            ORDER BY 1, 2
            """,
            *params,
        )
        learned_params: list[Any] = []
        log_owned = owner_condition(principal.owner_filter, learned_params, "owner_user_id")
        disamb_row = await pool.fetchrow(
            f"""
            SELECT
                count(*) AS total,
                count(*) FILTER (WHERE resolved_by = 'auto') AS auto,
                count(*) FILTER (WHERE resolved_by = 'agent') AS agent,
                count(*) FILTER (WHERE resolved_by = 'user') AS "user",
                count(*) FILTER (WHERE resolved_by = 'local_model') AS local_model,
                count(*) FILTER (WHERE resolved_by IS NULL) AS unresolved
            FROM disambiguation_log
            {f"WHERE {log_owned}" if log_owned else ""}
            """,
            *learned_params,
        )
        preference_params: list[Any] = []
        preference_owned = owner_condition(principal.owner_filter, preference_params, "cp.owner_user_id")
        # A caller who sees several owners gets one entry per (context, term), as scoring does.
        preference_conditions = [c for c in (preference_owned,) if c]
        if not include_archived:
            preference_conditions.append(CONTEXT_LIVE)
        preference_rows = await pool.fetch(
            f"""
            SELECT c.slug AS context, cp.term, sum(cp.weight)::real AS weight
            FROM context_preferences cp
            JOIN contexts c ON c.id = cp.context_id
            {"WHERE " + " AND ".join(preference_conditions) if preference_conditions else ""}
            GROUP BY c.slug, cp.term
            ORDER BY weight DESC, c.slug, cp.term
            LIMIT 100
            """,
            *preference_params,
        )
        return StatsOut(
            memories_by_context=[
                ContextMemoryCount(context=r["context"], status=r["status"], count=r["count"])
                for r in memory_rows
                if principal.context_allowed(r["context"])
            ],
            disambiguations=DisambiguationStats(**dict(disamb_row)),
            preferences_learned=[
                PreferenceOut(context=r["context"], term=r["term"], weight=r["weight"])
                for r in preference_rows
                if principal.context_allowed(r["context"])
            ],
        )

    @app.get(
        "/size",
        response_model=MemorySizeOut,
        tags=["Insights"],
        summary="Get stored size",
        description="Characters stored per context, largest first, and in total.",
    )
    async def get_size(
        pool: Annotated[asyncpg.Pool, Depends(get_pool)],
        principal: Annotated[Principal, Depends(require_scope("read"))],
        context: Annotated[str | None, Query(description="Only this context (slug).")] = None,
        include_archived: Annotated[bool, Query(description="Also count archived contexts.")] = False,
    ):
        """Size in characters of the stored memory content, per context (largest first) and in
        total. Same visibility as `GET /memories`: a `context` outside the token's scope is a
        403, and the ownership gate applies. Contexts with nothing visible are left out."""
        if context is not None and not principal.context_allowed(context):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"token '{principal.name}' is not allowed to see context '{context}'",
            )
        params: list[Any] = []
        filters: list[str] = []
        if context is not None:
            params.append(context)
            filters.append(f"c.slug = ${len(params)}")
        elif principal.allowed_contexts is not None:
            params.append(list(principal.allowed_contexts))
            filters.append(f"c.slug = ANY(${len(params)}::text[])")
        owned = owned_memory_condition(principal.read_filter, params)
        if owned:
            filters.append(owned)
        if context is None and not include_archived:
            filters.append(CONTEXT_LIVE)
        where = f"WHERE {' AND '.join(filters)}" if filters else ""
        rows = await pool.fetch(
            f"""
            SELECT c.slug AS context,
                   count(*) FILTER (WHERE m.status = 'active' AND {NOT_EXPIRED}) AS active_memories,
                   coalesce(sum(char_length(m.content)) FILTER (WHERE m.status = 'active' AND {NOT_EXPIRED}), 0)
                       AS active_chars,
                   coalesce(sum(char_length(m.content))
                            FILTER (WHERE m.status IS DISTINCT FROM 'active' OR NOT {NOT_EXPIRED}), 0)
                       AS inactive_chars
            FROM memories m JOIN contexts c ON c.id = m.context_id
            {where}
            GROUP BY c.slug
            ORDER BY active_chars DESC, c.slug
            """,
            *params,
        )
        contexts = [ContextSize(**dict(r)) for r in rows]
        totals = {
            field: sum(getattr(c, field) for c in contexts)
            for field in ("active_memories", "active_chars", "inactive_chars")
        }
        return MemorySizeOut(contexts=contexts, totals=MemorySizeTotals(**totals))

    @app.get(
        "/disambiguations/export",
        response_model=list[DisambiguationExportRow],
        tags=["Disambiguation"],
        summary="Export the disambiguation log",
        description="Returns every recorded search disambiguation. Needs the `admin` scope.",
    )
    async def export_disambiguations(
        pool: Annotated[asyncpg.Pool, Depends(get_pool)],
        principal: Annotated[Principal, Depends(require_scope("admin"))],
        resolved_only: Annotated[bool, Query(description="Only the ones already resolved.")] = False,
    ):
        """Dumps the complete `disambiguation_log` (or only the resolved rows with
        `resolved_only=true`) as {query, candidates, chosen_context, resolved_by,
        created_at} -- the raw dataset that `cerebro-memory export-disambiguations`
        (CLI) converts to JSONL for a future local fine-tuning (Phase 4,
        plan_v2.md SS8). Does not filter by agent nor paginate: it's a full export,
        meant to be run once there is real volume.
        """
        import json

        params: list[Any] = []
        filters = ["chosen_context IS NOT NULL"] if resolved_only else []
        owned = owner_condition(principal.owner_filter, params, "owner_user_id")
        if owned:
            filters.append(owned)
        where = f"WHERE {' AND '.join(filters)}" if filters else ""
        rows = await pool.fetch(
            f"""
            SELECT query, candidates, chosen_context, resolved_by, created_at
            FROM disambiguation_log
            {where}
            ORDER BY created_at
            """,
            *params,
        )
        out = []
        for r in rows:
            d = dict(r)
            raw_candidates = d["candidates"]
            d["candidates"] = json.loads(raw_candidates) if isinstance(raw_candidates, str) else raw_candidates
            out.append(d)
        return out

    @app.patch(
        "/memories/{memory_id}",
        response_model=MemoryOut,
        tags=["Memories"],
        summary="Update a memory",
        description=(
            "Changes an active memory. New content creates a new version and marks the old one as "
            "superseded; other fields are edited in place."
        ),
    )
    async def update_memory(
        memory_id: Annotated[UUID, Path(description="Id of the memory.")],
        body: MemoryUpdate,
        pool: Annotated[asyncpg.Pool, Depends(get_pool)],
        provider: Annotated[EmbeddingProvider, Depends(get_embedding_provider)],
        agent: Annotated[str, Depends(agent_name)],
        principal: Annotated[Principal, Depends(require_scope("write"))],
    ):
        changes = body.model_dump(exclude_unset=True)
        if not changes or any(
            changes.get(k) is None for k in ("content", "title", "type", "importance", "confidence") if k in changes
        ):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="provide at least one of content, title, type, importance, confidence, occurred_at",
            )
        for text in (body.content, body.title):
            leak = find_credential_leak(text) if text else None
            if leak is not None:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail=credential_rejection_message(leak),
                )

        async with pool.acquire() as conn:
            async with conn.transaction():
                old = await conn.fetchrow("SELECT * FROM memories WHERE id = $1 FOR UPDATE", memory_id)
                if old is None:
                    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="memory not found")
                slug = await conn.fetchval("SELECT slug FROM contexts WHERE id = $1", old["context_id"])
                if not writable(principal, old["owner_user_id"], slug):
                    if slug in principal.shared_contexts:
                        raise_read_only()
                    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="memory not found")
                if old["status"] != "active":
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail=f"memory {memory_id} is '{old['status']}', not 'active' - cannot update",
                    )
                if not principal.context_allowed(slug):
                    raise HTTPException(
                        status_code=status.HTTP_403_FORBIDDEN,
                        detail=f"token '{principal.name}' is not allowed to write to context '{slug}'",
                    )

                await require_context_active(conn, old["context_id"])

                metadata_only = body.content is None or body.content == old["content"]
                if metadata_only:
                    # Metadata-only edit: same knowledge, so no new version (an importance
                    # tweak must not fill the history with superseded rows).
                    meta = {k: v for k, v in changes.items() if k not in ("content", "expires_in_days")}
                    if "expires_in_days" in changes:
                        meta["expires_at"] = expiry_in(changes["expires_in_days"])
                    if not meta:
                        raise HTTPException(
                            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                            detail="nothing to change: content is identical",
                        )
                    # Column names come from the model's own fields, never from the request.
                    sets = ", ".join(f"{col} = ${i}" for i, col in enumerate(meta, start=2))
                    updated = await conn.fetchrow(
                        f"""
                        WITH upd AS (
                            UPDATE memories SET {sets}, updated_at = now() WHERE id = $1
                            RETURNING id, context_id, type, title, content, importance, confidence, source, client_source,
                                      status, superseded_by, occurred_at, created_at, updated_at, expires_at
                        )
                        SELECT upd.*, c.slug AS context FROM upd JOIN contexts c ON c.id = upd.context_id
                        """,
                        memory_id,
                        *meta.values(),
                    )
                else:
                    embedding = await provider.embed_passage(body.content)

                    # owner_user_id carries over to the superseding row - an update() is
                    # a new version of the same memory, not a change of ownership.
                    new_row = await conn.fetchrow(
                        f"""
                        WITH ins AS (
                            INSERT INTO memories (context_id, type, title, content, importance, confidence, source, occurred_at, embedding, owner_user_id, client_source, expires_at)
                            VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9::vector, $10, $11, $12)
                            RETURNING id, context_id, type, title, content, importance, confidence, source, client_source,
                                      status, superseded_by, occurred_at, created_at, updated_at, expires_at
                        )
                        SELECT ins.*, c.slug AS context FROM ins JOIN contexts c ON c.id = ins.context_id
                        """,
                        old["context_id"],
                        changes.get("type", old["type"]),
                        changes.get("title", old["title"]),
                        body.content,
                        changes.get("importance", old["importance"]),
                        changes.get("confidence", old["confidence"]),
                        old["source"],
                        changes["occurred_at"] if "occurred_at" in changes else old["occurred_at"],
                        _vector_literal(embedding),
                        old["owner_user_id"],
                        old["client_source"],
                        expiry_in(changes["expires_in_days"]) if "expires_in_days" in changes
                            else changes.get("expires_at", old["expires_at"]),
                    )

                    await conn.execute(
                        "UPDATE memories SET status = 'superseded', superseded_by = $1, updated_at = now() WHERE id = $2",
                        new_row["id"],
                        memory_id,
                    )

        # The audit row is written after the connection is back in the pool: log_audit takes
        # one of its own, and holding two at once can exhaust the pool under concurrency.
        if metadata_only:
            await log_audit(pool, agent=agent, action="update", memory_id=memory_id, detail={"fields": sorted(meta)})
            return row_to_memory_out(updated)
        await log_audit(
            pool,
            agent=agent,
            action="update",
            memory_id=new_row["id"],
            detail={"superseded": str(memory_id)},
        )
        return row_to_memory_out(new_row)

    @app.delete(
        "/memories/{memory_id}",
        status_code=status.HTTP_200_OK,
        tags=["Memories"],
        summary="Forget a memory",
        description="Archives the memory. With `hard=true` it is deleted permanently.",
    )
    async def delete_memory(
        memory_id: Annotated[UUID, Path(description="Id of the memory.")],
        pool: Annotated[asyncpg.Pool, Depends(get_pool)],
        agent: Annotated[str, Depends(agent_name)],
        principal: Annotated[Principal, Depends(require_scope("write"))],
        hard: Annotated[bool, Query(description="Delete permanently instead of archiving.")] = False,
    ):
        if principal.allowed_contexts is not None or principal.owner_filter is not None:
            row = await pool.fetchrow(
                "SELECT c.slug AS context, m.owner_user_id FROM memories m JOIN contexts c ON c.id = m.context_id WHERE m.id = $1",
                memory_id,
            )
            if row is not None:
                if not writable(principal, row["owner_user_id"], row["context"]):
                    if row["context"] in principal.shared_contexts:
                        raise_read_only()
                    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="memory not found")
                if not principal.context_allowed(row["context"]):
                    raise HTTPException(
                        status_code=status.HTTP_403_FORBIDDEN,
                        detail=f"token '{principal.name}' is not allowed to write to context '{row['context']}'",
                    )

        if hard:
            try:
                result = await pool.execute("DELETE FROM memories WHERE id = $1", memory_id)
            except asyncpg.ForeignKeyViolationError as exc:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="cannot hard-delete: another memory's superseded_by still points to this one",
                ) from exc
            if result == "DELETE 0":
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="memory not found")
        else:
            result = await pool.execute(
                "UPDATE memories SET status = 'archived', updated_at = now() WHERE id = $1", memory_id
            )
            if result == "UPDATE 0":
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="memory not found")

        await log_audit(
            pool,
            agent=agent,
            action="forget",
            memory_id=memory_id,
            detail={"hard": hard},
        )
        return {"id": str(memory_id), "hard": hard, "status": "deleted" if hard else "archived"}

    # ---------------------------------------------------------------- Phase 3: lightweight graph

    @app.post(
        "/memories/{memory_id}/edges",
        status_code=status.HTTP_201_CREATED,
        response_model=EdgeOut,
        tags=["Relations"],
        summary="Link two memories",
        description="Creates a directed relation from this memory to another one.",
    )
    async def create_edge(
        memory_id: Annotated[UUID, Path(description="Id of the memory.")],
        body: EdgeCreate,
        pool: Annotated[asyncpg.Pool, Depends(get_pool)],
        agent: Annotated[str, Depends(agent_name)],
        principal: Annotated[Principal, Depends(require_scope("write"))],
    ):
        if memory_id != body.to_memory:  # a self-link is a 422 whatever the id
            await require_owned_memory(pool, principal, memory_id, body.to_memory)
        if principal.allowed_contexts is not None:
            from_ctx = await context_slug_of_memory(pool, memory_id)
            require_context_allowed(principal, from_ctx, memory_id=memory_id)
            to_ctx = await context_slug_of_memory(pool, body.to_memory)
            require_context_allowed(principal, to_ctx, memory_id=body.to_memory)
        for end in (memory_id, body.to_memory):
            context_id = await pool.fetchval("SELECT context_id FROM memories WHERE id = $1", end)
            if context_id is not None:
                await require_context_active(pool, context_id)
        try:
            row = await add_edge(
                pool,
                from_memory=memory_id,
                to_memory=body.to_memory,
                relation=body.relation,
                note=body.note,
                created_by=agent,
            )
        except MemoryNotFoundError as exc:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"memory '{exc}' not found",
            ) from exc
        except DuplicateEdgeError as exc:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc

        await log_audit(
            pool,
            agent=agent,
            action="add_edge",
            memory_id=memory_id,
            detail={
                "edge_id": str(row["id"]),
                "from_memory": str(row["from_memory"]),
                "to_memory": str(row["to_memory"]),
                "relation": row["relation"],
            },
        )
        return row

    @app.delete(
        "/memories/{memory_id}/edges/{edge_id}",
        tags=["Relations"],
        summary="Remove a link",
        description="Deletes a relation that touches this memory. The memories stay.",
    )
    async def delete_edge_endpoint(
        memory_id: Annotated[UUID, Path(description="Id of the memory.")],
        edge_id: Annotated[UUID, Path(description="Id of the relation.")],
        pool: Annotated[asyncpg.Pool, Depends(get_pool)],
        agent: Annotated[str, Depends(agent_name)],
        principal: Annotated[Principal, Depends(require_scope("write"))],
    ):
        not_found = f"no edge '{edge_id}' touching memory '{memory_id}'"
        if principal.allowed_contexts is not None or principal.owner_filter is not None:
            # Look up the edge itself (not just the path's memory_id) so BOTH
            # endpoints get checked - memory_id is only one side, and the other side
            # could be someone else's or sit in a context this token can't touch.
            edge_row = await pool.fetchrow(
                "SELECT from_memory, to_memory FROM memory_edges WHERE id = $1 AND (from_memory = $2 OR to_memory = $2)",
                edge_id,
                memory_id,
            )
            # edge_row is None (no such edge touching memory_id): fall through to
            # delete_edge() below, which raises the same 404 it always would.
            if edge_row is not None:
                ends = (edge_row["from_memory"], edge_row["to_memory"])
                # An edge to a memory the caller can't see is invisible to them too.
                await require_owned_memory(pool, principal, *ends, detail=not_found)
                if principal.allowed_contexts is not None:
                    for end in ends:
                        require_context_allowed(principal, await context_slug_of_memory(pool, end), memory_id=end)
        try:
            row = await delete_edge(pool, memory_id=memory_id, edge_id=edge_id)
        except EdgeNotFoundError as exc:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"no edge '{exc}' touching memory '{memory_id}'",
            ) from exc

        await log_audit(
            pool,
            agent=agent,
            action="delete_edge",
            memory_id=memory_id,
            detail={
                "edge_id": str(row["id"]),
                "from_memory": str(row["from_memory"]),
                "to_memory": str(row["to_memory"]),
                "relation": row["relation"],
            },
        )
        return {"id": str(edge_id), "status": "deleted"}

    @app.get(
        "/memories/{memory_id}/related",
        response_model=RelatedResponse,
        tags=["Relations"],
        summary="List related memories",
        description=(
            "Direct neighbors of a memory in both directions, plus the versions it replaced or was "
            "replaced by."
        ),
    )
    async def get_related_endpoint(
        memory_id: Annotated[UUID, Path(description="Id of the memory.")],
        pool: Annotated[asyncpg.Pool, Depends(get_pool)],
        principal: Annotated[Principal, Depends(require_scope("read"))],
        relation: Annotated[str | None, Query(description="Only this relation, including `supersedes`.")] = None,
        include_expired: Annotated[bool, Query(description="Also return expired short-term memories.")] = False,
    ):
        """1-hop neighbors of `memory_id`, both directions, plus the derived
        supersedence chain (`relation="supersedes"`) - see `graph.get_related`.

        Someone else's `memory_id` is a 404, like a missing one.

        `allowed_contexts` (plan_v2.md SS9): 403 if `memory_id` itself sits in a
        disallowed context (a missing memory still 404s normally, below - a
        restricted token can't tell "forbidden" from "doesn't exist" from this check
        alone). Neighbors from a disallowed context are dropped from `related`
        entirely, even ones reached via an explicit edge - `cross_context` marks an
        intentional bridge for tokens that CAN see both sides, it is not an allowlist
        bypass for tokens that can't.
        """
        await require_owned_memory(pool, principal, memory_id, write=False)
        if principal.allowed_contexts is not None:
            ctx_slug = await context_slug_of_memory(pool, memory_id)
            require_context_allowed(principal, ctx_slug, memory_id=memory_id)

        try:
            neighbors = await get_related(pool, memory_id=memory_id, relation=relation, include_expired=include_expired)
        except MemoryNotFoundError as exc:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"memory '{exc}' not found",
            ) from exc
        except InvalidRelationError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"invalid relation '{exc}': must be one of {RELATION_VOCAB} or 'supersedes'",
            ) from exc

        if principal.allowed_contexts is not None:
            neighbors = [n for n in neighbors if principal.context_allowed(n["memory"]["context"])]
        if principal.owner_filter is not None:
            neighbors = [
                n for n in neighbors
                if readable(principal, n["memory"].get("owner_user_id"), n["memory"]["context"])
            ]

        return RelatedResponse(
            memory_id=memory_id,
            related=[
                {**item, "memory": row_to_memory_out(item["memory"])} for item in neighbors
            ],
        )

    # ---------------------------------------------------------------- Phase 3: timeline

    @app.get(
        "/timeline",
        response_model=TimelineResponse,
        tags=["Insights"],
        summary="Get the timeline",
        description="Events and decisions ordered by when they happened, most recent first.",
    )
    async def timeline(
        pool: Annotated[asyncpg.Pool, Depends(get_pool)],
        principal: Annotated[Principal, Depends(require_scope("read"))],
        context: Annotated[str | None, Query(description="Only this context (slug).")] = None,
        from_: Annotated[datetime | None, Query(alias="from", description="Only from this date and time on.")] = None,
        to: Annotated[datetime | None, Query(description="Only up to this date and time.")] = None,
        limit: Annotated[int, Query(ge=1, le=200, description="Maximum number of items to return.")] = 50,
        include_archived: Annotated[bool, Query(description="Also include archived contexts. Naming one in `context` includes it anyway.")] = False,
        include_expired: Annotated[bool, Query(description="Also return expired short-term memories.")] = False,
    ):
        """`episodic`/`decision` memories, ordered by effective date
        (`occurred_at`, or `created_at` if there is no `occurred_at`) most recent first -
        meant for "what happened in X over the last few weeks". Filters: `context` (slug),
        `from`/`to` (effective date range), `limit` (default 50).
        """
        if context is not None and not principal.context_allowed(context):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"token '{principal.name}' is not allowed to see context '{context}'",
            )
        allowed_contexts = (
            list(principal.allowed_contexts) if principal.allowed_contexts is not None else None
        )
        try:
            rows = await get_timeline(
                pool,
                context=context,
                from_date=from_,
                to_date=to,
                limit=limit,
                allowed_contexts=allowed_contexts,
                owner_filter=principal.read_filter,
                include_archived=include_archived,
                include_expired=include_expired,
            )
        except GraphUnknownContextError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"unknown context '{exc}'",
            ) from exc

        return TimelineResponse(items=[row_to_memory_out(r) for r in rows])

    @app.get(
        "/activity",
        response_model=ActivityResponse,
        tags=["Insights"],
        summary="Get activity per day",
        description="Memories created and edited on each day with activity, and the years that have any.",
    )
    async def activity(
        pool: Annotated[asyncpg.Pool, Depends(get_pool)],
        principal: Annotated[Principal, Depends(require_scope("read"))],
        days: Annotated[int, Query(ge=1, le=730, description="Size of the rolling window in days. Ignored when `year` is given.")] = 365,
        year: Annotated[int | None, Query(ge=2000, le=2100, description="Calendar year (UTC) to report instead of the rolling window.")] = None,
    ):
        """Per-day counts of memories created and of memories edited on a later day
        (`updated_at` on a different UTC day than `created_at`), for the last `days`
        days or for the calendar `year`, plus the years that have any visible
        activity. Days with no activity are omitted. Honors the token's context scope
        and the ownership gate, like `/timeline`."""
        # `year` (calendar year, UTC) overrides the rolling `days` window.
        if year is not None:
            start, end = datetime(year, 1, 1, tzinfo=timezone.utc), datetime(year + 1, 1, 1, tzinfo=timezone.utc)
        else:
            end = datetime.now(timezone.utc) + timedelta(days=1)
            start = end - timedelta(days=days + 1)

        def scope(params: list[Any]) -> str:
            extra: list[str] = [CONTEXT_LIVE]
            if principal.allowed_contexts is not None:
                params.append(list(principal.allowed_contexts))
                extra.append(f"c.slug = ANY(${len(params)}::text[])")
            owned = owned_memory_condition(principal.read_filter, params)
            if owned:
                extra.append(owned)
            return "".join(f" AND {e}" for e in extra)

        params: list[Any] = [start, end]
        extra = scope(params)
        rows = await pool.fetch(
            f"""
            WITH ev AS (
                SELECT (m.created_at AT TIME ZONE 'UTC')::date AS d, 1 AS created, 0 AS updated
                FROM memories m JOIN contexts c ON c.id = m.context_id
                WHERE m.created_at >= $1 AND m.created_at < $2{extra}
                UNION ALL
                SELECT (m.updated_at AT TIME ZONE 'UTC')::date, 0, 1
                FROM memories m JOIN contexts c ON c.id = m.context_id
                WHERE m.updated_at >= $1 AND m.updated_at < $2{extra}
                  AND (m.updated_at AT TIME ZONE 'UTC')::date <> (m.created_at AT TIME ZONE 'UTC')::date
            )
            SELECT d, sum(created)::int AS created, sum(updated)::int AS updated
            FROM ev GROUP BY d ORDER BY d
            """,
            *params,
        )
        year_params: list[Any] = []
        year_extra = scope(year_params)
        year_rows = await pool.fetch(
            f"""
            SELECT DISTINCT y FROM (
                SELECT extract(year FROM m.created_at AT TIME ZONE 'UTC')::int AS y
                FROM memories m JOIN contexts c ON c.id = m.context_id WHERE true{year_extra}
                UNION
                SELECT extract(year FROM m.updated_at AT TIME ZONE 'UTC')::int
                FROM memories m JOIN contexts c ON c.id = m.context_id WHERE true{year_extra}
            ) t ORDER BY y DESC
            """,
            *year_params,
        )
        return ActivityResponse(
            days=[ActivityDay(date=r["d"].isoformat(), created=r["created"], updated=r["updated"]) for r in rows],
            years=[r["y"] for r in year_rows],
        )

    return app


def _vector_literal(vec: list[float]) -> str:
    return "[" + ",".join(f"{v:.10f}" for v in vec) + "]"


app = create_app()
