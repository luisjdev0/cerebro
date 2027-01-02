# Estructura del repositorio {#repository-layout}

Un solo repositorio contiene todas las partes. Cada carpeta de `packages/` es un paquete independiente con sus propias dependencias, pruebas y, en los servicios, su `Dockerfile` y sus migraciones.

## Nivel superior {#folders}

| Ruta | Qué contiene |
|---|---|
| `packages/` | Los diez paquetes |
| `gateway/Caddyfile` | La tabla de rutas del único punto de entrada |
| `gateway/install/` | Scripts de instalación de la línea de comandos, servidos en `/install/` |
| `compose.yaml`, `.env.example` | El sistema completo y todos los ajustes |
| `skills/cerebro/` | La skill que enseña a un modelo a usar las herramientas MCP |
| `scripts/` | `generate_postman.py`, `lock_python.py`, `seed_demo.py`, `measure_responses.py` |
| `requirements-dev.txt`, `requirements-dev.lock` | Todos los paquetes para desarrollo local, y las dependencias fijadas de CI |
| `docs/` | Manuales y la colección de Postman |
| `.github/workflows/` | `tests.yml` y `release-cli.yml` |

## Paquetes y dependencias {#packages}

```mermaid
flowchart LR
    cli["cerebro-cli"] --> clients["cerebro-clients: SDK HTTP"]
    mcp["cerebro-mcp"] --> clients
    cli -.->|"Importador de Markdown"| memory
    clients --> memory["cerebro-memory"]
    clients --> docs["cerebro-docs"]
    clients --> flows["cerebro-flows"]
    clients --> planner["cerebro-planner"]
    clients --> hooks["cerebro-hooks"]
    clients --> calendar["cerebro-calendar"]
    clients --> auth["cerebro-auth"]
    portal["cerebro-portal: TypeScript"] --> memory & docs & flows & planner & auth
```

## Dónde está cada cosa en un servicio {#service-files}

Los seis servicios tienen la misma forma, bajo `packages/<package>/src/<module>/`.

| Archivo | Contenido |
|---|---|
| `main.py` | Arranca uvicorn |
| `api.py` | `create_app()`: modelos de petición y respuesta, cada ruta y sus reglas |
| `auth.py` | `get_principal`, `require_scope`, `require_admin` y la clase `Principal` |
| `config.py` | `Settings`, leídos del entorno |
| `db.py` | `create_pool` y `apply_migrations` (flows además `create_redis`) |
| `../../db/migrations/` | Archivos SQL numerados |

La lógica de cada módulo vive junto a ellos:

| Paquete | Archivos |
|---|---|
| `cerebro-memory` | `retrieval.py` (búsqueda híbrida), `context_engine.py`, `graph.py`, `embeddings.py`, `security.py`, `markdown_importer.py` |
| `cerebro-docs` | `sections.py` (edición por encabezado), `slugs.py` |
| `cerebro-flows` | `engine.py`, `schema.py` (modelo del YAML), `diagram.py` |
| `cerebro-planner` | Todas sus reglas están en `api.py` |
| `cerebro-hooks` | `scheduler.py`, `cron.py`, `execute.py`, `secretbox.py`; el ejecutor es `runner/runner.py` |
| `cerebro-calendar` | `items.py`, `recurrence.py`, `fetcher.py`, `ics.py`, `sync.py` |
| `cerebro-auth` | `passwords.py`, `oauth.py`, `account.py` |

## Qué puede hacer cada paquete {#boundaries}

| Paquete | Hace | No hace |
|---|---|---|
| `cerebro-memory` | Recuerdos, contextos, relaciones, búsqueda. Dueño de `cerebro_memory` | Escribir en otros esquemas |
| `cerebro-docs` | Documentos, categorías, versiones, redirecciones. Dueño de `cerebro_docs` | Escribir en otros esquemas |
| `cerebro-flows` | Valida y ejecuta flujos. Dueño de `cerebro_flows` y de los punteros de ejecución | Ejecutar las herramientas que menciona un paso: eso lo hace quien llama |
| `cerebro-planner` | Proyectos, etapas y tareas. Dueño de `cerebro_planner` | Leer otros módulos: guarda sus slugs como texto |
| `cerebro-hooks` | Webhooks y comandos programados. Dueño de `cerebro_hooks` | Ejecutar un comando él mismo: lo hace el ejecutor |
| `cerebro-calendar` | Calendarios, eventos, importaciones y enlaces `.ics`. Dueño de `cerebro_calendar` | Leer las tablas de otros módulos: llama a las funciones que publican |
| `cerebro-auth` | Usuarios, grupos, tokens, inicio de sesión, OAuth, respaldo. Dueño de `cerebro_auth` | Estar en el camino de las demás peticiones |
| `cerebro-clients` | Un método por endpoint y el reporte de errores | Validar o decidir algo |
| `cerebro-mcp` | Convierte llamadas de herramientas en llamadas del cliente y recorta las respuestas para un modelo | Tener lógica de negocio o manejar contraseñas |
| `cerebro-cli` | Comandos y menús interactivos | Tener lógica de negocio |
| `cerebro-portal` | El portal web y este sitio | Tocar la base de datos |

Los servicios no se importan entre sí. Algunas cosas pequeñas, como leer los encabezados de Markdown, se repiten a propósito en lugar de crear una biblioteca compartida.
