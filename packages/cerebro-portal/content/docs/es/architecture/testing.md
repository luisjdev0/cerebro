# Pruebas e integración continua {#tests-and-continuous-integration}

Cómo ejecutar las pruebas del proyecto.

## Paquetes de Python {#python-packages}

Levanta PostgreSQL y Redis y ejecuta la suite de un paquete:

```bash
docker compose up -d
cd packages/<package>
pip install -e ".[dev]"
pytest
```

Las pruebas de integración crean y borran una base de datos llamada `cerebro_test`, nunca tus datos. Sin PostgreSQL o Redis se omiten, así que revisa el resumen. Instala en el mismo entorno los paquetes de los que depende la suite.

## Portal {#portal}

```bash
cd packages/cerebro-portal
pnpm install
pnpm typecheck
pnpm test
pnpm build
```

## Integración continua {#continuous-integration}

GitHub Actions se ejecuta en cada pull request y en las ramas principal y de versión.

```diagram
Trabajo de Python :: PostgreSQL 17 y Redis | Colección de Postman al día | La suite de cada paquete
Trabajo del portal :: Revisión de tipos | Pruebas | Compilación
```

Además del comportamiento, las pruebas mantienen las cosas en sintonía: las páginas en español con las de inglés, los textos en español de la referencia con las API, y el resto del repositorio en inglés.
