# Search evaluation results

33 documents, 62 queries (50 with an answer, 12 that should return nothing). Reproduce with
`run.sh --options`.

## One change at a time, against the original search

The original search is `to_tsquery` with the `simple` configuration: every word must appear
exactly as written.

| strategy | hit@1 | hit@5 | MRR | false positives | other docs returned |
|---|---|---|---|---|---|
| baseline (simple, AND) | 0.38 | 0.38 | 0.380 | 0/12 | 0.0 |
| a1 OR fallback when AND finds nothing | 0.76 | 0.78 | 0.776 | 8/12 | 3.5 |
| a2 OR fallback, stopwords dropped | 0.80 | 0.82 | 0.810 | 2/12 | 0.8 |
| a3 a2 + at least half of the words | 0.72 | 0.74 | 0.730 | 0/12 | 0.2 |
| a4 a3 + rank by words matched | 0.72 | 0.74 | 0.730 | 0/12 | 0.2 |
| b unaccent | 0.54 | 0.56 | 0.550 | 0/12 | 0.0 |
| c1 title weighting | 0.38 | 0.38 | 0.380 | 0/12 | 0.0 |
| c2 pg_trgm word similarity as fallback | 0.76 | 0.78 | 0.770 | 1/12 | 0.0 |
| c3 Spanish stemming | 0.60 | 0.62 | 0.610 | 0/12 | 0.0 |
| c4 unaccent + Spanish stemming | 0.74 | 0.76 | 0.750 | 0/12 | 0.0 |

## Combinations

| strategy | hit@1 | hit@5 | MRR | false positives | other docs returned |
|---|---|---|---|---|---|
| d1 a4 + unaccent | 0.78 | 0.80 | 0.790 | 0/12 | 0.1 |
| d2 d1 + stemming | 0.92 | 0.94 | 0.930 | 0/12 | 0.1 |
| **d3 d2 without ranking by words matched (adopted)** | 0.92 | 0.94 | 0.930 | 0/12 | 0.1 |
| d4 d3 + title weighting | 0.94 | 0.94 | 0.940 | 0/12 | 0.1 |
| d5 d3 + prefix matching in the fallback | 0.94 | 0.96 | 0.950 | 0/12 | 0.1 |
| d6 d3, a third of the words instead of half | 0.94 | 0.96 | 0.950 | 5/12 | 0.3 |
| d7 d3, any word | 0.94 | 0.96 | 0.950 | 5/12 | 0.7 |

## hit@5 by kind of query (`none`: number of false positives)

| strategy | exact | natural | accents | plural | partial | none |
|---|---|---|---|---|---|---|
| baseline | 1.00 | 0.00 | 0.00 | 0.33 | 0.75 | 0 |
| a1 | 1.00 | 0.79 | 0.78 | 0.56 | 0.75 | 8 |
| a2 | 1.00 | 0.93 | 0.78 | 0.56 | 0.75 | 2 |
| b | 1.00 | 0.00 | 1.00 | 0.33 | 0.75 | 0 |
| c2 | 1.00 | 0.29 | 1.00 | 0.89 | 1.00 | 1 |
| c4 | 1.00 | 0.21 | 1.00 | 1.00 | 0.88 | 0 |
| **d3 (adopted)** | 1.00 | 0.86 | 1.00 | 1.00 | 0.88 | 0 |

## Decisions

Adopted:

- **unaccent and Spanish stemming** (migration `004_search.sql`). Each fixes a whole category
  (accents, plurals) without adding noise; together with stemming's stopword removal they are
  what makes the fallback precise.
- **Fallback to partial matches**, only when nothing has every word. It is what makes
  natural-language questions work (0.21 to 0.86). Requiring half of the meaningful words is what
  keeps false positives at zero: anything looser returned something for 5 of the 12.

Not adopted:

- **pg_trgm**: the only option that solves every partial identifier, but weak on questions, one
  false positive, a second extension and another index to keep.
- **Title weighting** and **prefix matching**: one query better each out of 50. Not enough
  evidence; worth measuring again with real queries.
- **Ranking by number of words matched**: no difference here.
- **Embeddings**: out of scope.

## Still missed by the adopted search

- A question in English whose answer is a document in Spanish (needs meaning, not words).
- A verb form whose stem differs from the one in the document (the infinitive "to bake" against
  its imperative).
- The number alone of a code such as `INV-2041`: Postgres indexes it as `-2041`.

## How much to trust this

The corpus and the queries were written by the same model that then chose the search, and they
are small. The queries were written before any result was seen, but the ordering of options
matters more than the absolute numbers. Two things should be checked as a real repository grows:
half of the words may let more noise through with hundreds of long documents, and ranking
(untested at that size) may then make title weighting worth it.

English words go through the Spanish stemmer too. Regular plurals still match, other English
inflections may not.
