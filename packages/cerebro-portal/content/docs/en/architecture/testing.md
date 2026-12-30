# Tests and continuous integration

How to run the tests of the project.

## Python packages

Start PostgreSQL and Redis, then run the suite of a package:

```bash
docker compose up -d
cd packages/<package>
pip install -e ".[dev]"
pytest
```

The integration tests create and drop a database called `cerebro_test`, never your data. Without PostgreSQL or Redis they are skipped, so check the summary. Install the packages a suite depends on in the same environment.

## Portal

```bash
cd packages/cerebro-portal
pnpm install
pnpm typecheck
pnpm test
pnpm build
```

## Continuous integration

GitHub Actions runs on each pull request, and on the main and release branches.

```diagram
Python job :: PostgreSQL 17 and Redis | Postman collection up to date | The suite of every package
Portal job :: Type check | Tests | Build
```

Besides behavior, the tests keep things in step: the Spanish pages with the English ones, the Spanish texts of the API reference with the APIs, and the rest of the repository in English.
