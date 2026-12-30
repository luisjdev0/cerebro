# Testing

How to run the tests of the project.

## Python packages

Start PostgreSQL and Redis, then run the suite of a package:

```bash
docker compose up -d
cd packages/<package>
pip install -e ".[dev]"
pytest
```

The integration tests create and drop a database called `cerebro_test`, never your data. Without PostgreSQL or Redis they are skipped, so check the summary.

## Portal

```bash
cd packages/cerebro-portal
pnpm install
pnpm typecheck
pnpm test
pnpm build
```

## Continuous integration

GitHub Actions runs every suite against PostgreSQL 17 with pgvector and Redis on each pull request. It also checks that the Postman collection matches the APIs.
