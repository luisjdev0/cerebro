# Esquema de memoria {#data-memory}

Pertenece a `cerebro-memory`. Migraciones: `packages/cerebro-memory/db/migrations/` (de `001` a `013`), aplicadas por `cerebro_memory.db.apply_migrations`. Las cuatro primeras crearon las tablas en `public`; `005_schema_cerebro_memory.sql` las movió aquí. El pool de conexiones fija `search_path = cerebro_memory, public` (en `public` vive el tipo `vector`).

## Diagrama {#diagram}

```mermaid
erDiagram
  contexts ||--o{ memories : "contiene"
  contexts ||--o{ context_preferences : "términos aprendidos"
  memories |o--o{ memories : "superseded_by"
  compactions |o--o{ memories : "compaction_id"
  contexts ||--o{ compactions : "compactado"
  memories ||--o{ memory_edges : "from_memory"
  memories ||--o{ memory_edges : "to_memory"
  memories |o..o{ audit_log : "sin FK"
  contexts |o..o{ disambiguation_log : "por slug, sin FK"
  contexts {
    uuid id PK
    text slug UK
    text name
    text kind
    text description
    timestamptz created_at
    uuid created_by_user_id
    timestamptz archived_at
    timestamptz expires_at
    text project_slug UK
  }
  memories {
    uuid id PK
    uuid context_id FK
    text type
    text title
    text content
    real importance
    real confidence
    text source
    text status
    uuid superseded_by FK
    timestamptz occurred_at
    timestamptz created_at
    timestamptz updated_at
    vector_384 embedding
    uuid owner_user_id
    uuid compaction_id FK
    timestamptz expires_at
  }
  compactions {
    uuid id PK
    uuid context_id FK
    uuid owner_user_id
    text created_by
    timestamptz created_at
    timestamptz undone_at
  }
  memory_edges {
    uuid id PK
    uuid from_memory FK
    uuid to_memory FK
    text relation
    text note
    text created_by
    timestamptz created_at
  }
  context_preferences {
    uuid id PK
    uuid context_id FK
    text term
    real weight
    timestamptz updated_at
    uuid owner_user_id
  }
  disambiguation_log {
    uuid id PK
    text query
    jsonb candidates
    text chosen_context
    text resolved_by
    text agent
    timestamptz created_at
    timestamptz resolved_at
    uuid owner_user_id
  }
  audit_log {
    bigint id PK
    text agent
    text action
    uuid memory_id
    jsonb detail
    timestamptz created_at
  }
```

Cada esquema tiene además `schema_migrations` (abajo). El diagrama la omite, igual que las tablas sin uso. Las líneas continuas son claves foráneas; las punteadas, referencias que la aplicación mantiene sin una.

## Tablas {#tables}

### `cerebro_memory.contexts` {#contexts}

Un proyecto, persona, organización o dominio que mantiene separadas memorias sin relación. Compartido por quienes puedan verlo.

| Columna | Tipo | Nulo | Por defecto | Significado |
|---|---|---|---|---|
| `id` | `uuid` | no | `gen_random_uuid()` | Clave primaria. |
| `slug` | `text` | no | ninguno | Identificador que usan la API y los alcances de tokens y grupos. |
| `name` | `text` | no | ninguno | Nombre visible; sus palabras cuentan como mención en el Context Engine. |
| `kind` | `text` | no | ninguno | Texto libre en la base; la API lo restringe a sus tipos permitidos. |
| `description` | `text` | sí | ninguno | Se muestra al modelo para elegir entre candidatos. |
| `created_at` | `timestamptz` | sí | `now()` | Momento de creación. |
| `created_by_user_id` | `uuid` | sí | ninguno | Creador (`cerebro_auth.users.id`, sin FK). Solo él o un admin pueden cambiar el contexto; NULL = solo admin. |
| `archived_at` | `timestamptz` | sí | ninguno | Fecha en que se archivó el contexto; NULL = no está archivado. |
| `expires_at` | `timestamptz` | sí | ninguno | Contextos temporales: desde ese momento el contexto cuenta como archivado, calculado al leer, con esta fecha como fecha de archivo. NULL = permanente. |
| `project_slug` | `text` | sí | ninguno | Proyecto del planner al que pertenece (sin FK); NULL = a ninguno. Quien puede usar el proyecto tiene acceso completo dentro. |

**Restricciones e índices.**

- `UNIQUE (slug)`. `contexts_project_slug_idx`, único sobre `project_slug` cuando no es NULL. `memories.context_id` no tiene cascada, así que la base por sí sola no deja borrar un contexto con memorias.

**Ciclo de vida.** `DELETE /contexts/{slug}` exige admin y responde 409 si aún tiene memorias; con `force=true` primero vacía `superseded_by`, borra las memorias y luego el contexto. `POST /contexts/{slug}/archive` y `/unarchive` ponen y quitan `archived_at`: un contexto archivado sale de las listas, de las búsquedas sin contexto nombrado y de la elección automática, y no admite memorias nuevas ni editadas. Un contexto pasado su `expires_at` se trata igual, sin que ninguna tarea escriba nada; restaurarlo borra la fecha.

**Código.** `api.py` (`create_context`, `update_context`, `delete_context`, `list_contexts`); la leen `context_engine.py`, `retrieval.py`, `graph.py`.

### `cerebro_memory.memories` {#memories}

Un hecho, evento, procedimiento o decisión, con su embedding.

| Columna | Tipo | Nulo | Por defecto | Significado |
|---|---|---|---|---|
| `id` | `uuid` | no | `gen_random_uuid()` | Clave primaria. Una versión nueva del contenido tiene un id nuevo. |
| `context_id` | `uuid` | no | ninguno | El contexto al que pertenece; no cambia al actualizar. |
| `type` | `text` | no | ninguno | `semantic`, `episodic`, `procedural` o `decision` (lo comprueba la API, no la base). |
| `title` | `text` | no | ninguno | Título corto; por defecto el inicio del contenido (80 caracteres). Entra en el índice de texto. Al escribir, hasta 500 caracteres. |
| `content` | `text` | no | ninguno | La memoria en sí. Se rechaza si parece una credencial (`security.find_credential_leak`). Al escribir, hasta 20,000 caracteres (lo revisa la API). |
| `importance` | `real` | sí | `0.5` | De 0 a 1. Se guarda y se devuelve; no interviene en el orden. |
| `confidence` | `real` | sí | `0.8` | De 0 a 1. Como la importancia: informativa. |
| `source` | `text` | sí | ninguno | Quién la escribió, lo fija el servidor (el nombre autenticado, o `X-Agent-Name` con el token root). |
| `status` | `text` | sí | `'active'` | `active`, `superseded` o `archived`. No hay `CHECK`; solo el código la escribe. |
| `superseded_by` | `uuid` | sí | ninguno | Se fija en la fila VIEJA: id de la versión que la reemplazó. |
| `occurred_at` | `timestamptz` | sí | ninguno | Cuándo ocurrió el hecho; la línea de tiempo lo usa y, si no, `created_at`. |
| `created_at` | `timestamptz` | sí | `now()` | Momento de creación de esta fila. |
| `updated_at` | `timestamptz` | sí | `now()` | Último cambio de esta fila. |
| `embedding` | `vector(384)` | sí | ninguno | Vector solo del contenido (no del título). Su tamaño sigue a `EMBEDDING_DIMENSION` en la primera migración. |
| `owner_user_id` | `uuid` | sí | ninguno | Dueño (`cerebro_auth.users.id`, sin FK); NULL si la escribió el token root o uno de servicio, y entonces solo la ven quienes no tienen restricción. |
| `client_source` | `text` | sí | ninguno | Lo que el cliente declaró sobre su origen. Al escribir admite hasta 500 caracteres (lo comprueba la API). |
| `compaction_id` | `uuid` | sí | ninguno | Se fija en un resumen escrito por una compactación: la compactación que lo creó. |
| `expires_at` | `timestamptz` | sí | ninguno | Memorias de corto plazo: desde ese momento la fila queda fuera de la búsqueda, las listas, la línea de tiempo y las relaciones salvo que se pida. NULL = permanente. |

**Restricciones e índices.**

- Claves foráneas a `contexts` y a sí misma (`superseded_by`), ambas sin `ON DELETE`: borrar definitivamente una versión a la que apunta una fila anterior responde 409.
- `memories_embedding_hnsw_idx` (HNSW, coseno) para la búsqueda vectorial. `memories_fts_idx` (GIN sobre `to_tsvector('spanish', title || ' ' || content)`) para el texto: la consulta debe usar exactamente esa expresión. `memories_context_id_idx`, `memories_status_idx` y `memories_owner_user_id_idx` para los filtros.

**Ciclo de vida.** `active` → `superseded` cuando `PATCH` cambia el contenido (se inserta la fila nueva en la misma transacción, con la vieja bloqueada `FOR UPDATE`). `active` → `archived` al olvidar; ningún endpoint la recupera. `?hard=true` borra la fila. Cambiar solo metadatos edita en el sitio. Solo se actualizan filas `active` (409).

**Código.** `api.py` (`create_memory`, `update_memory`, `delete_memory`); la leen `retrieval.hybrid_search`, `graph.get_timeline`, `graph.get_related`, `/stats`, `/size`, `/activity`.

### `cerebro_memory.compactions` {#compactions}

Una compactación de un contexto: un modelo reemplazó varias memorias por unos pocos resúmenes. Existe para poder deshacerla.

| Columna | Tipo | Nulo | Por defecto | Significado |
|---|---|---|---|---|
| `id` | `uuid` | no | `gen_random_uuid()` | Clave primaria. |
| `context_id` | `uuid` | no | ninguno | El contexto compactado. |
| `owner_user_id` | `uuid` | sí | ninguno | Quién la hizo (`cerebro_auth.users.id`, sin FK); NULL para el token root o uno de servicio. |
| `created_by` | `text` | no | ninguno | Nombre autenticado de quien la pidió. |
| `created_at` | `timestamptz` | no | `now()` | Cuándo se aplicó. |
| `undone_at` | `timestamptz` | sí | ninguno | Cuándo se deshizo; NULL = vigente. |

**Restricciones e índices.**

- `context_id` borra en cascada. `memories.compaction_id` apunta aquí (`ON DELETE SET NULL`). Índice en `(context_id, created_at DESC)`.

**Ciclo de vida.** `POST /contexts/{slug}/compaction` inserta la fila y los resúmenes y marca las memorias reemplazadas como `superseded` en una sola transacción. `.../undo` las vuelve a `active`, archiva los resúmenes y pone `undone_at`.

**Código.** `api.py` (`apply_compaction`, `undo_compaction`, `read_compaction_batch`).

### `cerebro_memory.memory_edges` {#memory_edges}

Un enlace tipado entre dos memorias, el grafo ligero.

| Columna | Tipo | Nulo | Por defecto | Significado |
|---|---|---|---|---|
| `id` | `uuid` | no | `gen_random_uuid()` | Clave primaria. |
| `from_memory` | `uuid` | no | ninguno | Origen. |
| `to_memory` | `uuid` | no | ninguno | Destino. |
| `relation` | `text` | no | ninguno | `relates_to`, `caused_by`, `part_of`, `contradicts` o `follows`. `supersedes` no se guarda: se deriva de `superseded_by`. |
| `note` | `text` | sí | ninguno | Explicación opcional. |
| `created_by` | `text` | no | ninguno | Nombre de quien los enlazó. |
| `created_at` | `timestamptz` | no | `now()` | Momento de creación. |

**Restricciones e índices.**

- `memory_edges_no_self_link`, `memory_edges_relation_check` y `memory_edges_unique_triple` sobre `(from_memory, to_memory, relation)`. Ambos extremos con `ON DELETE CASCADE`. `memory_edges_from_idx` y `memory_edges_to_idx` sirven a los vecinos en las dos direcciones.

**Ciclo de vida.** Se crean y se borran; no se editan. Archivar una memoria conserva sus enlaces.

**Código.** `graph.add_edge`, `graph.delete_edge`, `graph.get_related`.

### `cerebro_memory.context_preferences` {#context_preferences}

Lo que aprendió el Context Engine: con qué fuerza una palabra apunta a un contexto, por persona.

| Columna | Tipo | Nulo | Por defecto | Significado |
|---|---|---|---|---|
| `id` | `uuid` | no | `gen_random_uuid()` | Clave primaria. |
| `context_id` | `uuid` | no | ninguno | El contexto al que apunta el término. |
| `term` | `text` | no | ninguno | Una palabra normalizada de una consulta pasada. |
| `weight` | `real` | no | `1.0` | Crece 1.0 cada vez que se confirma. |
| `updated_at` | `timestamptz` | no | `now()` | Última confirmación. |
| `owner_user_id` | `uuid` | sí | ninguno | Quién lo enseñó; NULL = aprendido con el token root o de servicio. |

**Restricciones e índices.**

- `context_preferences_context_id_term_owner_key` es `UNIQUE NULLS NOT DISTINCT (context_id, term, owner_user_id)`, así que las filas sin dueño también hacen upsert. `context_preferences_term_idx` sirve a la búsqueda por las palabras de la consulta. `ON DELETE CASCADE` desde `contexts`.

**Ciclo de vida.** Los pesos solo crecen; nada los atenúa ni los poda.

**Código.** `context_engine.resolve_disambiguation` (upsert), `context_engine._fetch_preferences` (lectura, limitada por la compuerta de propiedad).

### `cerebro_memory.disambiguation_log` {#disambiguation_log}

Cada elección automática de contexto y cada ambigüedad devuelta.

| Columna | Tipo | Nulo | Por defecto | Significado |
|---|---|---|---|---|
| `id` | `uuid` | no | `gen_random_uuid()` | El `disambiguation_id` que devuelve una búsqueda. |
| `query` | `text` | no | ninguno | El texto buscado. |
| `candidates` | `jsonb` | no | ninguno | Array JSON de `{slug, score}`. |
| `chosen_context` | `text` | sí | ninguno | Slug elegido; NULL mientras está pendiente. |
| `resolved_by` | `text` | sí | ninguno | `auto`, `agent` o `local_model`; NULL mientras está pendiente. `/stats` cuenta `user`, pero ningún código lo escribe. |
| `agent` | `text` | sí | ninguno | Nombre de quien llamó. |
| `created_at` | `timestamptz` | no | `now()` | Cuándo se ejecutó la búsqueda. |
| `resolved_at` | `timestamptz` | sí | ninguno | Cuándo se registró la elección. |
| `owner_user_id` | `uuid` | sí | ninguno | Quién buscó; solo él (o su grupo, o un admin) puede resolverla. |

**Restricciones e índices.**

- Sin claves foráneas. `disambiguation_log_created_at_idx`, `disambiguation_log_resolved_by_idx` y `disambiguation_log_owner_user_id_idx` sirven a las estadísticas y a la exportación.

**Ciclo de vida.** Pendiente → resuelta una sola vez (resolver de nuevo responde 409). Nunca se poda. Una búsqueda sin ninguna señal no escribe nada.

**Código.** `context_engine._log_disambiguation` y `resolve_disambiguation`; `/stats`, `/disambiguations/export`.

### `cerebro_memory.audit_log` {#audit_log}

Quién hizo qué con las memorias.

| Columna | Tipo | Nulo | Por defecto | Significado |
|---|---|---|---|---|
| `id` | `bigint` | no | secuencia | Clave secuencial; su orden es el del registro. |
| `agent` | `text` | no | ninguno | Nombre de quien llamó. |
| `action` | `text` | no | ninguno | `remember`, `search`, `update`, `forget`, `add_edge`, `delete_edge`, `resolve_disambiguation` o `delete_context`. |
| `memory_id` | `uuid` | sí | ninguno | Memoria afectada, si hay una. Sin FK: la entrada sobrevive a su borrado. |
| `detail` | `jsonb` | sí | ninguno | JSON con los parámetros; las búsquedas guardan el texto buscado. |
| `created_at` | `timestamptz` | sí | `now()` | Cuándo. |

**Restricciones e índices.**

- Solo la clave primaria.

**Ciclo de vida.** Solo se añade, nunca se poda. Se escribe después del cambio, fuera de su transacción.

**Código.** `api.log_audit`; la lee `GET /logs` (admin).

### `cerebro_memory.api_tokens` {#api_tokens}

Tabla heredada de las primeras versiones. Nada la lee ni la escribe: los tokens viven en `cerebro_auth.api_tokens`.

| Columna | Tipo | Nulo | Por defecto | Significado |
|---|---|---|---|---|
| `id` | `uuid` | no | `gen_random_uuid()` | Clave primaria. |
| `token_hash` | `text` | no | ninguno | Hash del token antiguo. |
| `name` | `text` | no | ninguno | Su nombre. |
| `scopes` | `text[]` | no | ninguno | `read`, `write`, `admin`. |
| `allowed_contexts` | `text[]` | sí | ninguno | Antiguo límite de contextos. |
| `created_at` | `timestamptz` | no | `now()` | Momento de creación. |
| `revoked_at` | `timestamptz` | sí | ninguno | Momento de revocación. |

**Restricciones e índices.**

- `CHECK` sobre `scopes`; `UNIQUE (token_hash)`; `api_tokens_active_name_idx` y `api_tokens_token_hash_active_idx` tal como estaban.

**Ciclo de vida.** Congelada. Se conserva porque las migraciones publicadas no se editan.

**Código.** Ninguno.

### `cerebro_memory.schema_migrations` {#schema_migrations}

Qué archivos de migración se aplicaron. El servicio la lee al arrancar y ejecuta los que faltan, cada uno en su transacción.

| Columna | Tipo | Nulo | Por defecto | Significado |
|---|---|---|---|---|
| `version` | `text` | no | ninguno | Nombre del archivo, como `001_init.sql`. |
| `applied_at` | `timestamptz` | no | `now()` | Cuándo se ejecutó. |
