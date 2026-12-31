# Arquitectura {#architecture}

Estas páginas describen cómo está construido cerebro, para quien quiera entenderlo, alojarlo, hacer un fork o cambiarlo. Nombran los archivos y las funciones, así puedes ir de una frase de aquí al código. El código está [en GitHub](https://github.com/luisjdev0/cerebro) con licencia MIT.

## Componentes {#components}

```mermaid
flowchart TB
    subgraph clients["Clientes"]
        portal_ui["Portal web<br/>en el navegador"]
        cli["Línea de comandos<br/>cerebro"]
        connector["Conector MCP<br/>por HTTP"]
        stdio["Servidor MCP local<br/>por stdio"]
    end
    gateway["gateway: Caddy, un solo puerto"]
    static["cerebro-portal<br/>nginx, archivos estáticos"]
    mcp["cerebro-mcp<br/>HTTP con streaming"]
    apis["Servicios FastAPI<br/>cerebro-memory, cerebro-docs<br/>cerebro-flows, cerebro-planner<br/>cerebro-hooks, cerebro-calendar<br/>cerebro-auth"]
    pg[("PostgreSQL 17 con pgvector: siete esquemas")]
    redis[("Redis: punteros de ejecución")]
    portal_ui --> gateway
    cli --> gateway
    stdio --> gateway
    connector --> gateway
    gateway --> static
    gateway --> mcp
    gateway --> apis
    mcp --> apis
    apis --> pg
    apis -->|"solo flows"| redis
    apis -->|"programaciones de comando"| runner["ejecutor: aislado, apagado por defecto"]
```

## Decisiones de diseño {#decisions}

| Decisión | Lo que implica |
|---|---|
| Todas las reglas viven en las API | El portal, la línea de comandos y las herramientas MCP son delgados: no pueden hacer nada que el token no permita |
| Un solo PostgreSQL, un esquema por servicio | No hay llamadas de red entre servicios. Un respaldo completo es un `pg_dump` |
| Los servicios de contenido leen `cerebro_auth` directamente | Cada petición se autoriza con una consulta, así que `cerebro-auth` no está en el camino de las demás peticiones |
| Sin claves foráneas entre esquemas | Los ids de dueño y creador son referencias lógicas. Mira el [modelo de datos](/docs/architecture/data-model#across) |
| Los embeddings se calculan dentro de `cerebro-memory` | No hace falta un servicio de IA externo para guardar ni buscar |
| Los flujos se revelan un paso a la vez | El servidor guarda la posición de cada ejecución, así que un modelo no puede saltarse un punto de control que no se le ha mostrado |

## Vocabulario {#vocabulary}

| Término | Significado |
|---|---|
| Contexto | El alcance obligatorio de un recuerdo: un proyecto, un cliente, un ámbito de la vida |
| Categoría | El alcance obligatorio de un documento o un flujo |
| Principal | Lo que un servicio sabe de quien llama después de leer el token: alcances, módulos, contextos o categorías, filtro de dueño |
| Token raíz | `API_TOKEN` del entorno. No tiene fila en la base de datos y omite todos los controles |
| Token de sesión | Un token creado al iniciar sesión. Es una fila normal de `api_tokens` con nombre `session:<user>:<hex>` |
| Ejecución | Una corrida de un flujo, fijada a la versión con la que empezó |

## Qué leer {#where-to-read}

| Si quieres | Lee |
|---|---|
| Orientarte en el código | [Estructura del repositorio](/docs/architecture/repository), [cuatro capas](/docs/architecture/four-layers) |
| Seguir una petición | [Ciclo de una petición](/docs/architecture/request-path), [gateway](/docs/architecture/gateway) |
| Entender quién puede hacer qué | [Autenticación](/docs/architecture/authentication), [autorización](/docs/architecture/authorization) |
| Saber qué se guarda | [Modelo de datos](/docs/architecture/data-model): [memoria](/docs/architecture/data-memory), [documentos](/docs/architecture/data-documents), [flujos](/docs/architecture/data-flows), [planner](/docs/architecture/data-planner), [programaciones](/docs/architecture/data-hooks), [calendario](/docs/architecture/data-calendar), [acceso](/docs/architecture/data-access) |
| Trabajar dentro de un módulo | [Recuperación de memoria](/docs/architecture/memory-retrieval), [documentos](/docs/architecture/documents), [motor de flujos](/docs/architecture/flows-engine), [servidor MCP](/docs/architecture/mcp-server), [línea de comandos y clientes](/docs/architecture/clients), [portal](/docs/architecture/portal) |
| Ejecutarlo, probarlo, publicarlo o ampliarlo | [Configuración](/docs/architecture/configuration), [pruebas](/docs/architecture/testing), [versiones](/docs/architecture/releases), [contribuir](/docs/architecture/extending) |
