# Tests and continuous integration {#testing}

## Python packages {#python}

```bash
docker compose up -d
pip install -r requirements-dev.txt
cd packages/<package>
pytest
```

Run the install from the repository root: it takes every package together. They depend on each other by name and are not published on PyPI, so installing one alone would fetch whatever is published there. Integration tests use a database called `cerebro_test`, never your data, and are skipped when PostgreSQL or Redis cannot be reached, so read the summary.

## Why a configure hook {#isolation}

`api.py` creates the application when it is imported, which reads the settings while pytest is still collecting. So `tests/conftest.py` prepares the database in `pytest_configure`, not in a fixture: it drops and creates `cerebro_test` and sets `DATABASE_URL` before any test module is imported. Flows also points Redis to database 15 and empties it, and applies the `cerebro_auth` migrations.

```mermaid
flowchart TB
    a["pytest_configure"] --> b["drop and create cerebro_test"]
    b --> c["override DATABASE_URL and REDIS_URL"]
    c --> d["import tests and the app"]
    d --> e["run"]
```

## Tests that keep things in step {#consistency}

| Test | Fails when |
|---|---|
| `test_data_model_docs.py` | A table or column of the migrations differs from the [data model](/docs/architecture/data-model) pages |
| `test_api_reference_translations.py` | An endpoint, parameter or field lacks its Spanish text |
| `test_repo_english.py`, `test_english_only.py` | Spanish appears where English is required |
| `docs.test.ts` | The two languages of this site differ, or a link is broken |
| `version.test.ts` | The portal version differs from the changelog |
| `generate_postman.py --check` | The Postman collection is stale |

## Portal {#portal}

```bash
cd packages/cerebro-portal
pnpm install
pnpm typecheck
pnpm test
pnpm build
```

## Continuous integration {#ci}

`.github/workflows/tests.yml` runs on each pull request and on pushes to the main and release branches. The Python job starts PostgreSQL 17 with pgvector and Redis, installs `pg_dump` 17 for the backup test, checks the Postman collection and runs the suites one after another, because they share the database name. The portal job type checks, tests and builds.
