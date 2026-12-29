"""Search evaluation for cerebro-docs: seeds `corpus.yaml` through the API into a scratch
database and scores `GET /documents?q=` on `queries.yaml`. Use `run.sh`; see README.md.

`--options` also scores alternative search strategies, computed on the fly in SQL over the
same rows (no indexes: fine for a few dozen documents), so each one can be compared
against the original behaviour whatever the product does today.
"""

from __future__ import annotations

import argparse
import asyncio
import os
from dataclasses import dataclass, replace
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import asyncpg
import yaml

HERE = Path(__file__).resolve().parent
DATABASE = "cerebro_docs_eval"
TOKEN = "eval-root-token"
DEPTH = 10  # MRR looks this far down


@dataclass(frozen=True)
class Strategy:
    """AND query first; the other fields say what happens to the index and what is
    tried when the AND query returns nothing (`fallback`)."""

    config: str = "simple"
    weighted: bool = False  # title above content
    fallback: str | None = None  # "or" | "trgm"
    stopwords: bool = False  # drop Spanish/English stopwords from the OR terms
    min_share: float = 0.0  # share of the OR terms a document must match
    min_terms: int = 1  # and never fewer than this many
    coverage: bool = False  # rank by number of terms matched before ts_rank
    prefix: bool = False  # OR terms match as prefixes


BASE = Strategy()
OR = replace(BASE, fallback="or")
OR_STOP = replace(OR, stopwords=True)
PICK = replace(OR_STOP, config="eval_unaccent", min_share=0.5, coverage=True)
ADOPTED = replace(PICK, config="eval_stem", coverage=False)  # what the product does

OPTIONS: dict[str, Strategy] = {
    "baseline (simple, AND)": BASE,
    # one at a time
    "a1 OR fallback": OR,
    "a2 OR fallback, no stopwords": OR_STOP,
    "a3 a2 + half of the terms": replace(OR_STOP, min_share=0.5),
    "a4 a3 + rank by coverage": replace(OR_STOP, min_share=0.5, coverage=True),
    "b  unaccent": replace(BASE, config="eval_unaccent"),
    "c1 title weighting": replace(BASE, weighted=True),
    "c2 pg_trgm fallback": replace(BASE, fallback="trgm"),
    "c3 spanish stemming": replace(BASE, config="spanish"),
    "c4 unaccent + spanish stemming": replace(BASE, config="eval_stem"),
    # combinations
    "d1 a4 + b": PICK,
    "d2 d1 + stemming": replace(PICK, config="eval_stem"),
    "d3 d2, no coverage rank (adopted)": ADOPTED,
    "d4 d3 + title weighting": replace(ADOPTED, weighted=True),
    "d5 d3 + prefix terms": replace(ADOPTED, prefix=True),
    "d6 d3, a third of the terms": replace(ADOPTED, min_share=0.34),
    "d7 d3, any term": replace(ADOPTED, min_share=0.0),
}

SETUP = """
CREATE EXTENSION IF NOT EXISTS unaccent WITH SCHEMA public;
CREATE EXTENSION IF NOT EXISTS pg_trgm WITH SCHEMA public;
CREATE TEXT SEARCH CONFIGURATION public.eval_unaccent (COPY = pg_catalog.simple);
ALTER TEXT SEARCH CONFIGURATION public.eval_unaccent
    ALTER MAPPING FOR asciiword, asciihword, hword_asciipart, word, hword, hword_part WITH public.unaccent, simple;
CREATE TEXT SEARCH CONFIGURATION public.eval_stem (COPY = pg_catalog.simple);
ALTER TEXT SEARCH CONFIGURATION public.eval_stem
    ALTER MAPPING FOR asciiword, asciihword, hword_asciipart, word, hword, hword_part
    WITH public.unaccent, spanish_stem;
"""

# The words of the query, each with its tsquery; stopwords are optionally dropped.
TERMS = r"""
SELECT DISTINCT plainto_tsquery($2::regconfig, w)::text AS term
FROM regexp_split_to_table($1, '[\s,;:!?()"\u00BF\u00A1]+') AS raw, trim(BOTH '.-''' FROM raw) AS w
WHERE numnode(plainto_tsquery($2::regconfig, w)) > 0
  AND NOT ($3 AND (ts_lexize('spanish_stem', lower(w)) = '{}'
                   OR ts_lexize('spanish_stem', lower(public.unaccent(w))) = '{}'
                   OR ts_lexize('english_stem', lower(w)) = '{}'))
"""


async def run_strategy(conn: asyncpg.Connection, s: Strategy, q: str) -> list[str]:
    cfg = f"'{s.config}'::regconfig"
    vector = (
        f"setweight(to_tsvector({cfg}, title), 'A') || setweight(to_tsvector({cfg}, content), 'B')"
        if s.weighted
        else f"to_tsvector({cfg}, title || ' ' || content)"
    )
    docs = f"(SELECT slug, title, content, updated_at, {vector} AS v FROM cerebro_docs.documents) d"
    rows = await conn.fetch(
        f"SELECT slug FROM {docs}, websearch_to_tsquery({cfg}, $1) t WHERE v @@ t "
        f"ORDER BY ts_rank(v, t) DESC, updated_at DESC LIMIT {DEPTH}",
        q,
    )
    if rows or s.fallback is None:
        return [r["slug"] for r in rows]
    if s.fallback == "trgm":
        rows = await conn.fetch(
            f"SELECT slug FROM (SELECT slug, updated_at, public.word_similarity(lower(public.unaccent($1)), "
            f"lower(public.unaccent(title || ' ' || content))) AS sim FROM cerebro_docs.documents) d "
            f"WHERE sim >= 0.6 ORDER BY sim DESC, updated_at DESC LIMIT {DEPTH}",
            q,
        )
        return [r["slug"] for r in rows]

    # Operators (quotes, -word, or) mean the caller wants exactly that: no fallback.
    if '"' in q or any(w.startswith("-") or w.lower() == "or" for w in q.split()):
        return []
    terms = [r["term"] for r in await conn.fetch(TERMS, q, s.config, s.stopwords)]
    if s.prefix:  # 'abc' & 'de' -> 'abc':* & 'de':*
        terms = [t.replace("' ", "':* ") + ":*" for t in terms]
    if not terms:
        return []
    needed = max(min(s.min_terms, len(terms)), int(len(terms) * s.min_share + 0.5))
    any_term = " | ".join(f"({t})" for t in terms)
    order = "hits DESC, " if s.coverage else ""
    rows = await conn.fetch(
        f"SELECT slug FROM (SELECT slug, v, updated_at, (SELECT count(*) FROM unnest($1::text[]) x WHERE v @@ x::tsquery) AS hits "
        f"FROM {docs}) d WHERE hits >= $2 ORDER BY {order}ts_rank(v, $3::text::tsquery) DESC, updated_at DESC LIMIT {DEPTH}",
        terms,
        needed,
        any_term,
    )
    return [r["slug"] for r in rows]


def score(queries: list[dict], results: list[list[str]]) -> dict[str, dict[str, float]]:
    """Per kind and overall: hit@1, hit@5, MRR over queries with an answer; false positives
    (queries that should return nothing and did not) over the others."""
    groups: dict[str, list[tuple[list[str], list[str]]]] = {}
    for query, found in zip(queries, results):
        for kind in (query["kind"], "all"):
            groups.setdefault(kind, []).append((query["expect"], found))
    out = {}
    for kind, rows in groups.items():
        positive = [(e, f) for e, f in rows if e]
        ranks = [next((i + 1 for i, slug in enumerate(f) if slug in e), 0) for e, f in positive]
        n = len(ranks) or 1
        out[kind] = {
            "n": len(rows),
            "hit@1": sum(r == 1 for r in ranks) / n,
            "hit@5": sum(0 < r <= 5 for r in ranks) / n,
            "mrr": sum(1 / r for r in ranks if r) / n,
            "fp": sum(bool(f) for e, f in rows if not e),
            "negatives": len(rows) - len(positive),
            "extra": sum(len([s for s in f if s not in e]) for e, f in positive) / n,
        }
    return out


def line(label: str, m: dict[str, float]) -> str:
    fp = f"{m['fp']}/{m['negatives']}" if m["negatives"] else "-"
    if m["n"] == m["negatives"]:
        return f"| {label} | - | - | - | {fp} | - |"
    return f"| {label} | {m['hit@1']:.2f} | {m['hit@5']:.2f} | {m['mrr']:.3f} | {fp} | {m['extra']:.1f} |"


HEADER = "| {} | hit@1 | hit@5 | MRR | false positives | other docs returned |\n|---|---|---|---|---|---|"


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--options", action="store_true", help="also compare alternative strategies")
    parser.add_argument("--misses", action="store_true", help="list the queries the product gets wrong")
    args = parser.parse_args()

    corpus = yaml.safe_load((HERE / "corpus.yaml").read_text(encoding="utf-8"))["documents"]
    queries = yaml.safe_load((HERE / "queries.yaml").read_text(encoding="utf-8"))["queries"]

    # Everything happens in a database of its own, dropped and recreated on each run.
    base = os.environ["DATABASE_URL"]
    dsn = urlunsplit(urlsplit(base)._replace(path=f"/{DATABASE}"))
    admin = await asyncpg.connect(base)
    await admin.execute(f"DROP DATABASE IF EXISTS {DATABASE} WITH (FORCE)")
    await admin.execute(f"CREATE DATABASE {DATABASE}")
    await admin.close()
    os.environ.update(DATABASE_URL=dsn, API_TOKEN=TOKEN)

    import httpx  # noqa: PLC0415 - imported after the environment is set

    from cerebro_docs.api import create_app  # noqa: PLC0415

    app = create_app()
    headers = {"Authorization": f"Bearer {TOKEN}"}
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://eval", headers=headers) as client:
            for slug in dict.fromkeys(d["category"] for d in corpus):
                (await client.post("/categories", json={"slug": slug, "name": slug})).raise_for_status()
            for doc in corpus:
                (await client.post("/documents", json=doc)).raise_for_status()

            found = []
            for query in queries:
                params = {"q": query["q"], "limit": DEPTH, "view": "summary"}
                response = await client.get("/documents", params=params)
                response.raise_for_status()
                found.append([d["slug"] for d in response.json()])

    metrics = score(queries, found)
    print(f"{len(corpus)} documents, {len(queries)} queries\n\nGET /documents?q=\n")
    print(HEADER.format("queries"))
    for kind, m in metrics.items():
        if kind != "all":
            print(line(f"{kind} ({m['n']})", m))
    print(line(f"**all** ({metrics['all']['n']})", metrics["all"]))

    if args.misses:
        print("\nmisses (not first, or a false positive):")
        for query, result in zip(queries, found):
            expect = query["expect"]
            if (not expect and result) or (expect and (not result or result[0] not in expect)):
                print(f"  [{query['kind']}] {query['q']!r} expected {expect} got {result[:4]}")

    if args.options:
        conn = await asyncpg.connect(dsn)
        await conn.execute(SETUP)
        print("\n" + HEADER.format("strategy"))
        kinds: dict[str, dict] = {}
        for name, strategy in OPTIONS.items():
            results = [await run_strategy(conn, strategy, query["q"]) for query in queries]
            kinds[name] = score(queries, results)
            print(line(name, kinds[name]["all"]))
        print("\nhit@5 by kind of query (false positives for `none`)\n")
        names = list(dict.fromkeys(q["kind"] for q in queries))
        print("| strategy | " + " | ".join(names) + " |\n|---" + "|---" * len(names) + "|")
        for name, m in kinds.items():
            cells = [f"{m[k]['fp']}" if k == "none" else f"{m[k]['hit@5']:.2f}" for k in names]
            print(f"| {name} | " + " | ".join(cells) + " |")
        await conn.close()


if __name__ == "__main__":
    asyncio.run(main())
