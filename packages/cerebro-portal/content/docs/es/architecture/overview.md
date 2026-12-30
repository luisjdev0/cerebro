# Arquitectura {#architecture}

Cómo está armado cerebro, para quien quiera entenderlo, alojarlo, hacer un fork o contribuir. El código está [en GitHub](https://github.com/luisjdev0/cerebro) con licencia MIT.

## El sistema completo {#the-whole-system}

```diagram
Clientes :: Portal web; en el navegador | Línea de comandos; cerebro | Conectores MCP; sin instalar nada | Agentes; servidor MCP local
↓ una sola dirección HTTPS
Gateway :: Caddy; enruta por ruta
↓
Frentes :: Portal web y documentación; archivos estáticos | Servidor MCP; /mcp
↓
Servicios :: cerebro-memory; FastAPI | cerebro-docs; FastAPI | cerebro-flows; FastAPI | cerebro-auth; FastAPI
↓
Datos :: PostgreSQL 17; cuatro esquemas, pgvector | Redis; paso actual de cada ejecución
```

- Todos los clientes terminan en las mismas cuatro API, con un token Bearer. Las reglas viven en las API, no en los clientes.
- La línea de comandos y el servidor MCP local llegan a las API a través del gateway. El servidor MCP del gateway las llama por la red interna.
- Los servicios de memoria, documentos y flujos no se llaman entre sí ni llaman a `cerebro-auth`. Leen las tablas de identidad directamente en la base de datos.
- Todo corre en contenedores desde un solo `compose.yaml`. Solo el gateway necesita ser accesible desde fuera.

## Qué leer después {#where-to-read-next}

- La [estructura del repositorio](/docs/architecture/repository) y las [cuatro capas](/docs/architecture/four-layers) de una función.
- El [recorrido de una petición](/docs/architecture/request-path), la [autenticación](/docs/architecture/authentication) y el [modelo de datos](/docs/architecture/data-model).
- Cada módulo por dentro: la [recuperación de memoria](/docs/architecture/memory-retrieval), los [documentos](/docs/architecture/documents), el [motor de flujos](/docs/architecture/flows-engine) y el [portal](/docs/architecture/portal).
- El proyecto: el [gateway](/docs/architecture/gateway), las [pruebas](/docs/architecture/testing), las [versiones](/docs/architecture/releases) y cómo [contribuir](/docs/architecture/extending).
