# Esquema de documentos {#data-documents}

Pertenece a `cerebro-docs`. Migraciones: `packages/cerebro-docs/db/migrations/` (de `001` a `008`), aplicadas por `cerebro_docs.db.apply_migrations`. `004_search.sql` crea la extensión `unaccent` y la configuración de texto `cerebro_docs.search` (`simple` más eliminación de acentos y raíces del español) que usan el vector de búsqueda y las consultas.

## Diagrama {#diagram}

```mermaid
erDiagram
  categories ||--o{ documents : "contiene"
  documents ||--o{ document_versions : "estados previos"
  documents ||--o{ slug_redirects : "direcciones antiguas"
  categories |o..o{ document_versions : "category_id, sin FK"
  categories {
    uuid id PK
    text slug UK
    text name
    text description
    timestamptz created_at
    timestamptz updated_at
    boolean hidden
    boolean locked
    uuid created_by_user_id
    timestamptz archived_at
    text project_slug UK
  }
  documents {
    uuid id PK
    uuid category_id FK
    text slug
    text title
    text content
    text created_by
    timestamptz created_at
    timestamptz updated_at
    text status
    uuid owner_user_id
    tsvector search_vector
  }
  document_versions {
    uuid id PK
    uuid document_id FK
    text content
    text title
    uuid category_id
    integer version_number
    timestamptz created_at
  }
  slug_redirects {
    uuid id PK
    text old_category
    text old_slug
    uuid document_id FK
    timestamptz created_at
  }
  transfer_links {
    text token_hash PK
    text caller_hash
    text action
    jsonb params
    timestamptz expires_at
    timestamptz created_at
  }
```

Cada esquema tiene además `schema_migrations` (abajo). El diagrama la omite, igual que las tablas sin uso. Las líneas continuas son claves foráneas; las punteadas, referencias que la aplicación mantiene sin una.

## Tablas {#tables}

### `cerebro_docs.categories` {#categories}

El primer nivel de la dirección de un documento.

| Columna | Tipo | Nulo | Por defecto | Significado |
|---|---|---|---|---|
| `id` | `uuid` | no | `gen_random_uuid()` | Clave primaria. |
| `slug` | `text` | no | ninguno | Primer segmento de la dirección; también lo que nombran los alcances de tokens y grupos. |
| `name` | `text` | no | ninguno | Nombre visible. |
| `description` | `text` | sí | ninguno | Qué va dentro. |
| `created_at` | `timestamptz` | no | `now()` | Momento de creación. |
| `updated_at` | `timestamptz` | no | `now()` | Último cambio. |
| `hidden` | `boolean` | no | `false` | Queda fuera de listados y búsquedas generales; sigue accesible por su ruta. |
| `locked` | `boolean` | no | `false` | Una categoría bloqueada nunca se puede mostrar: `hidden=false` responde 409. La API no tiene forma de activarlo. |
| `created_by_user_id` | `uuid` | sí | ninguno | Creador (sin FK). Solo él o un admin cambian la categoría. |
| `archived_at` | `timestamptz` | sí | ninguno | Fecha en que se archivó la categoría; NULL = no está archivada. |
| `project_slug` | `text` | sí | ninguno | Proyecto del planner al que pertenece (sin FK); NULL = a ninguno. Quien puede usar el proyecto tiene acceso completo dentro. |

**Restricciones e índices.**

- `UNIQUE (slug)`. `categories_project_slug_idx`, único sobre `project_slug` cuando no es NULL. `categories_locked_requires_hidden`: `NOT locked OR hidden`.

**Ciclo de vida.** Renombrar el slug registra una redirección por cada documento. Borrar es de admins y arrastra documentos, versiones y redirecciones. Archivar (`/categories/{slug}/archive`) pone `archived_at`: la categoría y sus documentos salen de las listas y la búsqueda, y no se crea ni edita nada en ella.

**Código.** `api.py` (`create_category`, `update_category`, `delete_category`, `list_categories`).

### `cerebro_docs.documents` {#documents}

El estado actual de un documento Markdown, guardado completo.

| Columna | Tipo | Nulo | Por defecto | Significado |
|---|---|---|---|---|
| `id` | `uuid` | no | `gen_random_uuid()` | Clave primaria; las ediciones la usan, así que sobrevive a los movimientos. |
| `category_id` | `uuid` | no | ninguno | Categoría. |
| `slug` | `text` | no | ninguno | Segundo segmento de la dirección, único en su categoría; por defecto `slugify(título)`. |
| `title` | `text` | no | ninguno | Título. Al escribir, hasta 500 caracteres. |
| `content` | `text` | no | ninguno | El Markdown. Aquí no se filtran credenciales, a propósito. Al escribir, hasta 1,000,000 de caracteres (lo revisa la API). |
| `created_by` | `text` | sí | ninguno | Nombre registrado como autor (el del usuario, o el del token). |
| `created_at` | `timestamptz` | no | `now()` | Momento de creación. |
| `updated_at` | `timestamptz` | no | `now()` | Último cambio de contenido o estado; orden por defecto de los listados. |
| `status` | `text` | no | `'active'` | `active` o `archived`. |
| `owner_user_id` | `uuid` | sí | ninguno | Dueño (sin FK); NULL = solo quien no tiene restricción, o una categoría compartida. |
| `search_vector` | `tsvector` | sí | generada | Generada y almacenada: `to_tsvector('cerebro_docs.search', title \|\| ' ' \|\| content)`. La aplicación nunca la escribe. |

**Restricciones e índices.**

- `UNIQUE (category_id, slug)` es la dirección (409 si choca). `documents_status_check`. `category_id` con `ON DELETE CASCADE`.
- `documents_search_vector_idx` (GIN) para buscar; `documents_updated_at_idx` para el orden por defecto; `documents_category_id_idx` para listar una categoría; `documents_archived_idx`, parcial con `status = 'archived'`, para el archivo.

**Ciclo de vida.** `active` ⇄ `archived` con los endpoints de archivar y desarchivar (no guardan versión). `DELETE` borra la fila con sus versiones y redirecciones. Cada edición de contenido bloquea la fila `FOR UPDATE`.

**Código.** `api.py` (`create_document`, `replace_document`, `patch_document_section`, `_set_document_status`, `delete_document`, `_query_documents`, `browse_documents`).

### `cerebro_docs.document_versions` {#document_versions}

El estado que tenía un documento antes de cada cambio: copias completas, no diferencias.

| Columna | Tipo | Nulo | Por defecto | Significado |
|---|---|---|---|---|
| `id` | `uuid` | no | `gen_random_uuid()` | Clave primaria. |
| `document_id` | `uuid` | no | ninguno | El documento. |
| `content` | `text` | no | ninguno | Contenido anterior. |
| `title` | `text` | no | ninguno | Título anterior. |
| `category_id` | `uuid` | no | ninguno | Categoría en ese momento (sin FK). Limita lo que ve quien lee una categoría compartida. |
| `version_number` | `integer` | no | ninguno | 1, 2, 3… por documento (`MAX + 1` bajo el bloqueo de la fila). |
| `created_at` | `timestamptz` | no | `now()` | Cuándo se reemplazó. |

**Restricciones e índices.**

- `UNIQUE (document_id, version_number)`; `ON DELETE CASCADE` desde `documents`; `document_versions_document_id_idx` para el historial.

**Ciclo de vida.** Solo se añade. Ningún endpoint restaura una versión; se vuelve a escribir su contenido.

**Código.** La escriben `replace_document` y `patch_document_section`; la lee `get_document_versions`.

### `cerebro_docs.slug_redirects` {#slug_redirects}

Direcciones antiguas de documentos movidos.

| Columna | Tipo | Nulo | Por defecto | Significado |
|---|---|---|---|---|
| `id` | `uuid` | no | `gen_random_uuid()` | Clave primaria. |
| `old_category` | `text` | no | ninguno | Slug de categoría de la dirección antigua (texto, sobrevive a los renombres). |
| `old_slug` | `text` | no | ninguno | Slug del documento en la dirección antigua. |
| `document_id` | `uuid` | no | ninguno | El documento al que lleva; apunta al documento y no a otra dirección, así que no se forman cadenas. |
| `created_at` | `timestamptz` | no | `now()` | Cuándo se apuntó allí (por última vez). |

**Restricciones e índices.**

- `UNIQUE (old_category, old_slug)`; `ON DELETE CASCADE` desde `documents`.

**Ciclo de vida.** Se hace upsert cuando un documento cambia de slug o categoría. No se toma una redirección que lleva al documento de otra persona. Un documento real en esa dirección gana a la redirección.

**Código.** `replace_document`, `update_category`; la lee `get_document`.

### `cerebro_docs.transfer_links` {#transfer_links}

Enlaces temporales para exportar o importar una categoría sin el token de quien los pide.

| Columna | Tipo | Nulo | Por defecto | Significado |
|---|---|---|---|---|
| `token_hash` | `text` | no | ninguno | Hash del secreto del enlace; el secreto no se guarda. Clave primaria. |
| `caller_hash` | `text` | no | ninguno | Hash del token que pidió el enlace; se vuelve a resolver al usarlo. |
| `action` | `text` | no | ninguno | `export` o `import`. |
| `params` | `jsonb` | no | ninguno | Opciones fijadas al crear el enlace. |
| `expires_at` | `timestamptz` | no | ninguno | Cuándo deja de servir (10 minutos después). |
| `created_at` | `timestamptz` | no | `now()` | Momento de creación. |

**Restricciones e índices.**

- `PRIMARY KEY (token_hash)`; `CHECK` sobre `action`.

**Ciclo de vida.** La fila se borra al usar el enlace (sirve una vez). Las caducadas se borran al crear otro.

**Código.** `links.py`.

### `cerebro_docs.api_tokens` {#api_tokens}

Tabla heredada de antes de la autenticación unificada. Nada la lee ni la escribe.

| Columna | Tipo | Nulo | Por defecto | Significado |
|---|---|---|---|---|
| `id` | `uuid` | no | `gen_random_uuid()` | Clave primaria. |
| `token_hash` | `text` | no | ninguno | Hash del token antiguo. |
| `name` | `text` | no | ninguno | Su nombre. |
| `scopes` | `text[]` | no | ninguno | `read`, `write`, `admin`. |
| `allowed_categories` | `text[]` | sí | ninguno | Antiguo límite de categorías. |
| `created_at` | `timestamptz` | no | `now()` | Momento de creación. |
| `revoked_at` | `timestamptz` | sí | ninguno | Momento de revocación. |

**Restricciones e índices.**

- `CHECK` sobre `scopes`; `UNIQUE (token_hash)`; `api_tokens_active_name_idx`, `api_tokens_token_hash_active_idx`.

**Ciclo de vida.** Congelada.

**Código.** Ninguno.

### `cerebro_docs.schema_migrations` {#schema_migrations}

Qué archivos de migración se aplicaron. El servicio la lee al arrancar y ejecuta los que faltan, cada uno en su transacción.

| Columna | Tipo | Nulo | Por defecto | Significado |
|---|---|---|---|---|
| `version` | `text` | no | ninguno | Nombre del archivo, como `001_init.sql`. |
| `applied_at` | `timestamptz` | no | `now()` | Cuándo se ejecutó. |
