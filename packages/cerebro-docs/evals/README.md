# Search evaluation — cerebro-docs

Measures `GET /documents?q=` (what `docs_search` calls) so that changes to search are decided by
numbers. Much smaller than the one in cerebro-memory, on purpose. Results: [RESULTS.md](RESULTS.md).

```bash
packages/cerebro-docs/evals/run.sh             # the product's search
packages/cerebro-docs/evals/run.sh --options   # plus every alternative strategy
packages/cerebro-docs/evals/run.sh --misses    # plus the queries it gets wrong
```

It needs only Docker: it starts a throwaway Postgres (the image in `compose.yaml`) with no
published port, runs the evaluation in a Python container and removes both. It is not part of
`pytest`.

| File | What it holds |
|---|---|
| `corpus.yaml` | 33 invented documents, mostly Spanish plus some English, no real data |
| `queries.yaml` | 62 queries with the documents that answer them: `exact` terms, `natural` questions, missing `accents`, `plural`/singular, `partial` identifiers, and `none` (nothing should come back) |
| `run.py` | Seeds the corpus through the API into a scratch database and scores it |

The Spanish in the two YAML files is the data under test.

## Metrics

- **hit@1 / hit@5**: share of queries with an answer whose first / first five results include it.
- **MRR**: mean of 1/rank of the first right result (0 past the tenth).
- **false positives**: `none` queries that returned anything.
- **other docs returned**: average of unexpected documents alongside the right one (noise).

The strategies of `--options` are computed on the fly in SQL over the same rows, so the original
behaviour (`baseline`) stays comparable after the product changes. The one marked `adopted` must
score the same as the product table; if it does not, one of the two has drifted.

## Adding a case

Add the query to `queries.yaml` before looking at what search returns for it. A real query that
failed is worth more than an invented one: rewrite it with invented names first.
