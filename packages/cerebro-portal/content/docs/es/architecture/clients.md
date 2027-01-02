# Línea de comandos y clientes {#clients}

`cerebro-clients` es la biblioteca HTTP que comparten la línea de comandos y el servidor MCP. `cerebro-cli` es el comando `cerebro`.

## Los clientes {#library}

`BaseClient` (`base.py`) envuelve un cliente síncrono de `httpx`: agrega `Authorization` y `X-Agent-Name`, usa un tiempo de espera de 30 segundos, lanza `CerebroAPIError` o `CerebroConnectionError` y descarga a un archivo por partes. `MemoryClient`, `DocsClient`, `FlowsClient`, `PlannerClient`, `HooksClient` y `AuthClient` agregan un método por endpoint.

## Encontrar el servidor y el token {#configuration}

```mermaid
flowchart TD
    u["URL del servicio"] --> e{"¿Está CEREBRO_X_URL?"}
    e -->|"sí"| use["Se usa"]
    e -->|"no"| s{"¿Sesión guardada con URL?"}
    s -->|"sí"| gw["URL más /api/SERVICIO"]
    s -->|"no"| local["Puerto local por defecto"]
```

El token es `CEREBRO_TOKEN` y, si no, el guardado. El nombre del agente es `CEREBRO_AGENT_NAME` y, si no, `cerebro-client`. Las variables antiguas `KNOWLEDGEOS_*` siguen funcionando para memory. Los puertos locales por defecto son los que publica `compose.yaml`: 8005 para memory, 8006 docs, 8007 flows, 8008 auth, 8009 planner, 8011 programaciones y 8012 calendario. Una descarga (`backup`) se escribe aparte y se renombra cuando está completa.

## Sesión guardada {#sign-in}

`cerebro login` primero valida el token o la contraseña y después escribe `~/.cerebro/config.json` (`token`, `kind`, `url`, `user`, `expires_at`), legible solo por su dueño donde el sistema lo permite. `cerebro logout` además cierra la sesión en el servidor si es una sesión.

## El árbol de comandos {#commands}

`main.py` arma un árbol de `argparse`: `memory`, `docs`, `flows`, `planner`, `hooks`, `calendar`, los comandos de acceso, `size`, `backup`, `restore` y `token`. Cada hoja define `func` con una función como `memory_commands.cmd_search(args, *, client=None)`; el cliente opcional es la forma en que las pruebas inyectan uno falso. Los errores van a la salida de error con estado 1.

## Modo interactivo {#interactive}

Cuando la entrada y la salida estándar son terminales, `interactive.py` recorre ese mismo parser: muestra menús para los subcomandos y pide los argumentos que faltan, ocultando los secretos. `--no-interactive` o `CEREBRO_NO_INTERACTIVE` lo apaga, así los scripts reciben un error en lugar de una pregunta. Un comando nuevo aparece en los menús con solo agregarlo al parser.

## Comandos locales {#local}

La línea de comandos además carga `.env.production` y luego `.env` del repositorio actual sin sobrescribir el entorno. `backup` descarga un `pg_dump` a través de `cerebro-auth` y funciona contra cualquier servidor. `restore` ejecuta `psql` con `docker compose exec`, así que necesita una copia del repositorio, corre en una sola transacción y espera una base vacía.

Los binarios publicados se construyen con PyInstaller. Los usuarios los instalan como se describe en [la línea de comandos](/docs/cli/install).
