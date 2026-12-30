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
| `memory_remember` | Guarda una memoria: `content`, `context`, `type` y, opcionalmente, `title` e `importance`. `short_term` (7 días) o `expires_in_days` hacen que [caduque](/docs/concepts/memory#short-term-memories) |
| `memory_update` | Cambia contenido, título, tipo, importancia, confianza o fecha. `permanent` o `expires_in_days` cambian su caducidad |
| `memory_forget` | Archiva una memoria. Con `hard` la elimina para siempre |
| `memory_link` | Vincula dos memorias: `caused_by`, `part_of`, `follows`, `contradicts` o `relates_to` |
| `memory_compact` | [Reemplaza muchas memorias de un `context` por resúmenes](/docs/concepts/memory#compacting-a-context): leer, previsualizar, `apply`, `undo` |

## Contextos {#contexts}

| Herramienta | Qué hace |
|---|---|
| `memory_create_context` | Crea un contexto: `slug`, `name`, `kind` y, opcionalmente, `description` |
| `memory_update_context` | Cambia nombre, tipo o descripción; `archived` lo archiva o lo restaura. Quien lo creó o un administrador |
| `memory_delete_context` | Elimina un contexto. Solo administradores; hace falta `force` si tiene memorias |

## content_size {#content_size}

`content_size` dice cuánto ocupan las memorias, documentos y flujos, en caracteres, sin cargarlos. Recibe `module` (`memory`, `docs` o `flows`), `scope` (un contexto o categoría, que requiere `module`) y `top`, cuántos de los documentos y flujos más grandes listar (10).
