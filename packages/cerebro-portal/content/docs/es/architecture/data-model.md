# Modelo de datos {#data-model}

Una instancia de PostgreSQL 17 con pgvector, una base de datos y un esquema por servicio; Redis para el paso actual de las ejecuciones de flujos. Esta página es el mapa; cada esquema tiene una página con todas sus tablas y columnas.

| Esquema | Dueño | Página |
|---|---|---|
| `cerebro_memory` | `cerebro-memory` | [Memoria](/docs/architecture/data-memory) |
| `cerebro_docs` | `cerebro-docs` | [Documentos](/docs/architecture/data-documents) |
| `cerebro_flows` | `cerebro-flows` | [Flujos](/docs/architecture/data-flows) |
| `cerebro_planner` | `cerebro-planner` | [Planificador](/docs/architecture/data-planner) |
| `cerebro_hooks` | `cerebro-hooks` | [Programaciones](/docs/architecture/data-hooks) |
| `cerebro_calendar` | `cerebro-calendar` | [Calendario](/docs/architecture/data-calendar) |
| `cerebro_auth` | `cerebro-auth` | [Identidad](/docs/architecture/data-access) |

## Entre esquemas {#across}

Ninguna clave foránea cruza esquemas. La propiedad es un `cerebro_auth.users.id` copiado en las filas de contenido y la comprueba la aplicación. Así cada esquema se migra por separado, y nada en la base impide que un id de dueño sobreviva a su usuario (los usuarios se desactivan, no se borran).

```mermaid
flowchart LR
  U["cerebro_auth.users.id"]
  subgraph memory["cerebro_memory"]
    m1["memories.owner_user_id"]
    m2["contexts.created_by_user_id"]
    m3["context_preferences.owner_user_id"]
    m4["disambiguation_log.owner_user_id"]
  end
  subgraph docs["cerebro_docs"]
    d1["documents.owner_user_id"]
    d2["categories.created_by_user_id"]
  end
  subgraph flows["cerebro_flows"]
    f1["flow_definitions.owner_user_id"]
    f2["flow_categories.created_by_user_id"]
  end
  subgraph planner["cerebro_planner"]
    p1["tasks.owner_user_id"]
    p2["projects.created_by_user_id"]
  end
  subgraph hooks["cerebro_hooks"]
    h1["hooks.created_by_user_id"]
    h2["scripts.created_by_user_id"]
  end
  subgraph calendar["cerebro_calendar"]
    c1["calendars.created_by_user_id"]
    c2["feeds.user_id"]
  end
  U -.-> m1 & m2 & m3 & m4
  U -.-> d1 & d2
  U -.-> f1 & f2
  U -.-> p1 & p2
  U -.-> h1 & h2
  U -.-> c1 & c2
```

También hay referencias por texto que cruzan esquemas: las listas `contexts`, `categories` y `projects` dentro de `group_scopes.module_scopes` y `api_tokens.module_scopes` son slugs, así que renombrar una categoría deja esas listas apuntando al slug anterior.

## Convenciones {#conventions}

- Las claves primarias son `uuid` con `gen_random_uuid()`, salvo `audit_log.id` (una secuencia) y claves naturales como los hashes de tokens.
- Las fechas son `timestamptz` y las fija la base con `now()`.
- Los estados son texto con `CHECK`, no tipos enum. `memories.status` no tiene `CHECK`.
- No hay triggers. La única columna generada es `documents.search_vector`.
- `asyncpg` no decodifica `jsonb`: el código llama a `json.loads` al leer uno.
- Cada servicio fija en su pool `search_path` con su esquema y `public`, así que su SQL nombra las tablas sin prefijo; la identidad se lee como `cerebro_auth.<tabla>`.

## Migraciones {#migrations}

Archivos `.sql` en `packages/<paquete>/db/migrations/`, ejecutados por `apply_migrations` en el `db.py` del servicio al arrancar (el lifespan de FastAPI), en orden de nombre, cada uno en una transacción y anotado en `schema_migrations` del esquema. `cerebro-memory` sustituye `{{EMBEDDING_DIM}}` por `EMBEDDING_DIMENSION`. Un archivo publicado no se edita: un cambio es un archivo nuevo. En `compose.yaml` los demás servicios esperan a que `cerebro-auth` esté sano, porque leen sus tablas.

Una prueba (`packages/cerebro-cli/tests/test_data_model_docs.py`) aplica todas las migraciones a una base desechable y compara cada tabla y columna (nombre, tipo, nulo, valor por defecto) con estas páginas, en los dos idiomas. Un cambio de esquema sin su documentación hace fallar la integración continua.

## Redis {#redis}

Dos tipos de clave, escritas por `cerebro_flows.engine`.

| Clave | Valor | Expiración |
|---|---|---|
| `flow_run:<run_id>` | JSON: `flow_code`, `definition_id`, `definition_version`, `current_step_id`, `status`, `pending_checkpoint` (`{step_id, approved}` o null), `started_at`, `last_activity_at` | `FLOW_RUN_TTL_HOURS` (72) desde la última escritura |
| `flow_lock:<run_id>` | Tomada mientras una llamada cambia la ejecución | 30 s, se libera al terminar la llamada |

La expiración se renueva en cada escritura (iniciar, avanzar, aprobar, rechazar); leer una ejecución no la extiende. La clave se borra al completar o abortar. Redis corre con `appendonly yes` y `appendfsync everysec`.

## Estado que no se guarda {#memory-state}

Vive en la memoria del proceso y se pierde al reiniciar.

| Dónde | Qué | Límite |
|---|---|---|
| `cerebro-auth`, `passwords._failures`, `oauth._registrations` | Intentos fallidos y registros por cuenta y dirección | 20.000 claves cada uno |
| `cerebro-mcp`, `_last_disambiguation_ids` | Ambigüedad pendiente de cada quien | Una por llamante |
| `cerebro-mcp`, `http._valid_until` | Tokens ya validados | 30 s, 512 entradas |
| `cerebro-mcp`, `_ClientProxy` | Clientes HTTP por token | 64 por módulo |
