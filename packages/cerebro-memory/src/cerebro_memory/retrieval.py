"""Hybrid retrieval: vector (HNSW/cosine) + full-text (spanish), fused with RRF.

`reciprocal_rank_fusion` / `fuse_rankings` are pure functions (no I/O) so they are
unit-testable without a database - see tests/test_rrf.py. `hybrid_search` wires them
to Postgres.
"""

from __future__ import annotations

from typing import Any

import asyncpg

from cerebro_memory.embeddings import EmbeddingProvider

_COLUMNS = """
    m.id, m.context_id, c.slug AS context, m.type, m.title, m.content,
    m.importance, m.confidence, m.source, m.client_source, m.status, m.superseded_by,
    m.occurred_at, m.created_at, m.updated_at, m.expires_at
"""


# A short-term memory past its expiry is left out of current views, never deleted.
NOT_EXPIRED = "(m.expires_at IS NULL OR m.expires_at > now())"

# A context past its expiry counts as archived since that moment. Both on `contexts c`.
CONTEXT_ARCHIVED_AT = "coalesce(c.archived_at, CASE WHEN c.expires_at <= now() THEN c.expires_at END)"
CONTEXT_LIVE = "(c.archived_at IS NULL AND (c.expires_at IS NULL OR c.expires_at > now()))"

# Database time a search query may take; asyncpg cancels it on the server.
SEARCH_TIMEOUT_SECONDS = 10


class UnknownContextError(LookupError):
    """Raised when a `context` filter slug does not match any row in `contexts`."""


def reciprocal_rank_fusion(rankings: list[list[str]], k: int = 60) -> dict[str, float]:
    """Combine N ranked id lists (best result first) into one score per id.

    RRF score(id) = sum over rankings containing id of 1 / (k + rank), rank 1-based.
    Standard k=60 per Cormack et al. An id missing from a ranking simply contributes 0
    from it - it does not need to appear in every source to be scored.
    """
    scores: dict[str, float] = {}
    for ranking in rankings:
        for rank, item_id in enumerate(ranking, start=1):
            scores[item_id] = scores.get(item_id, 0.0) + 1.0 / (k + rank)
    return scores


def fuse_rankings(rankings: list[list[str]], k: int = 60, limit: int | None = None) -> list[str]:
    """Convenience wrapper: fuse and return ids sorted best-first."""
    scores = reciprocal_rank_fusion(rankings, k=k)
    ordered = sorted(scores, key=lambda item_id: scores[item_id], reverse=True)
    return ordered[:limit] if limit is not None else ordered


def _vector_literal(vec: list[float]) -> str:
    return "[" + ",".join(f"{v:.10f}" for v in vec) + "]"


def owned_memory_condition(owner_filter: dict[str, Any] | None, params: list[Any]) -> str | None:
    """SQL ownership gate on `memories m` joined to `contexts c` (appends its parameters to
    `params`), or None when unrestricted. `or_contexts` (see `Principal.read_filter`) adds the
    contexts shared with the caller."""
    if owner_filter is None:
        return None
    ids = owner_filter["user_id_in"] if "user_id_in" in owner_filter else [owner_filter["user_id"]]
    params.append(list(ids))
    condition = f"m.owner_user_id = ANY(${len(params)}::uuid[])"
    if owner_filter.get("or_contexts"):
        params.append(list(owner_filter["or_contexts"]))
        condition = f"({condition} OR c.slug = ANY(${len(params)}::text[]))"
    return condition


async def hybrid_search(
    pool: asyncpg.Pool,
    embedding_provider: EmbeddingProvider,
    *,
    query: str,
    context_slug: str | None = None,
    type_: str | None = None,
    limit: int = 5,
    include_superseded: bool = False,
    candidate_pool: int = 50,
    rrf_k: int = 60,
    allowed_contexts: list[str] | None = None,
    owner_filter: dict[str, Any] | None = None,
    include_expired: bool = False,
) -> list[dict[str, Any]]:
    """Run vector + full-text search under the given filters and fuse with RRF.

    Only `status='active'` rows are considered unless `include_superseded=True`, in
    which case `superseded` rows are included too. `archived` (soft-deleted) rows are
    never returned here.

    `allowed_contexts` (plan_v2.md SS9, token authorization): when `context_slug` is
    not given and `allowed_contexts` is not None, results are narrowed to that set of
    slugs -- the token-scoping equivalent of an explicit context filter, used when a
    restricted token searches without naming a context (`scope=all`, or the
    unfiltered preliminary retrieval inside the Context Engine). Ignored when
    `context_slug` is given (an explicit context always wins; callers are expected to
    have already checked it against `allowed_contexts` themselves and rejected it
    with 403 if not allowed - see `cerebro_memory.auth.Principal.context_allowed`).

    `owner_filter` (Change 3, "who owns this" - separate from and additional to the
    context/module gate above): `{"user_id": <uuid>}` narrows to rows whose
    `owner_user_id` equals that id, `{"user_id_in": [<uuid>, ...]}` narrows to rows
    whose `owner_user_id` is any of those ids, `None` applies no ownership filter at
    all - see `cerebro_memory.auth.Principal.owner_filter`.
    """
    statuses = ["active", "superseded"] if include_superseded else ["active"]

    async with pool.acquire() as conn:
        context_id = None
        if context_slug:
            context_id = await conn.fetchval("SELECT id FROM contexts WHERE slug = $1", context_slug)
            if context_id is None:
                raise UnknownContextError(context_slug)

        filters = ["m.status = ANY($1::text[])"]
        params: list[Any] = [statuses]
        if context_id is not None:
            params.append(context_id)
            filters.append(f"m.context_id = ${len(params)}")
        elif allowed_contexts is not None:
            params.append(list(allowed_contexts))
            filters.append(f"c.slug = ANY(${len(params)}::text[])")
        if context_id is None:  # an archived context is searched only when it is named
            filters.append(CONTEXT_LIVE)
        if not include_expired:
            filters.append(NOT_EXPIRED)
        if type_:
            params.append(type_)
            filters.append(f"m.type = ${len(params)}")
        owned = owned_memory_condition(owner_filter, params)
        if owned:
            filters.append(owned)
        where_clause = " AND ".join(filters)

        query_vector = await embedding_provider.embed_query(query)
        vec_literal = _vector_literal(query_vector)

        vec_sql = f"""
            SELECT {_COLUMNS}
            FROM memories m JOIN contexts c ON c.id = m.context_id
            WHERE {where_clause}
            ORDER BY m.embedding <=> ${len(params) + 1}::vector
            LIMIT ${len(params) + 2}
        """
        vector_rows = await conn.fetch(
            vec_sql, *params, vec_literal, candidate_pool, timeout=SEARCH_TIMEOUT_SECONDS
        )

        fts_sql = f"""
            SELECT {_COLUMNS}
            FROM memories m JOIN contexts c ON c.id = m.context_id
            WHERE {where_clause}
              AND to_tsvector('spanish', m.title || ' ' || m.content)
                  @@ plainto_tsquery('spanish', ${len(params) + 1})
            ORDER BY ts_rank(
                to_tsvector('spanish', m.title || ' ' || m.content),
                plainto_tsquery('spanish', ${len(params) + 1})
            ) DESC
            LIMIT ${len(params) + 2}
        """
        fts_rows = await conn.fetch(fts_sql, *params, query, candidate_pool, timeout=SEARCH_TIMEOUT_SECONDS)

    rows_by_id: dict[str, asyncpg.Record] = {str(r["id"]): r for r in vector_rows}
    for row in fts_rows:
        rows_by_id.setdefault(str(row["id"]), row)

    vector_ranking = [str(r["id"]) for r in vector_rows]
    fts_ranking = [str(r["id"]) for r in fts_rows]

    scores = reciprocal_rank_fusion([vector_ranking, fts_ranking], k=rrf_k)
    ordered_ids = sorted(rows_by_id, key=lambda i: scores.get(i, 0.0), reverse=True)[:limit]

    results = []
    for item_id in ordered_ids:
        row = dict(rows_by_id[item_id])
        row["score"] = scores.get(item_id, 0.0)
        results.append(row)
    return results
