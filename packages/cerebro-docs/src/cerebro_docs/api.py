"""FastAPI app: categories, documents (CRUD + full-text search + versioning), health.

Auth: every endpoint except /health requires `Authorization: Bearer <API_TOKEN>`. The
optional `X-Agent-Name` header identifies the calling agent for `documents.created_by`
(default "unknown") - a named token's `name` always wins over it, same rule as
cerebro-memory's `agent_name()`.

NOTE (ecosistema-cerebro.md SS2): unlike `POST /memories` in cerebro-memory
(which rejects credentials via `security.py`), cerebro-docs does NOT filter content. This is
an explicit decision by Jose Luis, not an oversight - that's why `security.py` isn't
reused here.
"""

import asyncio
import logging
import re
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from typing import Annotated, Any, Literal
from uuid import UUID

import asyncpg
from fastapi import Depends, FastAPI, Header, HTTPException, Path, Query, Request, status
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from cerebro_docs.auth import (
    Principal,
    get_principal,
    hash_token,
    principal_for,
    require_admin,
    require_scope,
)
from cerebro_docs import links, transfer
from cerebro_docs.config import Settings, get_settings, require_api_token
from cerebro_docs.db import apply_migrations, check_health, create_pool
from cerebro_docs.sections import (
    VALID_OPERATIONS,
    AmbiguousHeadingError,
    HeadingNotFoundError,
    InvalidOperationError,
    Operation,
    apply_section_patch,
    find_headings,
    outline,
    read_section,
)
from cerebro_docs.slugs import slugify

logger = logging.getLogger("cerebro_docs.api")

EXCERPT_CHARS = 240
# ts_headline options for the `view=summary` excerpt of a search: two short plain-text fragments.
HEADLINE_OPTIONS = 'StartSel="", StopSel="", MaxFragments=2, MaxWords=25, MinWords=10, FragmentDelimiter=" ... "'

# Accent-folding, Spanish-stemming text search configuration (db/migrations/004_search.sql).
SEARCH_CONFIG = "'cerebro_docs.search'::regconfig"
# A search is bounded in length, words and database time.
MAX_QUERY_CHARS = 1000
MAX_QUERY_WORDS = 50
SEARCH_TIMEOUT_SECONDS = 10
WORD_SEPARATORS = r"[\s,;:!?()\u00BF\u00A1]+"
# websearch_to_tsquery operators (quotes, -word, or): a query using them is run as written.
SEARCH_OPERATORS = re.compile(r'"|(?<![\w-])-(?=\w)|\bor\b', re.IGNORECASE)
# One tsquery per meaningful word of the query ($1): Spanish and English stopwords are dropped.
SEARCH_TERMS_SQL = rf"""
    SELECT DISTINCT plainto_tsquery({SEARCH_CONFIG}, w)::text AS term
    FROM regexp_split_to_table($1, '[\s,;:!?()\u00BF\u00A1]+') AS raw, trim(BOTH '.-' FROM raw) AS w
    WHERE numnode(plainto_tsquery({SEARCH_CONFIG}, w)) > 0
      AND ts_lexize('pg_catalog.spanish_stem', lower(w)) IS DISTINCT FROM '{{}}'
      AND ts_lexize('pg_catalog.english_stem', lower(w)) IS DISTINCT FROM '{{}}'
"""


async def add_search_filter(pool: asyncpg.Pool, filters: list[str], params: list[Any], q: str) -> str:
    """Appends the full-text condition for `q` to the `WHERE` clause being built (`documents`
    aliased `d`, `categories` `c`) and returns the tsquery expression to rank and highlight with.

    Every word must match. When nothing the caller can see does, documents matching at least
    half of the meaningful words are returned instead, unless `q` uses search operators. The
    decision is taken over the already filtered rows (never widening visibility) and not over
    one page, so paging stays consistent."""
    strict = f"websearch_to_tsquery({SEARCH_CONFIG}, ${len(params) + 1})"
    match = f"d.search_vector @@ {strict}"
    if not SEARCH_OPERATORS.search(q):
        found = await pool.fetchval(
            "SELECT EXISTS (SELECT 1 FROM documents d JOIN categories c ON c.id = d.category_id "
            f"WHERE {' AND '.join([*filters, match])})",
            *params,
            q,
            timeout=SEARCH_TIMEOUT_SECONDS,
        )
        terms = [] if found else [
            r["term"] for r in await pool.fetch(SEARCH_TERMS_SQL, q, timeout=SEARCH_TIMEOUT_SECONDS)
        ]
        if terms:
            params.extend([" | ".join(f"({t})" for t in terms), terms, (len(terms) + 1) // 2])
            any_term = f"${len(params) - 2}::text::tsquery"
            filters.append(f"d.search_vector @@ {any_term}")  # lets the GIN index narrow the rows
            filters.append(
                f"(SELECT count(*) FROM unnest(${len(params) - 1}::text[]) t WHERE d.search_vector @@ t::tsquery) "
                f">= ${len(params)}::int"
            )
            return any_term
    params.append(q)
    filters.append(match)
    return strict


def add_fragment_match(params: list[Any], q: str) -> tuple[str, str]:
    """Conditions "every word of `q` appears somewhere" over the title, and over the title plus
    content of `documents` aliased `d`. Accent- and case-insensitive; LIKE wildcards in `q`
    are literal."""
    start = len(params)
    for word in dict.fromkeys(q.split() or [q]):
        params.append("%" + word.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%")
    patterns = range(start + 1, len(params) + 1)

    def every(column: str) -> str:
        return " AND ".join(f"public.unaccent({column}) ILIKE public.unaccent(${n})" for n in patterns)

    return every("d.title"), every("d.title || ' ' || d.content")


def require_searchable(q: str | None) -> None:
    if q and len([w for w in re.split(WORD_SEPARATORS, q) if w]) > MAX_QUERY_WORDS:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"search for at most {MAX_QUERY_WORDS} words",
        )


# --------------------------------------------------------------------------- models


class StrictIn(BaseModel):
    """Base for INPUT models: an unknown field is a 422, never silently ignored.

    Without this, a client typo (e.g. sending `content` instead of `body` in a
    section patch) would silently fall through to the real field's default and could
    wipe out content - same conservative criterion as ambiguous headings: an explicit
    error, never guessing (ecosistema-cerebro.md SS12)."""

    model_config = ConfigDict(extra="forbid")


class CategoryCreate(StrictIn):
    slug: str = Field(
        min_length=1,
        max_length=100,
        description="Unique identifier used in URLs. It is referenced by token and group scopes.",
    )
    name: str = Field(min_length=1, max_length=500, description="Display name.")
    description: str | None = Field(default=None, max_length=4000, description="What the category holds.")
    hidden: bool = Field(default=False, description="Leave it out of normal listings.")
    # `locked` is only set here, at creation -- it's not part of CategoryUpdate and has no
    # endpoint of its own: if it could be unlocked later, "locked" wouldn't mean
    # anything. For categories that must never be able to be revealed (e.g. cerebro-flows'
    # reference categories), see luisjdev-pendientes/ecosistema-cerebro.
    locked: bool = Field(default=False, description="It can never be made visible again. Needs `hidden`.")

    @model_validator(mode="after")
    def _locked_requires_hidden(self) -> "CategoryCreate":
        if self.locked and not self.hidden:
            raise ValueError("a 'locked' category must also be 'hidden' (locking only makes sense for hidden categories)")
        return self


class CategoryUpdate(StrictIn):
    slug: str | None = Field(
        default=None,
        min_length=1,
        max_length=100,
        description="New slug. Old document routes keep working.",
    )
    name: str | None = Field(default=None, min_length=1, max_length=500, description="New display name.")
    description: str | None = Field(default=None, max_length=4000, description="New description.")
    hidden: bool | None = Field(default=None, description="Hide or show the category.")


class CategoryOut(BaseModel):
    id: UUID
    slug: str
    name: str
    description: str | None
    hidden: bool
    locked: bool
    created_at: datetime
    updated_at: datetime
    archived_at: datetime | None = None


class CategoryDeleteOut(BaseModel):
    slug: str
    status: str
    documents_deleted: int


# Limits on what can be written; stored documents are returned whatever their size.
MAX_CONTENT_CHARS = 1_000_000
MAX_TITLE_CHARS = 500
MAX_SLUG_CHARS = 1000
MAX_HEADING_CHARS = 1000
# Contents returned by one full listing or version history; a single item always fits.
MAX_RESPONSE_CHARS = 5_000_000


class DocumentCreate(StrictIn):
    title: str = Field(min_length=1, max_length=MAX_TITLE_CHARS, description="Title of the document.")
    content: str = Field(min_length=1, max_length=MAX_CONTENT_CHARS, description="Body in Markdown.")
    category: str = Field(min_length=1, max_length=100, description="Slug of an existing category.")
    slug: str | None = Field(default=None, max_length=MAX_SLUG_CHARS, description="Identifier in the URL. Made from the title when missing.")


class DocumentReplace(StrictIn):
    title: str = Field(min_length=1, max_length=MAX_TITLE_CHARS, description="New title.")
    content: str = Field(min_length=1, max_length=MAX_CONTENT_CHARS, description="New body in Markdown, replacing the whole content.")
    category: str = Field(min_length=1, max_length=100, description="Category of the document. Change it to move it.")
    slug: str | None = Field(default=None, max_length=MAX_SLUG_CHARS, description="New slug. The current one is kept when missing.")


class DocumentOut(BaseModel):
    id: UUID
    category: str
    slug: str
    title: str
    content: str
    status: str
    created_by: str | None
    owner_user_id: UUID | None = None  # the human owner (cerebro_auth.users.id), distinct from created_by
    created_at: datetime
    updated_at: datetime
    score: float | None = None  # only populated by GET /documents?q=...
    # only populated when GET /documents/{category}/{slug} resolved via slug_redirects
    # (the requested route is no longer the current one) -- see docs_get in cerebro-mcp/server.py,
    # which uses this to alert the model to stop referencing the old route.
    redirected_from: dict[str, str] | None = None


class DocumentSectionOut(DocumentOut):
    """`GET /documents/{category}/{slug}?section=`: `content` is only that section."""

    size_chars: int  # of the whole document


class OutlineEntry(BaseModel):
    heading: str
    level: int
    size_chars: int  # subsections included


class DocumentOutlineOut(BaseModel):
    """`GET /documents/{category}/{slug}?view=outline`: the headings instead of `content`."""

    id: UUID
    category: str
    slug: str
    title: str
    status: str
    created_by: str | None
    owner_user_id: UUID | None = None
    created_at: datetime
    updated_at: datetime
    redirected_from: dict[str, str] | None = None
    size_chars: int
    preamble_chars: int  # text before the first heading
    outline: list[OutlineEntry]


class DocumentListSummary(BaseModel):
    """A `view=summary` row of `GET /documents` and `/documents/archived`: no `content`,
    but its length in characters and an excerpt (around the match when searching)."""

    id: UUID
    category: str
    slug: str
    title: str
    excerpt: str
    size_chars: int
    status: str
    created_by: str | None
    owner_user_id: UUID | None = None
    created_at: datetime
    updated_at: datetime
    score: float | None = None


class DocumentSummary(BaseModel):
    """A row of the portal's table: everything but the full content (an excerpt instead)."""

    id: UUID
    category: str
    slug: str
    title: str
    excerpt: str
    status: str
    created_by: str | None
    owner_user_id: UUID | None = None
    created_at: datetime
    updated_at: datetime
    score: float | None = None


class DocumentBrowseResponse(BaseModel):
    items: list[DocumentSummary]
    total: int  # rows matching the filters (ignoring limit/offset)


class DocumentVersionOut(BaseModel):
    version_number: int
    category: str
    title: str
    content: str
    created_at: datetime


class DocumentVersionSummary(BaseModel):
    """A `view=summary` row of `GET /documents/{id}/versions`."""

    version_number: int
    category: str
    title: str
    size_chars: int
    created_at: datetime


class SectionPatchIn(StrictIn):
    heading: str = Field(min_length=1, max_length=MAX_HEADING_CHARS, description="Exact text of the heading. It must appear only once.")
    operation: Operation = Field(description="What to do with the section.")
    body: str = Field(default="", max_length=MAX_CONTENT_CHARS, description="Markdown to put in. Not used by `delete`.")
    create_if_missing: bool = Field(
        default=False,
        description="Add the section at the end if the heading does not exist.",
    )
    new_heading_level: int = Field(default=2, ge=1, le=6, description="Heading level of a section created this way.")


class ImportItemOut(BaseModel):
    identifier: str  # as the file names it
    title: str
    # What the import does with it (in a dry run, what it would do).
    action: Literal["create", "replace", "skip", "reject"]
    exists: bool  # the category already has it
    existing_title: str | None = None  # only of an item the caller can read
    reason: str | None = None  # why it is skipped or rejected


class ImportSource(BaseModel):
    """The category as the file describes it."""

    slug: str
    name: str


class ImportCategoryOut(BaseModel):
    """The category the items go to."""

    slug: str
    name: str | None  # null when the caller is not told about an existing category
    exists: bool
    hidden: bool
    problem: str | None = None  # why nothing can be imported there (dry run only)


class CategoryImportOut(BaseModel):
    dry_run: bool
    source: ImportSource
    category: ImportCategoryOut
    items: list[ImportItemOut]
    create: int
    replace: int
    skip: int
    reject: int


class ImportLinkIn(StrictIn):
    slug: str | None = Field(default=None, max_length=100, description="Category to import into. The file's own slug when missing.")
    name: str | None = Field(default=None, max_length=500, description="Name of the category if it is created. The file's own name when missing.")
    existing: Literal["skip", "replace"] = Field(default="skip", description="What to do with documents the category already has.")
    dry_run: bool = Field(default=False, description="Change nothing; the upload answers what the import would do.")


class TransferLinkOut(BaseModel):
    path: str  # relative to this API; holds the link's secret
    method: str
    expires_at: datetime


class ActivityDay(BaseModel):
    date: str  # YYYY-MM-DD (UTC)
    created: int
    updated: int


class ActivityResponse(BaseModel):
    days: list[ActivityDay]
    years: list[int] = []  # calendar years (UTC) with visible activity, newest first


class CategoryCount(BaseModel):
    slug: str
    name: str
    count: int


class StatsOut(BaseModel):
    """Minimal mirror of cerebro-memory's GET /stats (ecosistema-cerebro.md SS11):
    cerebro-docs has no disambiguations or learned preferences, so only these
    three counts make sense here."""

    categories: int
    documents: int
    versions: int
    documents_by_category: list[CategoryCount] = []


# --------------------------------------------------------------------------- app wiring


class CategorySize(BaseModel):
    category: str
    documents: int  # active ones
    chars: int
    archived_documents: int
    archived_chars: int
    history_chars: int  # previous versions, of active and archived documents


class DocsSizeTotals(BaseModel):
    documents: int
    chars: int
    archived_documents: int
    archived_chars: int
    history_chars: int


class LargestDocument(BaseModel):
    category: str
    slug: str
    title: str
    size_chars: int


class DocsSizeOut(BaseModel):
    categories: list[CategorySize]
    totals: DocsSizeTotals
    top: list[LargestDocument]


def first_error(exc: ValidationError) -> str:
    error = exc.errors()[0]
    field = ".".join(str(p) for p in error["loc"])
    return f"{field}: {error['msg']}" if field else error["msg"]


# The body of an import, which FastAPI cannot tell from the signature.
ZIP_BODY = {
    "requestBody": {
        "required": True,
        "content": {"application/zip": {"schema": {"type": "string", "format": "binary"}}},
    }
}


async def read_zip_body(request: Request) -> transfer.Package:
    data = bytearray()
    async for chunk in request.stream():
        data += chunk
        if len(data) > transfer.MAX_ZIP_BYTES:
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail=f"the file is larger than {transfer.MAX_ZIP_BYTES // (1024 * 1024)} MB",
            )
    try:
        return await asyncio.to_thread(transfer.read_zip, bytes(data))
    except transfer.TooLargeError as exc:
        raise HTTPException(status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, detail=str(exc)) from exc
    except transfer.TransferError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        require_api_token(settings.api_token)
        links.install_redaction()
        pool = await create_pool(settings)
        applied = await apply_migrations(pool, settings)
        if applied:
            logger.info("applied migrations: %s", applied)

        app.state.pool = pool
        app.state.settings = settings
        try:
            yield
        finally:
            await pool.close()

    # No Swagger or ReDoc pages: they load scripts from a CDN on the portal's origin. The API reference
    # is /docs/api of the documentation site; /openapi.json stays.
    app = FastAPI(title="cerebro-docs", version="0.1.0", lifespan=lifespan, docs_url=None, redoc_url=None)

    @app.exception_handler(asyncio.TimeoutError)
    async def too_slow(request: Request, exc: asyncio.TimeoutError) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={"detail": "the query took too long - search for fewer or more specific words"},
        )

    # ---------------------------------------------------------------- dependencies

    def get_pool(request: Request) -> asyncpg.Pool:
        return request.app.state.pool

    def created_by_name(
        principal: Annotated[Principal, Depends(get_principal)],
        x_agent_name: Annotated[str | None, Header(description=(
            "Name of the calling agent, recorded as the author. Only used with the root token; any "
            "other token is recorded under its own name."
        ))] = None,
    ) -> str:
        """Identity used for `documents.created_by`. A named token always
        overrides the header (same rule as `agent_name()` in cerebro-memory); the
        root token has no identity of its own and falls back to the header (default "unknown")."""
        if not principal.is_root:
            return principal.name
        return x_agent_name or "unknown"

    def row_to_document_out(row: asyncpg.Record | dict[str, Any]) -> dict[str, Any]:
        data = dict(row)
        data.pop("category_id", None)
        data.setdefault("score", None)
        return data

    def require_category_allowed(principal: Principal, slug: str) -> None:
        if not principal.category_allowed(slug):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"token '{principal.name}' is not allowed to access category '{slug}'",
            )

    def apply_owner_filter(filters: list[str], params: list[Any], owner_filter: dict[str, Any] | None) -> None:
        """Appends the ownership gate (separate from and additional to the
        category gate above) to an in-progress `WHERE` clause being built as
        `filters`/`params`. Always filters on the `documents` table aliased `d`."""
        if owner_filter is None:
            return
        if "user_id" in owner_filter:
            params.append(owner_filter["user_id"])
            filters.append(f"d.owner_user_id = ${len(params)}")
        elif "user_id_in" in owner_filter:
            params.append(owner_filter["user_id_in"])
            filters.append(f"d.owner_user_id = ANY(${len(params)}::uuid[])")

    def apply_read_filter(filters: list[str], params: list[Any], principal: Principal) -> None:
        """The ownership gate for reading: `apply_owner_filter`, widened to the categories
        shared with a `user` by a group and to those of the caller's projects. Needs
        `documents d` joined to `categories c`."""
        readable = principal.shared_categories | principal.space_categories
        if principal.owner_filter is None or not readable:
            apply_owner_filter(filters, params, principal.owner_filter)
            return
        own: list[str] = []
        apply_owner_filter(own, params, principal.owner_filter)
        params.append(sorted(readable))
        filters.append(f"({own[0]} OR c.slug = ANY(${len(params)}::text[]))")

    def version_condition(principal: Principal, params: list[Any]) -> str | None:
        """Which versions (`dv`, of a document `d`) may be read: only those saved in a category
        of the token's scope and, for someone else's document shared through its category, in
        a shared one (moving it there does not publish its past)."""
        conditions: list[str] = []
        if principal.allowed_categories is not None:
            params.append(list(principal.allowed_categories))
            conditions.append(f"dv.category_id IN (SELECT id FROM categories WHERE slug = ANY(${len(params)}::text[]))")
        readable = principal.shared_categories | principal.space_categories
        if principal.owner_filter is not None and readable:
            own: list[str] = []
            apply_owner_filter(own, params, principal.owner_filter)
            params.append(sorted(readable))
            conditions.append(
                f"({own[0]} OR dv.category_id IN "
                f"(SELECT id FROM categories WHERE slug = ANY(${len(params)}::text[])))"
            )
        return " AND ".join(conditions) or None

    def listed_condition(principal: Principal, params: list[Any]) -> str | None:
        """Which categories (`c`) a `user` is told about: those they created, hold documents
        in, or a group grants by name. Using one by its exact slug is not limited by this."""
        if principal.access_level != "user" or principal.user_id is None:
            return None
        params.append(principal.user_id)
        user = len(params)
        params.append(sorted(principal.shared_categories | principal.space_categories))
        return (
            f"(c.created_by_user_id = ${user} OR c.slug = ANY(${len(params)}::text[]) OR EXISTS "
            f"(SELECT 1 FROM documents d WHERE d.category_id = c.id AND d.owner_user_id = ${user}))"
        )

    async def require_unreserved(db: asyncpg.Pool | asyncpg.Connection, principal: Principal, slug: str) -> None:
        """A slug that a group's access names can only be given to a category by an admin:
        everything filed in it becomes readable by the group."""
        if principal.access_level == "admin":
            return
        if await db.fetchval(
            "SELECT EXISTS (SELECT 1 FROM cerebro_auth.group_scopes "
            "WHERE module_scopes -> 'docs' -> 'categories' ? $1)",
            slug,
        ):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"category slug '{slug}' is reserved by a group's access - only an admin can use it",
            )

    def refuse_archived(slug: str) -> None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"category '{slug}' is archived - nothing can be created or edited in it until it is "
                "restored (POST /categories/{slug}/unarchive)"
            ),
        )

    def refuse_project_category(slug: str, project: str) -> None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"category '{slug}' belongs to the project '{project}': it is archived, restored and "
                "deleted with the project, and its slug cannot be changed"
            ),
        )

    async def require_response_size(pool: asyncpg.Pool, sql: str, params: list[Any], advice: str) -> None:
        """413 when the `content` of the rows of `sql` is too much for one response."""
        row = await pool.fetchrow(
            f"SELECT count(*) AS n, coalesce(sum(char_length(content)), 0) AS chars FROM ({sql}) AS page", *params
        )
        if row["n"] > 1 and row["chars"] > MAX_RESPONSE_CHARS:
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail=f"{row['chars']} characters of content, over the limit of {MAX_RESPONSE_CHARS} - {advice}",
            )

    async def require_document(
        db: asyncpg.Pool | asyncpg.Connection,
        principal: Principal,
        document_id: UUID,
        *,
        for_update: bool = False,
        write: bool = True,
    ) -> asyncpg.Record:
        """The document (with its `category` slug) if the caller may act on it. Ownership is
        part of the lookup, so someone else's document is the same 404 as a missing one, and
        it is checked before the category gate, whose 403 would reveal that it exists.
        `write` requires ownership, or using the project that owns its category: a document the
        caller can only read is a 403."""
        filters = ["d.id = $1"]
        params: list[Any] = [document_id]
        apply_read_filter(filters, params, principal)
        row = await db.fetchrow(
            f"""
            SELECT d.*, c.slug AS category, c.archived_at AS category_archived_at
            FROM documents d JOIN categories c ON c.id = d.category_id
            WHERE {' AND '.join(filters)}
            {'FOR UPDATE OF d' if for_update else ''}
            """,
            *params,
        )
        if row is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="document not found")
        require_category_allowed(principal, row["category"])
        if write and row["category"] not in principal.space_categories and not principal.owns(row["owner_user_id"]):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="you can read this document, but only its owner can change it",
            )
        return row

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

    # ---------------------------------------------------------------- stats

    @app.get(
        "/stats",
        response_model=StatsOut,
        tags=["Insights"],
        summary="Get document statistics",
        description="Counts of categories, documents and versions visible to the token.",
    )
    async def get_stats(
        pool: Annotated[asyncpg.Pool, Depends(get_pool)],
        principal: Annotated[Principal, Depends(require_scope("read"))],
        include_archived: Annotated[bool, Query(description="Also count archived categories.")] = False,
    ):
        """Counts of categories/documents/versions (minimal mirror of cerebro-memory's
        GET /stats). Counts only what's visible to the caller (category scope and
        ownership) -- same silent-filtering criterion as the rest of cerebro-docs'
        listings (never a 403 on an aggregate, it's just narrowed)."""
        # Categories have no owner; documents and versions are counted through the same
        # category scope and ownership gate as the listings.
        params: list[Any] = []
        filters: list[str] = []
        if not include_archived:
            filters.append("c.archived_at IS NULL")
        if principal.allowed_categories is not None:
            params.append(list(principal.allowed_categories))
            filters.append(f"c.slug = ANY(${len(params)}::text[])")
        listed_params = list(params)
        listed = listed_condition(principal, listed_params)
        category_filters = [*filters, listed] if listed else filters
        categories = await pool.fetchval(
            "SELECT count(*) FROM categories c"
            + (f" WHERE {' AND '.join(category_filters)}" if category_filters else ""),
            *listed_params,
        )
        apply_read_filter(filters, params, principal)
        where = f"WHERE {' AND '.join(filters)}" if filters else ""
        visible = "FROM documents d JOIN categories c ON c.id = d.category_id"
        documents = await pool.fetchval(f"SELECT count(*) {visible} {where}", *params)
        version_params = list(params)
        saved = version_condition(principal, version_params)
        version_where = f"WHERE {' AND '.join([*filters, saved])}" if saved else where
        versions = await pool.fetchval(
            f"SELECT count(*) {visible} JOIN document_versions dv ON dv.document_id = d.id {version_where}",
            *version_params,
        )
        # Per-category breakdown (portal pie chart).
        rows = await pool.fetch(
            f"""
            SELECT c.slug, c.name, count(*)::int AS count
            FROM documents d JOIN categories c ON c.id = d.category_id
            {where} GROUP BY c.slug, c.name ORDER BY count(*) DESC, c.name
            """,
            *params,
        )
        return StatsOut(
            categories=categories,
            documents=documents,
            versions=versions,
            documents_by_category=[CategoryCount(**dict(r)) for r in rows],
        )

    # ---------------------------------------------------------------- size

    @app.get(
        "/size",
        response_model=DocsSizeOut,
        tags=["Insights"],
        summary="Get stored size",
        description="Characters stored per category, largest first, in total, and the largest documents.",
    )
    async def get_size(
        pool: Annotated[asyncpg.Pool, Depends(get_pool)],
        principal: Annotated[Principal, Depends(require_scope("read"))],
        category: Annotated[str | None, Query(description="Only this category (slug).")] = None,
        top: Annotated[int, Query(ge=1, le=50, description="How many of the largest items to list.")] = 10,
        include_archived: Annotated[bool, Query(description="Also count archived categories.")] = False,
    ):
        """Size in characters of the stored documents, per category (largest first) and in
        total, plus the `top` largest active documents. Same visibility as `GET /documents`:
        an explicit `category` is taken as-is (403 outside the token's scope), otherwise
        `hidden` categories are left out and `allowed_categories` applies; the ownership gate
        stacks on top, version history included."""
        filters: list[str] = []
        params: list[Any] = []
        if category is not None:
            require_category_allowed(principal, category)
            params.append(category)
            filters.append(f"c.slug = ${len(params)}")
        else:
            filters.append("c.hidden = false")
            if not include_archived:
                filters.append("c.archived_at IS NULL")
            if principal.allowed_categories is not None:
                params.append(list(principal.allowed_categories))
                filters.append(f"c.slug = ANY(${len(params)}::text[])")
        apply_read_filter(filters, params, principal)
        where = f"WHERE {' AND '.join(filters)}"

        history_params = list(params)
        saved = version_condition(principal, history_params)
        history_filter = f"AND {saved.replace('dv.', 'v.')}" if saved else ""

        rows = await pool.fetch(
            f"""
            SELECT c.slug AS category,
                   count(*) FILTER (WHERE d.status = 'active') AS documents,
                   coalesce(sum(char_length(d.content)) FILTER (WHERE d.status = 'active'), 0) AS chars,
                   count(*) FILTER (WHERE d.status = 'archived') AS archived_documents,
                   coalesce(sum(char_length(d.content)) FILTER (WHERE d.status = 'archived'), 0) AS archived_chars,
                   coalesce(sum(h.chars), 0)::bigint AS history_chars
            FROM documents d
            JOIN categories c ON c.id = d.category_id
            LEFT JOIN LATERAL (
                SELECT sum(char_length(v.content)) AS chars FROM document_versions v
                WHERE v.document_id = d.id {history_filter}
            ) h ON true
            {where}
            GROUP BY c.slug
            ORDER BY chars DESC, c.slug
            """,
            *history_params,
        )
        largest = await pool.fetch(
            f"""
            SELECT c.slug AS category, d.slug, d.title, char_length(d.content) AS size_chars
            FROM documents d JOIN categories c ON c.id = d.category_id
            {where} AND d.status = 'active'
            ORDER BY size_chars DESC, c.slug, d.slug
            LIMIT ${len(params) + 1}
            """,
            *params,
            top,
        )
        categories = [CategorySize(**dict(r)) for r in rows]
        totals = {field: sum(getattr(c, field) for c in categories) for field in DocsSizeTotals.model_fields}
        return DocsSizeOut(
            categories=categories,
            totals=DocsSizeTotals(**totals),
            top=[LargestDocument(**dict(r)) for r in largest],
        )

    # ---------------------------------------------------------------- activity

    @app.get(
        "/activity",
        response_model=ActivityResponse,
        tags=["Insights"],
        summary="Get activity per day",
        description="Documents created and edited on each day with activity, and the years that have any.",
    )
    async def activity(
        pool: Annotated[asyncpg.Pool, Depends(get_pool)],
        principal: Annotated[Principal, Depends(require_scope("read"))],
        days: Annotated[int, Query(ge=1, le=730, description="Size of the rolling window in days. Ignored when `year` is given.")] = 365,
        year: Annotated[int | None, Query(ge=2000, le=2100, description="Calendar year (UTC) to report instead of the rolling window.")] = None,
    ):
        """Per-day counts of documents created and of documents edited on a later
        UTC day, for the last `days` days or for the calendar `year` (days without
        activity are omitted), plus the years that have any visible activity.
        Honors the token's category scope and the ownership gate."""
        # `year` (calendar year, UTC) overrides the rolling `days` window.
        if year is not None:
            start, end = datetime(year, 1, 1, tzinfo=timezone.utc), datetime(year + 1, 1, 1, tzinfo=timezone.utc)
        else:
            end = datetime.now(timezone.utc) + timedelta(days=1)
            start = end - timedelta(days=days + 1)

        def scope(params: list[Any]) -> str:
            filters: list[str] = ["c.archived_at IS NULL"]
            if principal.allowed_categories is not None:
                params.append(list(principal.allowed_categories))
                filters.append(f"c.slug = ANY(${len(params)}::text[])")
            apply_read_filter(filters, params, principal)
            return "".join(f" AND {f}" for f in filters)

        params: list[Any] = [start, end]
        extra = scope(params)
        rows = await pool.fetch(
            f"""
            WITH ev AS (
                SELECT (d.created_at AT TIME ZONE 'UTC')::date AS day, 1 AS created, 0 AS updated
                FROM documents d JOIN categories c ON c.id = d.category_id
                WHERE d.created_at >= $1 AND d.created_at < $2{extra}
                UNION ALL
                SELECT (d.updated_at AT TIME ZONE 'UTC')::date, 0, 1
                FROM documents d JOIN categories c ON c.id = d.category_id
                WHERE d.updated_at >= $1 AND d.updated_at < $2{extra}
                  AND (d.updated_at AT TIME ZONE 'UTC')::date <> (d.created_at AT TIME ZONE 'UTC')::date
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
                SELECT extract(year FROM d.created_at AT TIME ZONE 'UTC')::int AS y
                FROM documents d JOIN categories c ON c.id = d.category_id WHERE true{year_extra}
                UNION
                SELECT extract(year FROM d.updated_at AT TIME ZONE 'UTC')::int
                FROM documents d JOIN categories c ON c.id = d.category_id WHERE true{year_extra}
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
        description="Creates a category to file documents under. The slug must be unique.",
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
                INSERT INTO categories (slug, name, description, hidden, locked, created_by_user_id)
                VALUES ($1, $2, $3, $4, $5, $6)
                RETURNING id, slug, name, description, hidden, locked, created_at, updated_at, archived_at
                """,
                body.slug,
                body.name,
                body.description,
                body.hidden,
                body.locked,
                principal.user_id,
            )
        except asyncpg.UniqueViolationError as exc:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"category slug '{body.slug}' already exists",
            ) from exc
        return dict(row)

    @app.get(
        "/categories",
        response_model=list[CategoryOut],
        tags=["Categories"],
        summary="List categories",
        description="Lists the categories the token can see. Hidden ones are left out unless you ask for them.",
    )
    async def list_categories(
        pool: Annotated[asyncpg.Pool, Depends(get_pool)],
        principal: Annotated[Principal, Depends(require_scope("read"))],
        include_hidden: Annotated[bool, Query(description="Also list hidden categories.")] = False,
        include_archived: Annotated[bool, Query(description="Also list archived categories.")] = False,
    ):
        """`hidden` categories are left out unless `include_hidden=true`, which the
        portal uses to manage them (locked ones included, though they can never be
        revealed). Without it a hidden category is only reachable by knowing its
        exact slug in advance (create_document/get_document don't filter by
        `hidden`, only listings do). The category scope applies either way."""
        params: list[Any] = [include_hidden, include_archived]
        listed = listed_condition(principal, params)
        rows = await pool.fetch(
            f"""
            SELECT c.id, c.slug, c.name, c.description, c.hidden, c.locked, c.created_at, c.updated_at, c.archived_at
            FROM categories c WHERE (c.hidden = false OR $1) AND (c.archived_at IS NULL OR $2) {f"AND {listed}" if listed else ""}
            ORDER BY c.created_at
            """,
            *params,
        )
        return [dict(r) for r in rows if principal.category_allowed(r["slug"])]

    @app.patch(
        "/categories/{slug}",
        response_model=CategoryOut,
        tags=["Categories"],
        summary="Edit a category",
        description=(
            "Changes a category. If the slug changes, the old routes of its documents keep working. "
            "Only its creator or an admin can."
        ),
    )
    async def update_category(
        slug: Annotated[str, Path(description="Slug of the category.")],
        body: CategoryUpdate,
        pool: Annotated[asyncpg.Pool, Depends(get_pool)],
        principal: Annotated[Principal, Depends(require_scope("write"))],
    ):
        """Only the user who created the category, or an admin, can do this.

        Renames/edits a category WITHOUT touching `documents` - its documents'
        `/{category}/{slug}` routes change for free when the join resolves,
        because `category_id` is an FK, never copied text (ecosistema-cerebro.md
        SS6). If the slug changes, registers a redirect for each document in the
        category (its external route moves even though `category_id` doesn't change) - see
        luisjdev-pendientes/ecosistema-cerebro, "Slug redirects"."""
        require_category_allowed(principal, slug)
        if body.slug is not None:
            require_category_allowed(principal, body.slug)

        fields: list[str] = []
        params: list[Any] = []
        if body.slug is not None:
            params.append(body.slug)
            fields.append(f"slug = ${len(params)}")
        if body.name is not None:
            params.append(body.name)
            fields.append(f"name = ${len(params)}")
        if body.description is not None:
            params.append(body.description)
            fields.append(f"description = ${len(params)}")
        if body.hidden is not None:
            params.append(body.hidden)
            fields.append(f"hidden = ${len(params)}")

        async with pool.acquire() as conn:
            async with conn.transaction():
                old = await conn.fetchrow(
                    "SELECT id, slug, hidden, locked, created_by_user_id, project_slug FROM categories "
                    "WHERE slug = $1 FOR UPDATE",
                    slug,
                )
                if old is None:
                    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"category '{slug}' not found")

                # The members of its project may also describe a project's category.
                member = slug in principal.space_categories and body.hidden is None and body.slug in (None, slug)
                if not member and not principal.may_modify(old["created_by_user_id"]):
                    raise HTTPException(
                        status_code=status.HTTP_403_FORBIDDEN,
                        detail=f"only the user who created category '{slug}', or an admin, can modify it",
                    )
                if old["project_slug"] is not None and body.slug not in (None, slug):
                    refuse_project_category(slug, old["project_slug"])

                if old["locked"] and body.hidden is False:
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail=f"category '{slug}' is locked - it can never be revealed (hidden=false)",
                    )

                if not fields:
                    row = await conn.fetchrow(
                        "SELECT id, slug, name, description, hidden, locked, created_at, updated_at, archived_at "
                        "FROM categories WHERE id = $1",
                        old["id"],
                    )
                    return dict(row)

                if body.slug is not None and body.slug != old["slug"]:
                    await require_unreserved(conn, principal, body.slug)

                fields.append("updated_at = now()")
                params.append(old["id"])
                sql = (
                    f"UPDATE categories SET {', '.join(fields)} WHERE id = ${len(params)} "
                    "RETURNING id, slug, name, description, hidden, locked, created_at, updated_at, archived_at"
                )
                try:
                    row = await conn.fetchrow(sql, *params)
                except asyncpg.UniqueViolationError as exc:
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail=f"category slug '{body.slug}' already exists",
                    ) from exc

                if body.slug is not None and body.slug != old["slug"]:
                    await conn.execute(
                        """
                        INSERT INTO slug_redirects (old_category, old_slug, document_id)
                        SELECT $1, d.slug, d.id FROM documents d WHERE d.category_id = $2
                        ON CONFLICT (old_category, old_slug)
                        DO UPDATE SET document_id = EXCLUDED.document_id, created_at = now()
                        -- a redirect that leads to someone else's document stays theirs
                        WHERE EXISTS (
                            SELECT 1 FROM documents a, documents b
                            WHERE a.id = slug_redirects.document_id AND b.id = EXCLUDED.document_id
                              AND a.owner_user_id IS NOT DISTINCT FROM b.owner_user_id
                        )
                        """,
                        old["slug"],
                        old["id"],
                    )

        return dict(row)

    async def set_category_archived(
        pool: asyncpg.Pool, principal: Principal, slug: str, archived: bool
    ) -> dict[str, Any]:
        require_category_allowed(principal, slug)
        async with pool.acquire() as conn:
            async with conn.transaction():
                old = await conn.fetchrow(
                    "SELECT created_by_user_id, project_slug FROM categories WHERE slug = $1 FOR UPDATE", slug
                )
                if old is None:
                    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"category '{slug}' not found")
                if old["project_slug"] is not None and (
                    slug in principal.space_categories or principal.may_modify(old["created_by_user_id"])
                ):
                    refuse_project_category(slug, old["project_slug"])
                if not principal.may_modify(old["created_by_user_id"]):
                    raise HTTPException(
                        status_code=status.HTTP_403_FORBIDDEN,
                        detail=f"only the user who created category '{slug}', or an admin, can modify it",
                    )
                # Archiving twice keeps the first date.
                row = await conn.fetchrow(
                    "UPDATE categories SET archived_at = CASE WHEN $2 THEN coalesce(archived_at, now()) END, "
                    "updated_at = now() WHERE slug = $1 "
                    "RETURNING id, slug, name, description, hidden, locked, created_at, updated_at, archived_at",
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
            "Takes a category and its documents out of listings and search, and refuses new or edited "
            "documents in it. Nothing is deleted: its documents are still read by path, and naming it "
            "lists and searches them. Only its creator or an admin can."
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
            "Permanently deletes a category. It fails with 409 while it has documents, unless "
            "`force=true`, which deletes them and their history. Admins only."
        ),
    )
    async def delete_category(
        slug: Annotated[str, Path(description="Slug of the category.")],
        pool: Annotated[asyncpg.Pool, Depends(get_pool)],
        principal: Annotated[Principal, Depends(require_admin())],
        force: Annotated[bool, Query(description="Also permanently delete its documents and their history.")] = False,
    ):
        """409 if the category still has documents, unless `?force=true` - in which
        case `documents.category_id`'s `ON DELETE CASCADE` (and
        `document_versions.document_id`'s over those documents) does the full
        cascade with a single DELETE. `admin`-only, same criterion as
        `DELETE /contexts/{slug}` in cerebro-memory (destructive)."""
        require_category_allowed(principal, slug)
        async with pool.acquire() as conn:
            async with conn.transaction():
                category = await conn.fetchrow("SELECT id, project_slug FROM categories WHERE slug = $1 FOR UPDATE", slug)
                if category is None:
                    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"category '{slug}' not found")
                if category["project_slug"] is not None:
                    refuse_project_category(slug, category["project_slug"])
                category_id = category["id"]

                doc_count = await conn.fetchval("SELECT count(*) FROM documents WHERE category_id = $1", category_id)
                if doc_count > 0 and not force:
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail=(
                            f"category '{slug}' still has {doc_count} documents - "
                            "pass ?force=true to hard-delete them (and their version history) along with the category"
                        ),
                    )
                await conn.execute("DELETE FROM categories WHERE id = $1", category_id)

        return CategoryDeleteOut(slug=slug, status="deleted", documents_deleted=doc_count)

    # ---------------------------------------------------------------- category export / import

    async def find_exportable(pool: asyncpg.Pool, principal: Principal, slug: str) -> asyncpg.Record:
        require_category_allowed(principal, slug)
        params: list[Any] = []
        listed = listed_condition(principal, params)
        params.append(slug)
        category = await pool.fetchrow(
            f"SELECT c.id, c.slug, c.name, c.description, c.hidden FROM categories c "
            f"WHERE c.slug = ${len(params)}{f' AND {listed}' if listed else ''}",
            *params,
        )
        if category is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"category '{slug}' not found")
        return category

    @app.get(
        "/categories/{slug}/export",
        response_class=Response,
        responses={200: {"content": {"application/zip": {}}, "description": "The .zip file."}},
        tags=["Categories"],
        summary="Export a category",
        description=(
            "Downloads a .zip with `category.json` and one Markdown file per document you can read. "
            "Only current contents: no history and no archived documents."
        ),
    )
    async def export_category(
        slug: Annotated[str, Path(description="Slug of the category.")],
        pool: Annotated[asyncpg.Pool, Depends(get_pool)],
        principal: Annotated[Principal, Depends(require_scope("read"))],
    ):
        category = await find_exportable(pool, principal, slug)
        params = [category["id"]]
        filters = ["c.id = $1", "d.status = 'active'"]
        apply_read_filter(filters, params, principal)
        source = f"FROM documents d JOIN categories c ON c.id = d.category_id WHERE {' AND '.join(filters)}"
        size = await pool.fetchrow(f"SELECT count(*) AS n, coalesce(sum(char_length(d.content)), 0) AS chars {source}", *params)
        try:
            if size["n"] > transfer.MAX_ITEMS or size["chars"] > transfer.MAX_TOTAL_BYTES:
                raise transfer.too_large(f"{size['n']} documents and {size['chars']} characters")
            rows = await pool.fetch(f"SELECT d.slug, d.title, d.content {source} ORDER BY d.slug", *params)
            manifest = {key: category[key] for key in ("slug", "name", "description", "hidden")}
            data = await asyncio.to_thread(
                transfer.build_zip, manifest, [(r["slug"], r["title"], r["content"]) for r in rows]
            )
        except transfer.TooLargeError as exc:
            raise HTTPException(status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, detail=str(exc)) from exc
        return Response(
            data,
            media_type="application/zip",
            headers={"Content-Disposition": f'attachment; filename="{transfer.download_name(slug)}"'},
        )

    async def plan_document(
        conn: asyncpg.Connection,
        principal: Principal,
        category: asyncpg.Record | None,
        slug: str,
        item: transfer.Item,
        existing: str,
        *,
        lock: bool,
    ) -> tuple[dict[str, Any], UUID | None]:
        """What importing `item` into the category `slug` does, and the id of the document it
        replaces. The content of a document the caller cannot read is never looked at."""
        out: dict[str, Any] = {"identifier": item.identifier, "title": item.title, "exists": False}

        def reject(reason: str) -> tuple[dict[str, Any], None]:
            return {**out, "action": "reject", "reason": reason}, None

        if item.error is not None:
            return reject(item.error)
        try:
            DocumentCreate(title=item.title, content=item.text, category=slug, slug=item.identifier)
        except ValidationError as exc:
            return reject(first_error(exc))
        if category is None:
            return {**out, "action": "create"}, None
        params: list[Any] = [category["id"], item.identifier]
        filters = ["c.id = $1", "d.slug = $2"]
        apply_read_filter(filters, params, principal)
        found = await conn.fetchrow(
            "SELECT d.id, d.title, d.status, d.owner_user_id FROM documents d "
            f"JOIN categories c ON c.id = d.category_id WHERE {' AND '.join(filters)}"
            f"{' FOR UPDATE OF d' if lock else ''}",
            *params,
        )
        if found is None:
            if await conn.fetchval(
                "SELECT EXISTS (SELECT 1 FROM documents WHERE category_id = $1 AND slug = $2)",
                category["id"],
                item.identifier,
            ):
                out["exists"] = True
                return reject("this identifier is already taken in the category")
            return {**out, "action": "create"}, None
        out |= {"exists": True, "existing_title": found["title"]}
        if existing == "skip":
            return {**out, "action": "skip", "reason": "already exists"}, None
        if slug not in principal.space_categories and not principal.owns(found["owner_user_id"]):
            return reject("only its owner can replace it")
        if found["status"] == "archived":
            return reject("the existing document is archived - restore it first")
        return {**out, "action": "replace"}, found["id"]

    @app.post(
        "/categories/import",
        response_model=CategoryImportOut,
        openapi_extra=ZIP_BODY,
        tags=["Categories"],
        summary="Import a category",
        description=(
            "Imports the .zip of a category export, sent as the request body (`application/zip`). "
            "The documents go to the category with the file's slug, or `slug`; it is created if it "
            "does not exist, and an existing one is not changed. Imported documents belong to you. "
            "With `existing=replace`, yours are replaced and their previous content is kept as a "
            "version. Use `dry_run=true` to see what would happen. What cannot be imported is listed "
            "with its reason; the rest is saved in one transaction."
        ),
    )
    async def import_category(
        request: Request,
        pool: Annotated[asyncpg.Pool, Depends(get_pool)],
        creator: Annotated[str, Depends(created_by_name)],
        principal: Annotated[Principal, Depends(require_scope("write"))],
        dry_run: Annotated[bool, Query(description="Change nothing; answer what the import would do.")] = False,
        slug: Annotated[str | None, Query(max_length=100, description="Category to import into. The file's own slug when missing.")] = None,
        name: Annotated[str | None, Query(max_length=500, description="Name of the category if it is created. The file's own name when missing.")] = None,
        existing: Annotated[Literal["skip", "replace"], Query(description="What to do with documents the category already has.")] = "skip",
    ):
        package = await read_zip_body(request)
        meta = package.category
        source = {key: str(meta.get(key) or "")[:500] for key in ("slug", "name")}
        target = slug if slug is not None else source["slug"]

        async with pool.acquire() as conn:
            async with conn.transaction():
                problem: tuple[int, str] | None = None
                category: asyncpg.Record | None = None
                shown_name: str | None = None
                hidden = False
                new: CategoryCreate | None = None
                if not principal.category_allowed(target):
                    problem = (403, f"token '{principal.name}' is not allowed to access category '{target}'")
                elif not transfer.storable(target) or not transfer.storable(name or ""):
                    problem = (422, "the slug or name has characters that cannot be stored")
                else:
                    category = await conn.fetchrow(
                        "SELECT id, slug, name, hidden, archived_at FROM categories WHERE slug = $1"
                        f"{'' if dry_run else ' FOR SHARE'}",
                        target,
                    )
                    if category is None:
                        try:
                            new = CategoryCreate(
                                slug=target,
                                name=name if name is not None else meta.get("name"),
                                description=meta.get("description"),
                                hidden=bool(meta.get("hidden", False)),
                            )
                            shown_name, hidden = new.name, new.hidden
                            if "/" in target:
                                problem = (422, "slug: it cannot contain '/'")
                            else:
                                await require_unreserved(conn, principal, target)
                        except ValidationError as exc:
                            problem = (422, first_error(exc))
                        except HTTPException as exc:
                            problem = (exc.status_code, exc.detail)
                    else:
                        hidden = category["hidden"]
                        params: list[Any] = [category["id"]]
                        listed = listed_condition(principal, params)
                        if not listed or await conn.fetchval(
                            f"SELECT EXISTS (SELECT 1 FROM categories c WHERE c.id = $1 AND {listed})", *params
                        ):
                            shown_name = category["name"]
                        if category["archived_at"] is not None:
                            problem = (409, f"category '{target}' is archived - restore it before importing into it")

                if problem and not dry_run:
                    raise HTTPException(status_code=problem[0], detail=problem[1])

                category_id = category["id"] if category else None
                if new is not None and not dry_run:
                    category_id = await conn.fetchval(
                        "INSERT INTO categories (slug, name, description, hidden, locked, created_by_user_id) "
                        "VALUES ($1, $2, $3, $4, false, $5) ON CONFLICT (slug) DO NOTHING RETURNING id",
                        new.slug,
                        new.name,
                        new.description,
                        new.hidden,
                        principal.user_id,
                    )
                    if category_id is None:
                        raise HTTPException(status_code=409, detail=f"category slug '{target}' already exists")

                items: list[dict[str, Any]] = []
                for item in [] if problem else package.items:
                    out, replaced = await plan_document(
                        conn, principal, category, target, item, existing, lock=not dry_run
                    )
                    if not dry_run and out["action"] == "create":
                        created = await conn.fetchval(
                            "INSERT INTO documents (category_id, slug, title, content, created_by, owner_user_id) "
                            "VALUES ($1, $2, $3, $4, $5, $6) ON CONFLICT (category_id, slug) DO NOTHING RETURNING id",
                            category_id,
                            item.identifier,
                            item.title,
                            item.text,
                            creator,
                            principal.user_id,
                        )
                        if created is None:  # saved by someone else meanwhile
                            out |= {"action": "reject", "exists": True, "reason": "this identifier is already taken in the category"}
                    elif not dry_run and out["action"] == "replace":
                        await conn.execute(
                            "INSERT INTO document_versions (document_id, content, title, category_id, version_number) "
                            "SELECT d.id, d.content, d.title, d.category_id, "
                            "(SELECT COALESCE(MAX(v.version_number), 0) + 1 FROM document_versions v WHERE v.document_id = d.id) "
                            "FROM documents d WHERE d.id = $1",
                            replaced,
                        )
                        await conn.execute(
                            "UPDATE documents SET title = $1, content = $2, updated_at = now() WHERE id = $3",
                            item.title,
                            item.text,
                            replaced,
                        )
                    items.append(out)

        return {
            "dry_run": dry_run,
            "source": source,
            "category": {
                "slug": target,
                "name": shown_name,
                "exists": category is not None,
                "hidden": hidden,
                "problem": problem[1] if problem else None,
            },
            "items": items,
            **{action: sum(i["action"] == action for i in items) for action in ("create", "replace", "skip", "reject")},
        }

    # ---------------------------------------------------------------- temporary export / import links

    def caller_hash(request: Request) -> str:
        return hash_token(request.headers["authorization"][len("Bearer ") :])

    async def use_link(
        request: Request, pool: asyncpg.Pool, secret: str, action: str, scope: str
    ) -> tuple[Principal, dict[str, Any]]:
        """Who made the link, checked as of now, and what it was made for."""
        dead = HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="this link does not work: it was used, has expired or never existed",
        )
        link = await links.consume(pool, secret, action)
        if link is None:
            raise dead
        try:
            principal = await principal_for(request, link[0])
        except HTTPException as exc:
            if exc.status_code == status.HTTP_401_UNAUTHORIZED:
                raise dead from exc
            raise
        if not principal.has_scope(scope):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"token '{principal.name}' is missing required scope '{scope}'",
            )
        return principal, link[1]

    @app.post(
        "/categories/{slug}/export-link",
        response_model=TransferLinkOut,
        tags=["Categories"],
        summary="Make an export link",
        description=(
            "Makes a temporary link that downloads the category's export without a token. It works "
            "once, for 10 minutes, and only while the token that made it does."
        ),
    )
    async def create_export_link(
        slug: Annotated[str, Path(description="Slug of the category.")],
        request: Request,
        pool: Annotated[asyncpg.Pool, Depends(get_pool)],
        principal: Annotated[Principal, Depends(require_scope("read"))],
    ):
        await find_exportable(pool, principal, slug)
        secret, expires = await links.create(pool, caller_hash(request), "export", {"slug": slug})
        return {"path": f"/transfers/{secret}", "method": "GET", "expires_at": expires}

    @app.post(
        "/categories/import-link",
        response_model=TransferLinkOut,
        tags=["Categories"],
        summary="Make an import link",
        description=(
            "Makes a temporary link that takes the .zip of an export with `PUT`, without a token, and "
            "imports it with these options. It works once, for 10 minutes, and only while the token "
            "that made it does."
        ),
    )
    async def create_import_link(
        body: ImportLinkIn,
        request: Request,
        pool: Annotated[asyncpg.Pool, Depends(get_pool)],
        creator: Annotated[str, Depends(created_by_name)],
        principal: Annotated[Principal, Depends(require_scope("write"))],
    ):
        if body.slug is not None:
            require_category_allowed(principal, body.slug)
        params = {**body.model_dump(), "creator": creator}
        secret, expires = await links.create(pool, caller_hash(request), "import", params)
        return {"path": f"/transfers/{secret}", "method": "PUT", "expires_at": expires}

    @app.get(
        "/transfers/{token}",
        response_class=Response,
        responses={200: {"content": {"application/zip": {}}, "description": "The .zip file."}},
        tags=["Categories"],
        summary="Download through a link",
        description="Downloads the export a link was made for. Needs no token: the link is the credential.",
    )
    async def download_through_link(
        token: Annotated[str, Path(description="Secret of the link.")],
        request: Request,
        pool: Annotated[asyncpg.Pool, Depends(get_pool)],
    ):
        principal, params = await use_link(request, pool, token, "export", "read")
        response = await export_category(params["slug"], pool, principal)
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.put(
        "/transfers/{token}",
        response_model=CategoryImportOut,
        openapi_extra=ZIP_BODY,
        tags=["Categories"],
        summary="Upload through a link",
        description=(
            "Imports the .zip sent as the request body, with the options the link was made with, and "
            "answers what was done. Needs no token: the link is the credential."
        ),
    )
    async def upload_through_link(
        token: Annotated[str, Path(description="Secret of the link.")],
        request: Request,
        pool: Annotated[asyncpg.Pool, Depends(get_pool)],
    ):
        principal, params = await use_link(request, pool, token, "import", "write")
        return await import_category(
            request, pool, params["creator"], principal, dry_run=params["dry_run"], slug=params["slug"], name=params["name"], existing=params["existing"]
        )

    # ---------------------------------------------------------------- documents: create/read/list

    @app.post(
        "/documents",
        status_code=status.HTTP_201_CREATED,
        response_model=DocumentOut,
        tags=["Documents"],
        summary="Create a document",
        description="Saves a new Markdown document in an existing category. Fails with 409 if the slug is taken.",
    )
    async def create_document(
        body: DocumentCreate,
        pool: Annotated[asyncpg.Pool, Depends(get_pool)],
        creator: Annotated[str, Depends(created_by_name)],
        principal: Annotated[Principal, Depends(require_scope("write"))],
    ):
        require_category_allowed(principal, body.category)

        category_row = await pool.fetchrow(
            "SELECT id, slug, archived_at FROM categories WHERE slug = $1", body.category
        )
        if category_row is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"category '{body.category}' does not exist - create it first with docs_create_category",
            )

        if category_row["archived_at"] is not None:
            refuse_archived(category_row["slug"])

        slug = body.slug or slugify(body.title)

        try:
            row = await pool.fetchrow(
                """
                INSERT INTO documents (category_id, slug, title, content, created_by, owner_user_id)
                VALUES ($1, $2, $3, $4, $5, $6)
                RETURNING id, category_id, slug, title, content, status, created_by, owner_user_id, created_at, updated_at
                """,
                category_row["id"],
                slug,
                body.title,
                body.content,
                creator,
                principal.user_id,
            )
        except asyncpg.UniqueViolationError as exc:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    f"a document with slug '{slug}' already exists in category '{body.category}' "
                    f"(GET /documents/{body.category}/{slug}) - use PATCH /documents/{{id}} (docs_update) to edit it"
                ),
            ) from exc

        return row_to_document_out({**dict(row), "category": category_row["slug"]})

    @app.get(
        "/documents/{document_id}/versions",
        response_model=list[DocumentVersionSummary] | list[DocumentVersionOut],
        tags=["Documents"],
        summary="List the versions of a document",
        description="Previous contents of a document, newest first. Versions cannot be restored through the API.",
    )
    async def get_document_versions(
        document_id: Annotated[UUID, Path(description="Id of the document.")],
        pool: Annotated[asyncpg.Pool, Depends(get_pool)],
        principal: Annotated[Principal, Depends(require_scope("read"))],
        view: Annotated[Literal["full", "summary"], Query(description="`summary` returns sizes instead of contents.")] = "full",
        version: Annotated[int | None, Query(ge=1, description="Return only this version number.")] = None,
    ):
        """`view=summary` omits `content` and adds `size_chars`; `version` returns only that
        version number (404 if the document has no such version).

        Registered BEFORE `GET /documents/{category}/{slug}` on purpose: both
        routes have 2 segments after `/documents/`, and this one must win over that
        (more generic) one so `/documents/<uuid>/versions` doesn't get interpreted as
        category='<uuid>', slug='versions'. Read-only -- no restore endpoint,
        see luisjdev-pendientes/ecosistema-cerebro, "document_versions with no
        way to read it"."""
        await require_document(pool, principal, document_id, write=False)

        body_column = "char_length(dv.content) AS size_chars" if view == "summary" else "dv.content"
        params: list[Any] = [document_id]
        version_filter = ""
        if version is not None:
            params.append(version)
            version_filter = "AND dv.version_number = $2"
        saved = version_condition(principal, params)
        if saved:
            version_filter += f" AND {saved}"
        sql = f"""
            SELECT dv.version_number, c.slug AS category, dv.title, {body_column}, dv.created_at
            FROM document_versions dv
            JOIN categories c ON c.id = dv.category_id
            JOIN documents d ON d.id = dv.document_id
            WHERE dv.document_id = $1 {version_filter}
            ORDER BY dv.version_number DESC
        """
        if view == "full":
            await require_response_size(pool, sql, params, "use view=summary and read one with `version`")
        rows = await pool.fetch(sql, *params)
        if version is not None and not rows:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail=f"this document has no version {version}"
            )
        return [dict(r) for r in rows]

    def shape_document(data: dict[str, Any], view: str, section: str | None) -> dict[str, Any]:
        """Applies `view=outline` / `section=` to an already authorized document."""
        content = data["content"]
        if section is not None:
            try:
                part = read_section(content, section)
            except (HeadingNotFoundError, AmbiguousHeadingError) as exc:
                missing = isinstance(exc, HeadingNotFoundError)
                headings = ", ".join(f"'{'#' * h.level} {h.title}'" for h in find_headings(content))
                moved = f" (the document moved to '{data['category']}/{data['slug']}')" if "redirected_from" in data else ""
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND if missing else status.HTTP_409_CONFLICT,
                    detail=(
                        f"heading '{section}' {'not found' if missing else 'appears more than once'} in the document"
                        f"{moved}. Available headings: {headings or 'none'}"
                    ),
                ) from exc
            return {**data, "content": part, "size_chars": len(content)}
        if view == "outline":
            preamble_chars, entries = outline(content)
            data = {k: v for k, v in data.items() if k != "content"}
            return {**data, "size_chars": len(content), "preamble_chars": preamble_chars, "outline": entries}
        return data

    # Order matters in the union: the narrower shapes first, `DocumentOut` would accept a section.
    @app.get(
        "/documents/{category}/{slug}",
        response_model=DocumentSectionOut | DocumentOutlineOut | DocumentOut,
        tags=["Documents"],
        summary="Get a document",
        description=(
            "Reads a document by category and slug, whole, as an outline or one section. An old "
            "route of a moved document still resolves and says so in `redirected_from`."
        ),
    )
    async def get_document(
        category: Annotated[str, Path(description="Slug of the category.")],
        slug: Annotated[str, Path(description="Slug of the document.")],
        pool: Annotated[asyncpg.Pool, Depends(get_pool)],
        principal: Annotated[Principal, Depends(require_scope("read"))],
        view: Annotated[Literal["full", "outline"], Query(description="`outline` returns the headings and their sizes instead of the content.")] = "full",
        section: Annotated[str | None, Query(max_length=MAX_HEADING_CHARS, description="Return only the section under this heading. Cannot be combined with `view=outline`.")] = None,
    ):
        """`view=outline` omits `content` and adds `size_chars`, `preamble_chars` and `outline`
        (`heading`, `level`, `size_chars` of each section). `section=<heading>` returns only that
        section in `content` (with `size_chars` of the whole document): 404 if there is no such
        heading, 409 if it is duplicated, both listing the available ones. The two are exclusive.

        Exact route: works the same for archived documents and for `hidden`
        categories (neither is filtered here, only in listings) -- but it DOES
        respect `principal.owner_filter` (a separate, additional gate from the
        category one): reading a document by its exact known path must not bypass
        ownership. If there's no direct match, falls back to `slug_redirects` --
        the real document at its current route ALWAYS wins over a redirect; the
        fallback only runs when the direct lookup already returned a 404 (see
        luisjdev-pendientes/ecosistema-cerebro) -- and a redirected document must
        ALSO pass the ownership check before being returned."""
        require_category_allowed(principal, category)
        if view == "outline" and section is not None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="pass either view=outline or section, not both"
            )

        direct_filters = ["c.slug = $1", "d.slug = $2"]
        direct_params: list[Any] = [category, slug]
        apply_read_filter(direct_filters, direct_params, principal)
        row = await pool.fetchrow(
            f"""
            SELECT d.id, d.slug, d.title, d.content, d.status, d.created_by, d.owner_user_id,
                   d.created_at, d.updated_at, c.slug AS category
            FROM documents d JOIN categories c ON c.id = d.category_id
            WHERE {' AND '.join(direct_filters)}
            """,
            *direct_params,
        )
        if row is not None:
            return shape_document(row_to_document_out(row), view, section)

        redirect_filters = ["r.old_category = $1", "r.old_slug = $2"]
        redirect_params: list[Any] = [category, slug]
        apply_read_filter(redirect_filters, redirect_params, principal)
        redirected = await pool.fetchrow(
            f"""
            SELECT d.id, d.slug, d.title, d.content, d.status, d.created_by, d.owner_user_id,
                   d.created_at, d.updated_at, c.slug AS category
            FROM slug_redirects r
            JOIN documents d ON d.id = r.document_id
            JOIN categories c ON c.id = d.category_id
            WHERE {' AND '.join(redirect_filters)}
            """,
            *redirect_params,
        )
        if redirected is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="document not found")
        require_category_allowed(principal, redirected["category"])
        document = row_to_document_out(
            {**dict(redirected), "redirected_from": {"category": category, "slug": slug}}
        )
        return shape_document(document, view, section)

    async def _query_documents(
        pool: asyncpg.Pool,
        principal: Principal,
        *,
        doc_status: str,
        category: str | None,
        q: str | None,
        limit: int,
        offset: int,
        view: str,
        include_archived: bool = False,
    ) -> list[dict[str, Any]]:
        """Shared between `GET /documents` (`doc_status='active'`) and
        `GET /documents/archived` (`doc_status='archived'`). Without `q`: listed by
        `updated_at desc`. With `q`: full-text (`add_search_filter` + `ts_rank`), ALWAYS
        parameterized - `q` travels as an asyncpg bind
        param, never interpolated into the SQL text (ecosistema-cerebro.md SS15).

        An explicit `category` is taken as-is (a `hidden` category is still
        reachable by knowing its exact slug in advance); without `category`, `hidden`
        categories are also excluded from the unfiltered listing ("browse everything").

        `principal.owner_filter`, when set, is applied as an ADDITIONAL filter on
        top of the category one above -- a separate "who owns this" gate, never a
        substitute for it.

        `view='summary'` swaps `content` for `size_chars` and `excerpt`; the excerpt
        is computed after paging, only for the returned rows."""
        filters: list[str] = ["d.status = $1"]
        params: list[Any] = [doc_status]

        if category is not None:
            params.append(category)
            filters.append(f"c.slug = ${len(params)}")
        else:
            filters.append("c.hidden = false")
            if not include_archived:
                filters.append("c.archived_at IS NULL")
            if principal.allowed_categories is not None:
                params.append(list(principal.allowed_categories))
                filters.append(f"c.slug = ANY(${len(params)}::text[])")

        apply_read_filter(filters, params, principal)

        if q:
            tsquery = await add_search_filter(pool, filters, params, q)
            select_score = f"ts_rank(d.search_vector, {tsquery}) AS score"
            order_clause = "ORDER BY score DESC, d.updated_at DESC"
        else:
            select_score = "NULL::real AS score"
            order_clause = "ORDER BY d.updated_at DESC"

        where_clause = " WHERE " + " AND ".join(filters)

        params.append(limit)
        limit_param = len(params)
        params.append(offset)
        offset_param = len(params)

        sql = f"""
            SELECT d.id, d.slug, d.title, d.content, d.status, d.created_by, d.owner_user_id,
                   d.created_at, d.updated_at, c.slug AS category, {select_score}
            FROM documents d JOIN categories c ON c.id = d.category_id
            {where_clause}
            {order_clause}
            LIMIT ${limit_param} OFFSET ${offset_param}
        """
        if view == "summary":
            if q:
                excerpt_expr = f"ts_headline({SEARCH_CONFIG}, content, {tsquery}, '{HEADLINE_OPTIONS}')"
            else:
                excerpt_expr = f"left(content, {EXCERPT_CHARS})"
            sql = f"""
                SELECT id, slug, title, status, created_by, owner_user_id, created_at, updated_at, category, score,
                       char_length(content) AS size_chars, {excerpt_expr} AS excerpt
                FROM ({sql}) AS page
                {order_clause.replace("d.", "")}
            """
        else:
            await require_response_size(pool, sql, params, "use view=summary or a smaller `limit`")
        rows = await pool.fetch(sql, *params, timeout=SEARCH_TIMEOUT_SECONDS if q else None)
        return [row_to_document_out(r) for r in rows]

    @app.get(
        "/documents",
        response_model=list[DocumentOut] | list[DocumentListSummary],
        tags=["Documents"],
        summary="List or search documents",
        description="Active documents, most recently updated first, or by relevance when `q` is given.",
    )
    async def list_documents(
        pool: Annotated[asyncpg.Pool, Depends(get_pool)],
        principal: Annotated[Principal, Depends(require_scope("read"))],
        category: Annotated[str | None, Query(description="Only this category (slug).")] = None,
        q: Annotated[str | None, Query(max_length=MAX_QUERY_CHARS, description="Text to search for. Accepts quotes, `-word` and `or`.")] = None,
        limit: Annotated[int, Query(ge=1, le=100, description="Maximum number of items to return.")] = 20,
        offset: Annotated[int, Query(ge=0, description="Number of items to skip, for pagination.")] = 0,
        view: Annotated[Literal["full", "summary"], Query(description="`summary` returns an excerpt and the size instead of the content.")] = "full",
        include_archived: Annotated[bool, Query(description="Also include archived categories. Naming one in `category` includes it anyway.")] = False,
    ):
        """`view=summary` omits `content` and adds `size_chars` and `excerpt` (the first
        characters, or fragments around the match when `q` is given).

        `q` ignores accents and Spanish plurals/inflections and takes quotes, `-word` and `or`.
        If no document has every word, those with at least half of them are returned (not when
        `q` uses an operator)."""
        require_searchable(q)
        if category is not None:
            require_category_allowed(principal, category)
        return await _query_documents(
            pool, principal, doc_status="active", category=category, q=q, limit=limit, offset=offset, view=view,
            include_archived=include_archived,
        )

    @app.get(
        "/documents/browse",
        response_model=DocumentBrowseResponse,
        tags=["Documents"],
        summary="Browse documents",
        description=(
            "Paginated and sortable list with a total, for tables. The search also matches parts of "
            "words."
        ),
    )
    async def browse_documents(
        pool: Annotated[asyncpg.Pool, Depends(get_pool)],
        principal: Annotated[Principal, Depends(require_scope("read"))],
        category: Annotated[str | None, Query(description="Only this category (slug).")] = None,
        q: Annotated[str | None, Query(max_length=MAX_QUERY_CHARS, description="Text to search for, including partial words.")] = None,
        status_: Annotated[Literal["active", "archived", "all"], Query(alias="status", description="Active, archived or both.")] = "active",
        sort: Annotated[Literal["updated_at", "created_at", "title", "category"], Query(description="Field to sort by.")] = "updated_at",
        order: Annotated[Literal["asc", "desc"], Query(description="Sort direction.")] = "desc",
        limit: Annotated[int, Query(ge=1, le=100, description="Maximum number of items to return.")] = 25,
        offset: Annotated[int, Query(ge=0, description="Number of items to skip, for pagination.")] = 0,
        include_archived: Annotated[bool, Query(description="Also include archived categories. Naming one in `category` includes it anyway.")] = False,
    ):
        """Paginated browse for the portal's table (active, archived or both, sortable, with
        a total). Same visibility rules as `GET /documents`: an explicit `category` is taken
        as-is, otherwise `hidden` categories are left out and `allowed_categories` applies;
        `owner_filter` stacks on top. `q` searches as in `GET /documents` and also matches
        fragments of words in the title or content (search as you type); when given, results
        are ordered by relevance.
        Only the portal consumes it, so it has no client/MCP/CLI mirror."""
        require_searchable(q)
        filters: list[str] = []
        params: list[Any] = []
        if status_ != "all":
            params.append(status_)
            filters.append(f"d.status = ${len(params)}")
        if category is not None:
            require_category_allowed(principal, category)
            params.append(category)
            filters.append(f"c.slug = ${len(params)}")
        else:
            filters.append("c.hidden = false")
            if not include_archived:
                filters.append("c.archived_at IS NULL")
            if principal.allowed_categories is not None:
                params.append(list(principal.allowed_categories))
                filters.append(f"c.slug = ANY(${len(params)}::text[])")
        apply_read_filter(filters, params, principal)

        select_score = "NULL::real AS score"
        # Column names come from the Literal above, never from the request text.
        sort_column = {"updated_at": "d.updated_at", "created_at": "d.created_at", "title": "lower(d.title)", "category": "c.slug"}[sort]
        order_clause = f"ORDER BY {sort_column} {order.upper()}, d.id"
        if q:
            start = len(filters)
            tsquery = await add_search_filter(pool, filters, params, q)
            words = " AND ".join(filters[start:])
            del filters[start:]
            # Full-text only finds whole words; here every typed fragment may also match
            # inside one (accent- and case-insensitive), in the title or the content.
            in_title, anywhere = add_fragment_match(params, q)
            filters.append(f"(({words}) OR ({anywhere}))")
            rank = f"ts_rank(d.search_vector, {tsquery})"
            select_score = f"GREATEST({rank}, CASE WHEN {in_title} THEN 0.1 ELSE 0.01 END)::real AS score"
            order_clause = "ORDER BY score DESC, d.updated_at DESC, d.id"
        where_clause = (" WHERE " + " AND ".join(filters)) if filters else ""

        total = await pool.fetchval(
            f"SELECT count(*) FROM documents d JOIN categories c ON c.id = d.category_id{where_clause}",
            *params,
            timeout=SEARCH_TIMEOUT_SECONDS,
        )
        params.append(limit)
        limit_param = len(params)
        params.append(offset)
        offset_param = len(params)
        rows = await pool.fetch(
            f"""
            SELECT d.id, d.slug, d.title, left(d.content, {EXCERPT_CHARS}) AS excerpt, d.status, d.created_by, d.owner_user_id,
                   d.created_at, d.updated_at, c.slug AS category, {select_score}
            FROM documents d JOIN categories c ON c.id = d.category_id
            {where_clause}
            {order_clause}
            LIMIT ${limit_param} OFFSET ${offset_param}
            """,
            *params,
            timeout=SEARCH_TIMEOUT_SECONDS,
        )
        return {"items": [dict(r) for r in rows], "total": total}

    @app.get(
        "/documents/archived",
        response_model=list[DocumentOut] | list[DocumentListSummary],
        tags=["Documents"],
        summary="List archived documents",
        description="Documents that were archived.",
    )
    async def list_archived_documents(
        pool: Annotated[asyncpg.Pool, Depends(get_pool)],
        principal: Annotated[Principal, Depends(require_scope("read"))],
        category: Annotated[str | None, Query(description="Only this category (slug).")] = None,
        limit: Annotated[int, Query(ge=1, le=100, description="Maximum number of items to return.")] = 20,
        offset: Annotated[int, Query(ge=0, description="Number of items to skip, for pagination.")] = 0,
        view: Annotated[Literal["full", "summary"], Query(description="`summary` returns an excerpt and the size instead of the content.")] = "full",
        include_archived: Annotated[bool, Query(description="Also include archived categories. Naming one in `category` includes it anyway.")] = False,
    ):
        """Dedicated listing of archived documents (never mixed with
        `GET /documents`) - see luisjdev-pendientes/ecosistema-cerebro, "Archiving".
        `view=summary` behaves as in `GET /documents`."""
        if category is not None:
            require_category_allowed(principal, category)
        return await _query_documents(
            pool, principal, doc_status="archived", category=category, q=None, limit=limit, offset=offset, view=view,
            include_archived=include_archived,
        )

    # ---------------------------------------------------------------- documents: write (versioned)

    @app.patch(
        "/documents/{document_id}",
        response_model=DocumentOut,
        tags=["Documents"],
        summary="Replace a document",
        description="Replaces title, content and category, keeping the previous content as a version.",
    )
    async def replace_document(
        document_id: Annotated[UUID, Path(description="Id of the document.")],
        body: DocumentReplace,
        pool: Annotated[asyncpg.Pool, Depends(get_pool)],
        principal: Annotated[Principal, Depends(require_scope("write"))],
    ):
        """Full replacement (includes moving categories). Mandatory transactionality
        (ecosistema-cerebro.md SS12): `SELECT ... FOR UPDATE` of the row,
        INSERT of the prior snapshot into `document_versions`, and the `UPDATE`, all in ONE
        single transaction - content is never read in a separate query without a lock."""
        async with pool.acquire() as conn:
            async with conn.transaction():
                old = await require_document(conn, principal, document_id, for_update=True)
                require_category_allowed(principal, body.category)
                # Full access inside a project does not extend to taking someone else's document
                # out of it.
                if body.category != old["category"] and not principal.owns(old["owner_user_id"]):
                    raise HTTPException(
                        status_code=status.HTTP_403_FORBIDDEN,
                        detail="you can edit this document in its project, but only its owner can move it",
                    )

                if old["category_archived_at"] is not None:
                    refuse_archived(old["category"])
                new_category = await conn.fetchrow(
                    "SELECT id, slug, archived_at FROM categories WHERE slug = $1", body.category
                )
                if new_category is None:
                    raise HTTPException(
                        status_code=status.HTTP_404_NOT_FOUND,
                        detail=f"category '{body.category}' does not exist - create it first with docs_create_category",
                    )

                if new_category["archived_at"] is not None:
                    refuse_archived(new_category["slug"])

                new_slug = body.slug or old["slug"]

                next_version = await conn.fetchval(
                    "SELECT COALESCE(MAX(version_number), 0) + 1 FROM document_versions WHERE document_id = $1",
                    document_id,
                )
                await conn.execute(
                    """
                    INSERT INTO document_versions (document_id, content, title, category_id, version_number)
                    VALUES ($1, $2, $3, $4, $5)
                    """,
                    document_id,
                    old["content"],
                    old["title"],
                    old["category_id"],
                    next_version,
                )

                try:
                    new_row = await conn.fetchrow(
                        """
                        UPDATE documents
                        SET title = $1, content = $2, category_id = $3, slug = $4, updated_at = now()
                        WHERE id = $5
                        RETURNING id, category_id, slug, title, content, status, created_by, owner_user_id, created_at, updated_at
                        """,
                        body.title,
                        body.content,
                        new_category["id"],
                        new_slug,
                        document_id,
                    )
                except asyncpg.UniqueViolationError as exc:
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail=f"a document with slug '{new_slug}' already exists in category '{body.category}'",
                    ) from exc

                # Slug redirect (luisjdev-pendientes/ecosistema-cerebro): if the
                # external route changed (slug and/or category), registers the OLD
                # coordinate -> this document_id, so GET /documents/{cat}/{slug} with the
                # old route keeps resolving (with a warning) instead of silently 404ing.
                if new_slug != old["slug"] or body.category != old["category"]:
                    redirect_params: list[Any] = [old["category"], old["slug"], document_id]
                    # A redirect that leads to someone else's document stays theirs.
                    target = ["d.id = slug_redirects.document_id"]
                    if principal.space_categories:
                        own: list[str] = []
                        apply_owner_filter(own, redirect_params, principal.owner_filter)
                        redirect_params.append(sorted(principal.space_categories))
                        target.append(
                            f"({own[0]} OR d.category_id IN "
                            f"(SELECT id FROM categories WHERE slug = ANY(${len(redirect_params)}::text[])))"
                        )
                    else:
                        apply_owner_filter(target, redirect_params, principal.owner_filter)
                    await conn.execute(
                        f"""
                        INSERT INTO slug_redirects (old_category, old_slug, document_id)
                        VALUES ($1, $2, $3)
                        ON CONFLICT (old_category, old_slug)
                        DO UPDATE SET document_id = EXCLUDED.document_id, created_at = now()
                        WHERE EXISTS (SELECT 1 FROM documents d WHERE {' AND '.join(target)})
                        """,
                        *redirect_params,
                    )

        return row_to_document_out({**dict(new_row), "category": new_category["slug"]})

    @app.patch(
        "/documents/{document_id}/section",
        response_model=DocumentOut,
        tags=["Documents"],
        summary="Edit one section",
        description="Changes only the section under a heading, keeping the previous content as a version.",
    )
    async def patch_document_section(
        document_id: Annotated[UUID, Path(description="Id of the document.")],
        body: SectionPatchIn,
        pool: Annotated[asyncpg.Pool, Depends(get_pool)],
        principal: Annotated[Principal, Depends(require_scope("write"))],
    ):
        """Partial patch by heading (ecosistema-cerebro.md SS12): section = from the
        heading to the next one at the same level or higher. Same mandatory
        transactionality as `replace_document` - `FOR UPDATE` + snapshot + UPDATE in one
        single transaction."""
        async with pool.acquire() as conn:
            async with conn.transaction():
                old = await require_document(conn, principal, document_id, for_update=True)
                if old["category_archived_at"] is not None:
                    refuse_archived(old["category"])

                try:
                    new_content = apply_section_patch(
                        old["content"],
                        heading=body.heading,
                        operation=body.operation,
                        body=body.body,
                        create_if_missing=body.create_if_missing,
                        new_heading_level=body.new_heading_level,
                    )
                except InvalidOperationError as exc:
                    raise HTTPException(
                        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                        detail=f"invalid operation '{exc}': must be one of {VALID_OPERATIONS}",
                    ) from exc
                except AmbiguousHeadingError as exc:
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail=f"heading '{exc}' is ambiguous (appears more than once) - cannot patch without a unique target",
                    ) from exc
                except HeadingNotFoundError as exc:
                    raise HTTPException(
                        status_code=status.HTTP_404_NOT_FOUND,
                        detail=f"heading '{exc}' not found - pass create_if_missing=true to create it",
                    ) from exc

                if len(new_content) > MAX_CONTENT_CHARS:
                    raise HTTPException(
                        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                        detail=f"the resulting document would have {len(new_content)} characters; "
                        f"the limit is {MAX_CONTENT_CHARS}",
                    )

                next_version = await conn.fetchval(
                    "SELECT COALESCE(MAX(version_number), 0) + 1 FROM document_versions WHERE document_id = $1",
                    document_id,
                )
                await conn.execute(
                    """
                    INSERT INTO document_versions (document_id, content, title, category_id, version_number)
                    VALUES ($1, $2, $3, $4, $5)
                    """,
                    document_id,
                    old["content"],
                    old["title"],
                    old["category_id"],
                    next_version,
                )
                new_row = await conn.fetchrow(
                    """
                    UPDATE documents SET content = $1, updated_at = now() WHERE id = $2
                    RETURNING id, category_id, slug, title, content, status, created_by, owner_user_id, created_at, updated_at
                    """,
                    new_content,
                    document_id,
                )

        return row_to_document_out({**dict(new_row), "category": old["category"]})

    async def _set_document_status(
        document_id: UUID, new_status: str, pool: asyncpg.Pool, principal: Principal
    ) -> dict[str, Any]:
        """Shared by `docs_archive`/`docs_unarchive`: changing `status` isn't a
        content edit, so -unlike replace_document/
        patch_document_section- it doesn't touch `document_versions`."""
        row = await require_document(pool, principal, document_id)
        if row["category_archived_at"] is not None:
            refuse_archived(row["category"])

        new_row = await pool.fetchrow(
            """
            UPDATE documents SET status = $1, updated_at = now() WHERE id = $2
            RETURNING id, category_id, slug, title, content, status, created_by, owner_user_id, created_at, updated_at
            """,
            new_status,
            document_id,
        )
        return row_to_document_out({**dict(new_row), "category": row["category"]})

    @app.post(
        "/documents/{document_id}/archive",
        response_model=DocumentOut,
        tags=["Documents"],
        summary="Archive a document",
        description="Takes the document out of listings and search. It can be brought back.",
    )
    async def archive_document(
        document_id: Annotated[UUID, Path(description="Id of the document.")],
        pool: Annotated[asyncpg.Pool, Depends(get_pool)],
        principal: Annotated[Principal, Depends(require_scope("write"))],
    ):
        return await _set_document_status(document_id, "archived", pool, principal)

    @app.post(
        "/documents/{document_id}/unarchive",
        response_model=DocumentOut,
        tags=["Documents"],
        summary="Unarchive a document",
        description="Brings an archived document back.",
    )
    async def unarchive_document(
        document_id: Annotated[UUID, Path(description="Id of the document.")],
        pool: Annotated[asyncpg.Pool, Depends(get_pool)],
        principal: Annotated[Principal, Depends(require_scope("write"))],
    ):
        return await _set_document_status(document_id, "active", pool, principal)

    @app.delete(
        "/documents/{document_id}",
        tags=["Documents"],
        summary="Delete a document",
        description="Permanently deletes a document and its version history.",
    )
    async def delete_document(
        document_id: Annotated[UUID, Path(description="Id of the document.")],
        pool: Annotated[asyncpg.Pool, Depends(get_pool)],
        principal: Annotated[Principal, Depends(require_scope("write"))],
    ):
        async with pool.acquire() as conn:
            async with conn.transaction():
                await require_document(conn, principal, document_id, for_update=True)
                await conn.execute("DELETE FROM documents WHERE id = $1", document_id)  # cascades to document_versions

        return {"id": str(document_id), "status": "deleted"}

    return app


app = create_app()
