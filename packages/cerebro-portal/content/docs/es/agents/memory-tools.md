# Herramientas de memoria {#memory-tools}

Las herramientas `memory_*` y `content_size`.

## Buscar y leer {#search-and-read}

| Herramienta | Qué hace |
|---|---|
| `memory_search` | Busca por significado y palabras. `query` y, opcionalmente, `context`, `type`, `limit` (5) y `expand`. `include_expired` añade las [memorias caducadas de corto plazo](/docs/concepts/memory#short-term-memories) |
| `memory_related` | Las memorias vinculadas a una, opcionalmente por `relation` |
| `memory_timeline` | Eventos y decisiones por orden de fecha, con `context`, `from_date` y `to_date` |
| `memory_contexts` | Lista los contextos |
| `memory_stats` | Cuántas memorias hay por contexto y estado |

Cuando una búsqueda sin contexto es [ambigua](/docs/concepts/contexts#searching-without-naming-a-context), la respuesta trae candidatos. Volver a buscar con `context` además le enseña al servidor tu preferencia.

## Escribir {#write}

| Herramienta | Qué hace |
|---|---|
| `memory_remember` | Guarda una memoria: `content`, `context`, `type` y, opcionalmente, `title` e `importance`. `short_term` (7 días), `expires_in_days` o `expires_at` hacen que [caduque](/docs/concepts/memory#short-term-memories) |
| `memory_update` | Cambia contenido, título, tipo, importancia, confianza o fecha. `permanent`, `expires_in_days` o `expires_at` cambian su caducidad |
| `memory_forget` | Archiva una memoria. Con `hard` la elimina para siempre |
| `memory_link` | Vincula dos memorias: `caused_by`, `part_of`, `follows`, `contradicts` o `relates_to` |
| `memory_compact` | [Reemplaza muchas memorias de un `context` por resúmenes](/docs/concepts/memory#compacting-a-context): leer, previsualizar, `apply`, `undo` |

## Contextos {#contexts}

| Herramienta | Qué hace |
|---|---|
| `memory_create_context` | Crea un contexto: `slug`, `name`, `kind` y, opcionalmente, `description`, además de `expires_in_days` o `expires_at` para un [contexto temporal](/docs/concepts/contexts#temporary-contexts) |
| `memory_update_context` | Cambia nombre, tipo, descripción o vencimiento (`expires_in_days`, `expires_at`, `permanent`); `archived` lo archiva o lo restaura. Quien lo creó o un administrador |
| `memory_delete_context` | Elimina un contexto. Solo administradores; hace falta `force` si tiene memorias |

## content_size {#content_size}

`content_size` dice cuánto ocupan las memorias, documentos, flujos y tareas del planner, en caracteres, sin cargarlos. Recibe `module` (`memory`, `docs`, `flows` o `planner`), `scope` (un contexto, categoría o proyecto, que requiere `module`) y `top`, cuántos de los documentos y flujos más grandes listar (10).
