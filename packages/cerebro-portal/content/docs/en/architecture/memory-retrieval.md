# Memory retrieval and the Context Engine {#memory-retrieval}

How `cerebro-memory` stores and finds memories. Code: `api.py`, `retrieval.py`, `context_engine.py`, `graph.py`, `embeddings.py`. Tables: [memory data model](/docs/architecture/data-memory).

## Embeddings {#embeddings}

`FastEmbedProvider` runs `paraphrase-multilingual-MiniLM-L12-v2` (384 dimensions) as ONNX on the CPU, in a thread so it does not block the server, with `SentenceTransformers` as fallback (`embeddings.py`). The Docker image downloads the model at build time and runs offline. Only the `content` is embedded, not the title. The dimension is fixed in the column type when the migrations run.

## Writing {#writing}

`POST /memories` checks the context permission, rejects text that looks like a credential with 422 (`find_credential_leak` in `security.py`: AWS keys, GitHub, `sk-` and Slack tokens, `password=`-style assignments, connection strings with a password), defaults the title to the first 80 characters and the importance to 0.5, computes the embedding and inserts. The content takes up to 20,000 characters and the title up to 500 (also on update); stored rows are returned whatever their size. `source` is set by the server to the caller's name; the `source` a client sends is kept in `client_source`. A search takes up to 2000 characters and 10 seconds per query (503).

A change of metadata is made in place. A change of **content** inserts a new row and marks the old one `superseded`, keeping the history. Only `active` memories can be changed (409). Deleting archives by default; a hard delete fails with 409 if other rows reference it.

## Hybrid search {#hybrid-search}

```mermaid
flowchart TB
    q["Query"] --> emb["Embed the query"]
    emb --> vec["Vector: ORDER BY cosine distance, 50 candidates"]
    q --> fts["Full text: spanish tsquery, ts_rank, 50 candidates"]
    vec --> rrf["Reciprocal rank fusion, k = 60"]
    fts --> rrf
    rrf --> top["First limit results"]
```

`hybrid_search` runs both rankings with the same filters in the `WHERE`: status (`active`, plus `superseded` on request), type, context or allowed contexts, and the owner filter, so hidden rows never compete. The scores combine as `sum(1 / (60 + rank))`: a memory near the top of both lists beats one that leads only one. The full-text part uses the `spanish` configuration; other languages are still served by the multilingual vector part.

## The Context Engine {#context-engine}

With `scope=auto` (the default, and no explicit context), `decide_scope` picks the context from the query.

```mermaid
flowchart TD
    q["Query"] --> pre["Preliminary search, 20 candidates"]
    pre --> score["Score each context"]
    score --> any{"Any score above 0?"}
    any -->|"no"| none["Mode auto, no context, no results"]
    any -->|"yes"| clear{"Top share at least 0.45 and margin at least 0.25?"}
    clear -->|"yes"| auto["Mode auto: search that context"]
    clear -->|"no"| res{"Ambiguity resolver answers?"}
    res -->|"yes"| auto
    res -->|"no"| amb["Mode ambiguous: 2 to 4 candidates, 3 memories each"]
```

For each context, `score_contexts` adds three signals.

| Signal | Value |
|---|---|
| Search evidence | Sum of the fusion scores of its memories in the preliminary search |
| Learned terms | `0.008` times the weight of each query term learned for it |
| Name match | `0.12`, once, if a token of its slug or name is in the query |

The score of a context divided by the total gives its share. The thresholds are settings (`CONTEXT_ENGINE_*`). Query tokens come from `normalize_tokens`: lowercase, no accents, Spanish stop words and words of two letters removed.

In the ambiguous case `results` is deliberately empty and the caller gets `results_by_candidate` to choose. An optional local resolver (`OllamaResolver`, off by default, 2 s timeout) may decide first.

## Learning {#learning}

Every decision with a signal is stored in `disambiguation_log`, `auto` as already resolved and `ambiguous` as pending. `POST /disambiguations/{id}/resolve` (the MCP server calls it by itself on the next search that names a context) locks the row, records the choice and adds `+1.0` to the weight of each query term for the chosen context in `context_preferences`, per owner. A second resolution is 409.

## Related memories and timeline {#graph}

Memories are linked with `memory_edges`. `get_related` returns one hop in both directions, plus the virtual `supersedes` chain. With `expand=true`, the search adds `related` from the top 3 results, at most 5, without mixing them into `results`; a neighbor from another context appears only through an explicit edge, and never outside what the caller may read. `GET /timeline` lists active `episodic` and `decision` memories by `occurred_at`, or creation date, newest first.
