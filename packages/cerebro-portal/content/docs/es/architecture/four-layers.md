# Las cuatro capas {#the-four-layers}

Una función de un módulo pasa por las mismas capas, en este orden. La lógica vive en un solo lugar, así que todos los clientes se comportan igual.

## Las capas {#layers}

```diagram
1 :: Migración SQL; packages/<package>/db/migrations
↓
2 :: Endpoint de FastAPI; api.py, toda la lógica
↓
3 :: Método del cliente; cerebro-clients
↓
4 :: Herramienta MCP; cerebro-mcp | Comando; cerebro-cli
```

## Migración {#migration}

Archivos SQL numerados. Cada servicio aplica al arrancar los pendientes de su propio esquema y los registra en su tabla `schema_migrations`. Una migración publicada no se edita: un cambio es un archivo nuevo.

## Endpoint {#endpoint}

Aquí están la validación, los permisos y las reglas. No agregues `from __future__ import annotations` a un `api.py` que declare dependencias anidadas: rompe la forma en que FastAPI las resuelve.

## Cliente {#client}

Arma la petición y devuelve la respuesta. Un error conserva su código de estado y el mensaje del servidor.

## Herramienta y comando {#tool-and-command}

Adaptadores delgados. Una herramienta MCP devuelve los errores como `{"error": "..."}` para que el modelo pueda leerlos, y nunca deja pasar una excepción.

## No todo tiene cuatro {#not-every-feature-has-four}

Algunas cosas se quedan en la API, por ejemplo lo que solo necesita el portal. El respaldo tiene comando pero no herramienta MCP, porque un volcado de la base de datos no tiene sitio en el contexto de un modelo.
