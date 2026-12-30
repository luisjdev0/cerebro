# Herramientas de documentos {#document-tools}

Las herramientas `docs_*`.

## Encontrar y leer {#find-and-read}

| Herramienta | Qué hace |
|---|---|
| `docs_search` | Busca en títulos y texto, opcionalmente en una `category` |
| `docs_get` | Lee un documento por `category` y `slug`, entero o una `section` |
| `docs_list` | Lista documentos |
| `docs_list_archived` | Lista documentos archivados |
| `docs_history` | Las versiones de un documento, o el contenido de una `version` |
| `docs_categories` | Lista las categorías |

En un documento largo, de más de 12,000 caracteres, `docs_get` devuelve primero la lista de encabezados. El asistente pide entonces las secciones que necesita, o activa `full` para recibir todo. Si el documento se [movió](/docs/concepts/moved-documents), la respuesta lo dice.

## Escribir {#write}

| Herramienta | Qué hace |
|---|---|
| `docs_save` | Crea un documento: `title`, `content`, `category` y, opcionalmente, `slug` |
| `docs_update` | Reemplaza un documento entero |
| `docs_patch_section` | Edita la parte bajo un `heading`: `replace`, `append`, `insert_after`, `insert_before` o `delete` |
| `docs_archive` | Saca un documento, o una `category` entera, de las listas y búsquedas |
| `docs_unarchive` | Lo devuelve |
| `docs_delete` | Lo elimina con su historial. No se puede deshacer |
| `docs_create_category` | Crea una categoría, opcionalmente `hidden` o `locked` |

No hay herramienta para renombrar ni eliminar categorías: usa el portal o la línea de comandos.
