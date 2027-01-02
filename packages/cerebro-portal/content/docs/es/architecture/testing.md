# Pruebas e integración continua {#testing}

## Paquetes de Python {#python}

```bash
docker compose up -d
pip install -r requirements-dev.txt
cd packages/<package>
pytest
```

Ejecuta la instalación desde la raíz del repositorio: toma todos los paquetes juntos. Dependen unos de otros por nombre y no están publicados en PyPI, así que instalar uno solo descargaría lo que haya publicado allí. Las pruebas de integración usan una base llamada `cerebro_test`, nunca tus datos, y se omiten cuando no se puede alcanzar PostgreSQL o Redis, así que lee el resumen.

## Por qué un gancho de configuración {#isolation}

`api.py` crea la aplicación al importarse, lo que lee los ajustes mientras pytest todavía está recolectando. Por eso `tests/conftest.py` prepara la base en `pytest_configure` y no en un fixture: borra y crea `cerebro_test` y define `DATABASE_URL` antes de que se importe cualquier módulo de pruebas. Flows además apunta Redis a la base 15 y la vacía, y aplica las migraciones de `cerebro_auth`.

```mermaid
flowchart TB
    a["pytest_configure"] --> b["borra y crea cerebro_test"]
    b --> c["reemplaza DATABASE_URL y REDIS_URL"]
    c --> d["importa las pruebas y la app"]
    d --> e["ejecuta"]
```

## Pruebas que mantienen todo alineado {#consistency}

| Prueba | Falla cuando |
|---|---|
| `test_data_model_docs.py` | Una tabla o columna de las migraciones difiere de las páginas del [modelo de datos](/docs/architecture/data-model) |
| `test_api_reference_translations.py` | A un endpoint, parámetro o campo le falta su texto en español |
| `test_repo_english.py`, `test_english_only.py` | Aparece español donde se exige inglés |
| `docs.test.ts` | Los dos idiomas de este sitio difieren, o hay un enlace roto |
| `version.test.ts` | La versión del portal difiere de la del changelog |
| `generate_postman.py --check` | La colección de Postman está desactualizada |

## Portal {#portal}

```bash
cd packages/cerebro-portal
pnpm install
pnpm typecheck
pnpm test
pnpm build
```

## Integración continua {#ci}

`.github/workflows/tests.yml` corre en cada pull request y en los push a la rama principal y a las de versión. El trabajo de Python levanta PostgreSQL 17 con pgvector y Redis, instala `pg_dump` 17 para la prueba de respaldo, revisa la colección de Postman y ejecuta las suites una tras otra, porque comparten el nombre de la base. El trabajo del portal revisa tipos, prueba y compila.
