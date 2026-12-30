# Recuperación de memoria {#memory-retrieval}

Cómo una búsqueda encuentra memorias y cómo elige un contexto cuando no se indica ninguno.

## Búsqueda híbrida {#hybrid-search}

```diagram
Consulta :: texto
↓
Dos búsquedas :: Vectorial; distancia coseno, HNSW | Texto completo; PostgreSQL, español
↓ fusión por posición recíproca
Resultado :: Una sola lista ordenada
```

Cada búsqueda devuelve hasta 50 candidatas, y una memoria suma `1 / (60 + posición)` en cada lista donde aparece. Solo participan las memorias activas, salvo que se pidan las versiones anteriores. Los permisos de quien llama forman parte de las dos consultas.

Los embeddings se calculan dentro del servicio, en la CPU, con un modelo multilingüe (`paraphrase-multilingual-MiniLM-L12-v2`, 384 dimensiones). Para esto ningún texto sale de tu servidor. `EMBEDDING_MODEL` y `EMBEDDING_DIMENSION` eligen otro; el tamaño de la columna se fija al crear la base de datos, así que cambiarlo después requiere una migración tuya.

## Motor de contexto {#context-engine}

Actúa cuando la búsqueda no nombra un contexto. Usa reglas, no un modelo de lenguaje.

```diagram
Búsqueda preliminar :: Las 20 mejores memorias, de cualquier contexto
↓
Puntaje por contexto :: Suma de sus puntajes | Nombrado en la consulta | Pesos aprendidos
↓
¿Uno claramente adelante? :: Sí; busca dentro de él | No; devuelve de 2 a 4 candidatos con ejemplos
```

Un contexto gana cuando tiene al menos el 45% del puntaje total y supera al segundo por 25 puntos o más. Si no, elige quien llama, y esa elección suma peso a las palabras de la consulta para ese contexto, para quien la hizo. Los umbrales son ajustes del servicio.

De forma opcional, un modelo local servido por Ollama puede desempatar (`CONTEXT_ENGINE_RESOLVER=ollama`). Está apagado por defecto.
