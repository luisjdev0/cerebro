# Modelo de datos {#data-model}

Un PostgreSQL 17 con pgvector, con un esquema por servicio. No hay claves foráneas entre esquemas: el dueño se guarda como id de usuario y lo comprueba la aplicación.

## Esquemas {#schemas}

```diagram
cerebro_memory :: contexts | memories | memory_edges | context_preferences | disambiguation_log | audit_log
cerebro_docs :: categories | documents | document_versions | slug_redirects
cerebro_flows :: flow_categories | flow_definitions | flow_definition_versions | flow_runs | flow_run_events
cerebro_auth :: users | groups | user_groups | group_scopes | api_tokens | oauth_clients | oauth_codes | oauth_refresh_tokens
```

## Memoria {#memory}

| Tabla | Guarda |
|---|---|
| `contexts` | El proyecto, área, persona u organización a la que pertenecen las memorias |
| `memories` | Tipo, título, contenido, importancia, estado, su embedding y su dueño. Una versión nueva del contenido es una fila nueva que reemplaza a la anterior |
| `memory_edges` | Relaciones con tipo entre dos memorias |
| `context_preferences` | Pesos aprendidos de las ambigüedades resueltas |
| `disambiguation_log` | Cada elección de contexto, automática o pendiente |
| `audit_log` | Qué agente hizo qué |

## Documentos {#documents}

| Tabla | Guarda |
|---|---|
| `categories` | Donde viven los documentos; una categoría se puede ocultar |
| `documents` | El Markdown completo, su slug, estado, dueño y un vector de búsqueda que mantiene la base de datos |
| `document_versions` | Una copia del documento antes de cada cambio |
| `slug_redirects` | Direcciones anteriores de documentos movidos |

## Flujos {#flows}

| Tabla | Guarda |
|---|---|
| `flow_categories` | Categorías y el prefijo de los códigos de flujo |
| `flow_definitions` | Un flujo: código, nombre, versión actual y dueño |
| `flow_definition_versions` | El YAML de cada versión |
| `flow_runs` | Con qué versión empezó una ejecución y cómo terminó |
| `flow_run_events` | El historial de cada ejecución, en orden |

## Acceso {#access}

| Tabla | Guarda |
|---|---|
| `users`, `groups`, `user_groups` | Personas, equipos y quién está en cuál |
| `group_scopes` | Lo que abre un grupo |
| `api_tokens` | Hashes de tokens de API y de sesión, con sus límites y vencimiento |
| `oauth_clients`, `oauth_codes`, `oauth_refresh_tokens` | Conectores |
