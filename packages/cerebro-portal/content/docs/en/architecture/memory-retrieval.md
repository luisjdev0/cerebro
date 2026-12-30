# Memory retrieval

How a search finds memories, and how it picks a context when none is given.

## Hybrid search {#hybrid-search}

```diagram
Query :: text
↓
Two searches :: Vector; cosine distance, HNSW | Full text; PostgreSQL, Spanish
↓ reciprocal rank fusion
Result :: One ranked list
```

Each search returns up to 50 candidates, and a memory scores `1 / (60 + position)` in each list where it appears. Only active memories take part, unless the old versions are asked for. The permissions of the caller are part of both queries.

The embeddings are computed inside the service, on the CPU, with a multilingual model (`paraphrase-multilingual-MiniLM-L12-v2`, 384 dimensions). No text leaves your server for this. `EMBEDDING_MODEL` and `EMBEDDING_DIMENSION` select another one; the size of the column is set when the database is created, so changing it later needs a migration of your own.

## Context engine {#context-engine}

It runs when the search names no context. It uses rules, not a language model.

```diagram
Preliminary search :: 20 best memories, any context
↓
Score per context :: Sum of their scores | Named in the query | Learned weights
↓
One clearly ahead? :: Yes; search inside it | No; return 2 to 4 candidates with examples
```

A context wins when it has at least 45% of the total score and leads the second one by at least 25 points. Otherwise the caller chooses, and that choice adds weight to the words of the query for that context, for whoever made it. The thresholds are settings of the service.

Optionally, a local model served by Ollama can break ties (`CONTEXT_ENGINE_RESOLVER=ollama`). It is off by default.
