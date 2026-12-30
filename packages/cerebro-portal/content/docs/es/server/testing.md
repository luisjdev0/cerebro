# Pruebas {#testing}

Cómo ejecutar las pruebas del proyecto.

## Paquetes de Python {#python-packages}

Levanta PostgreSQL y Redis, y ejecuta la suite de un paquete:

```bash
docker compose up -d
cd packages/<package>
pip install -e ".[dev]"
pytest
```

Las pruebas de integración crean y eliminan una base de datos llamada `cerebro_test`, nunca tus datos. Sin PostgreSQL o Redis se omiten, así que revisa el resumen.

## Portal {#portal}

```bash
cd packages/cerebro-portal
pnpm install
pnpm typecheck
pnpm test
pnpm build
```

## Integración continua {#continuous-integration}

GitHub Actions ejecuta todas las suites contra PostgreSQL 17 con pgvector y Redis en cada pull request. También comprueba que la colección de Postman coincida con las API.
