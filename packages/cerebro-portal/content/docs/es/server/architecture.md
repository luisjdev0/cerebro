# Arquitectura {#architecture}

Cómo encajan las partes de cerebro.

## Partes {#parts}

Cada una es un paquete independiente en `packages/`.

| Paquete | Qué es |
|---|---|
| `cerebro-memory` | API de memoria, con el motor de contexto |
| `cerebro-docs` | API de documentos, categorías, versiones y redirecciones |
| `cerebro-flows` | API del motor de flujos |
| `cerebro-auth` | Usuarios, grupos, tokens, inicio de sesión, OAuth y respaldo |
| `cerebro-clients` | Cliente HTTP ligero que comparten MCP y la línea de comandos |
| `cerebro-mcp` | El servidor MCP |
| `cerebro-cli` | El comando `cerebro` |
| `cerebro-portal` | El portal web y esta documentación |

## Cuatro capas {#four-layers}

Una función pasa por las mismas capas, en este orden:

1. Una migración SQL en el servicio.
2. El endpoint de FastAPI, donde vive toda la lógica.
3. Un método en `cerebro-clients`, que solo traduce la llamada.
4. Una herramienta MCP y un comando de la línea de comandos, adaptadores delgados sobre el cliente.

## Datos {#data}

Un PostgreSQL 17 con pgvector tiene un esquema por servicio: `cerebro_memory`, `cerebro_docs`, `cerebro_flows` y `cerebro_auth`. Las definiciones de flujos, las ejecuciones y sus eventos viven en PostgreSQL; Redis solo guarda el puntero al paso actual de cada ejecución en curso.

## Autenticación {#authentication}

Los servicios de memoria, documentos y flujos comprueban cada token leyendo directamente el esquema `cerebro_auth`, sin llamar a otro servicio. Solo `cerebro-auth` escribe en él.

## Recuperación {#retrieval}

La memoria hace una búsqueda vectorial y otra de texto completo, y une sus resultados ordenados. Los embeddings se calculan dentro del servicio. El motor de contexto puntúa los contextos con reglas, sin un modelo de lenguaje.

Los documentos usan búsqueda de texto completo sobre título y contenido, sin distinguir acentos y con raíces de palabras en español.

## Flujos {#flows}

El motor valida una definición al guardarla, conserva todas las versiones y entrega a cada ejecución un paso a la vez. Una ejecución conserva la versión con la que empezó.
