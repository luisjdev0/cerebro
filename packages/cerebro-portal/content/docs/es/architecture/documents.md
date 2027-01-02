# Documentos {#documents}

Cómo `cerebro-docs` guarda, edita, versiona y busca documentos Markdown. Código: `api.py`, `sections.py`, `slugs.py`. Tablas: [modelo de datos de documentos](/docs/architecture/data-documents).

## Identidad y direcciones {#addresses}

Un documento se direcciona por el slug de su categoría y el suyo. `slugify` (`slugs.py`) normaliza un título a ASCII, con `documento` como respaldo. Cuando un cambio mueve un documento (nuevo slug o categoría), la dirección anterior se guarda como redirección. `GET` la sigue y devuelve `redirected_from`. Una redirección nunca se escribe sobre una dirección de otra persona. Renombrar una categoría registra redirecciones para todos sus documentos.

## Edición por sección {#sections}

Leer los encabezados toma un tiempo lineal en el tamaño del documento. Un documento admite hasta 1,000,000 de caracteres y un título hasta 500, al crear, reemplazar y editar por sección (el documento resultante). Un documento guardado siempre se puede leer; un listado completo o un historial de versiones con más de un elemento se corta en 5,000,000 de caracteres de contenido (413: usa `view=summary`, un `limit` menor o `version`). Una búsqueda admite hasta 1000 caracteres y 50 palabras, y 10 segundos de tiempo de base de datos (503).

`PATCH` cambia una sección sin enviar el documento completo. `apply_section_patch` (`sections.py`) lee los encabezados Markdown de nivel 1 a 6 e ignora el código cercado. Una sección llega hasta el siguiente encabezado del mismo nivel o superior.

| Operación | Efecto |
|---|---|
| `replace` | Reemplaza el cuerpo de la sección |
| `append` | Agrega al final |
| `insert_after`, `insert_before` | Agrega una sección nueva al lado |
| `delete` | La quita |

Un encabezado que coincide con más de una sección es 409, uno que no coincide es 404 salvo que se indique `create_if_missing`. La lectura también puede ser parcial: `view=outline` devuelve los encabezados y `section=` devuelve una.

## Versiones {#versions}

```mermaid
sequenceDiagram
    participant C as Cliente
    participant D as cerebro-docs
    participant P as PostgreSQL
    C->>D: PATCH o PUT de un documento
    D->>P: BEGIN
    D->>P: SELECT del documento FOR UPDATE
    D->>P: INSERT del contenido anterior en document_versions
    D->>P: UPDATE documents
    D->>P: upsert de la redirección si se movió
    D->>P: COMMIT
    D-->>C: documento nuevo
```

El bloqueo de la fila hace que las ediciones simultáneas hagan fila, así no se pierde ninguna versión. El número de versión es el mayor más uno. Archivar y desarchivar no crean versión, y un borrado definitivo elimina la historia. No hay un endpoint para restaurar: restaurar es escribir de nuevo el contenido anterior.

## Búsqueda {#search}

La configuración de búsqueda `cerebro_docs.search` combina `simple`, `unaccent` y la raíz de palabras en español. `add_search_filter` intenta primero `websearch_to_tsquery`, que entiende comillas, `-palabra` y `or`.

```mermaid
flowchart TD
    q["Consulta"] --> strict["websearch_to_tsquery"]
    strict --> hit{"¿Coincidencias visibles o usa operadores?"}
    hit -->|"sí"| rank["Ordena con ts_rank"]
    hit -->|"no"| relax["OR de las palabras, al menos la mitad debe coincidir"]
    relax --> rank
    rank --> out["Resumen con fragmentos resaltados"]
```

La pasada relajada quita las palabras vacías del español y del inglés. `view=summary` devuelve fragmentos hechos con `ts_headline`, o los primeros 240 caracteres. La exploración del portal además busca partes de palabras con `ILIKE` sin acentos, y da peso a las coincidencias en el título.

## Categorías y visibilidad {#categories}

Los documentos viven en una categoría, que puede estar oculta del listado normal. Una categoría bloqueada no se puede mostrar (409). Solo su creador o un admin la modifica, y borrar una con sus documentos es de admins. El acceso por categoría y dueño se describe en [autorización](/docs/architecture/authorization). A diferencia de memory, los documentos no rechazan texto que parezca una credencial: no pegues secretos en ellos.
