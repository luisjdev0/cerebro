# Recuperación de memoria y Context Engine {#memory-retrieval}

Cómo `cerebro-memory` guarda y encuentra recuerdos. Código: `api.py`, `retrieval.py`, `context_engine.py`, `graph.py`, `embeddings.py`. Tablas: [modelo de datos de memoria](/docs/architecture/data-memory).

## Embeddings {#embeddings}

`FastEmbedProvider` ejecuta `paraphrase-multilingual-MiniLM-L12-v2` (384 dimensiones) como ONNX en la CPU, en un hilo para no bloquear el servidor, con `SentenceTransformers` como respaldo (`embeddings.py`). La imagen de Docker descarga el modelo al construirse y corre sin conexión. Solo se calcula el embedding del `content`, no del título. La dimensión queda fija en el tipo de la columna cuando corren las migraciones.

## Escritura {#writing}

`POST /memories` revisa el permiso del contexto, rechaza con 422 el texto que parezca una credencial (`find_credential_leak` en `security.py`: claves de AWS, tokens de GitHub, `sk-` y Slack, asignaciones tipo `password=`, cadenas de conexión con contraseña), usa los primeros 80 caracteres como título por defecto y 0.5 como importancia, calcula el embedding e inserta. El contenido admite hasta 20,000 caracteres y el título hasta 500 (también al actualizar); las filas guardadas se devuelven sea cual sea su tamaño. `source` lo fija el servidor con el nombre de quien llama; el `source` que envía el cliente se guarda en `client_source`. Una búsqueda admite hasta 2000 caracteres y 10 segundos por consulta (503).

Un cambio de metadatos se hace en el lugar. Un cambio de **contenido** inserta una fila nueva y marca la anterior como `superseded`, así se conserva la historia. Solo los recuerdos `active` se pueden cambiar (409). Borrar archiva por defecto; un borrado definitivo falla con 409 si otras filas lo referencian.

## Búsqueda híbrida {#hybrid-search}

```mermaid
flowchart TB
    q["Consulta"] --> emb["Embedding de la consulta"]
    emb --> vec["Vectorial: ORDER BY distancia coseno, 50 candidatos"]
    q --> fts["Texto completo: tsquery spanish, ts_rank, 50 candidatos"]
    vec --> rrf["Fusión de rangos recíprocos, k = 60"]
    fts --> rrf
    rrf --> top["Primeros resultados hasta limit"]
```

`hybrid_search` corre los dos rankings con los mismos filtros en el `WHERE`: estado (`active`, más `superseded` si se pide), tipo, contexto o contextos permitidos, y el filtro de dueño, así las filas ocultas nunca compiten. Los puntajes se combinan como `sum(1 / (60 + rango))`: un recuerdo arriba en las dos listas le gana a uno que solo lidera una. La parte de texto completo usa la configuración `spanish`; los demás idiomas los sigue cubriendo la parte vectorial multilingüe.

## El Context Engine {#context-engine}

Con `scope=auto` (el valor por defecto, sin contexto explícito), `decide_scope` elige el contexto a partir de la consulta.

```mermaid
flowchart TD
    q["Consulta"] --> pre["Búsqueda preliminar, 20 candidatos"]
    pre --> score["Puntúa cada contexto"]
    score --> any{"¿Algún puntaje mayor a 0?"}
    any -->|"no"| none["Modo auto, sin contexto, sin resultados"]
    any -->|"sí"| clear{"¿Porción del primero de 0.45 o más y margen de 0.25 o más?"}
    clear -->|"sí"| auto["Modo auto: busca en ese contexto"]
    clear -->|"no"| res{"¿Responde el resolutor de ambigüedad?"}
    res -->|"sí"| auto
    res -->|"no"| amb["Modo ambiguous: 2 a 4 candidatos, 3 recuerdos cada uno"]
```

Para cada contexto, `score_contexts` suma tres señales.

| Señal | Valor |
|---|---|
| Evidencia de la búsqueda | Suma de los puntajes de fusión de sus recuerdos en la búsqueda preliminar |
| Términos aprendidos | `0.008` por el peso de cada término de la consulta aprendido para él |
| Coincidencia de nombre | `0.12`, una vez, si una palabra de su slug o nombre está en la consulta |

El puntaje de un contexto dividido por el total da su porción. Los umbrales son ajustes (`CONTEXT_ENGINE_*`). Las palabras de la consulta salen de `normalize_tokens`: minúsculas, sin acentos, sin palabras vacías del español ni palabras de dos letras.

En el caso ambiguo `results` viene vacío a propósito y quien llama recibe `results_by_candidate` para elegir. Un resolutor local opcional (`OllamaResolver`, apagado por defecto, 2 s de espera) puede decidir antes.

## Aprendizaje {#learning}

Cada decisión con señal se guarda en `disambiguation_log`, `auto` ya resuelta y `ambiguous` pendiente. `POST /disambiguations/{id}/resolve` (el servidor MCP lo llama solo en la siguiente búsqueda que nombre un contexto) bloquea la fila, registra la elección y suma `+1.0` al peso de cada término de la consulta para el contexto elegido en `context_preferences`, por dueño. Una segunda resolución es 409.

## Recuerdos relacionados y línea de tiempo {#graph}

Los recuerdos se enlazan con `memory_edges`. `get_related` devuelve un salto en ambas direcciones, más la cadena virtual `supersedes`. Con `expand=true`, la búsqueda agrega `related` a partir de los 3 primeros resultados, como máximo 5, sin mezclarlos con `results`; un vecino de otro contexto aparece solo por una relación explícita, y nunca fuera de lo que quien llama puede leer. `GET /timeline` lista recuerdos activos `episodic` y `decision` por `occurred_at`, o la fecha de creación, del más nuevo al más viejo.
