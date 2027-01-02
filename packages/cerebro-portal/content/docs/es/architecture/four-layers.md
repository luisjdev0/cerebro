# Las cuatro capas {#the-four-layers}

Una función de un módulo atraviesa las mismas capas en el mismo orden. Las reglas se escriben una sola vez, en el endpoint, así todos los clientes se comportan igual.

## Las capas {#layers}

```mermaid
flowchart TB
    m["1. Migración SQL: packages/PAQUETE/<br/>db/migrations"] --> e["2. Endpoint: api.py, todas las reglas"]
    e --> c["3. Método del cliente: cerebro-clients"]
    c --> t["4a. Herramienta MCP: cerebro-mcp/server.py"]
    c --> k["4b. Comando: cerebro-cli"]
    e --> p["Pantalla del portal: llama al endpoint directamente"]
```

## Migración {#migration}

Archivos numerados como `005_category_creator.sql`. Cuando un servicio arranca, `apply_migrations` en su `db.py` crea `schema_migrations` si no existe y luego ejecuta cada archivo que no tenga registrado, en orden de nombre, con una transacción por archivo que incluye su registro. Una migración publicada no se edita nunca: un cambio es un archivo nuevo. En `cerebro-memory` el texto `{{EMBEDDING_DIM}}` se reemplaza por la dimensión configurada antes de ejecutar.

## Endpoint {#endpoint}

El endpoint valida la entrada (modelos Pydantic), autoriza (`require_scope`, alcance del módulo, propiedad) y ejecuta el SQL. También lleva los textos de la [referencia de la API](/docs/api/overview): `summary`, `description`, etiqueta y una descripción por parámetro y campo. No agregues `from __future__ import annotations` a un `api.py` que declare dependencias dentro de `create_app()`: FastAPI ya no puede resolverlas.

## Cliente {#client}

Un método por endpoint en `memory_client.py`, `docs_client.py`, `flows_client.py` o `auth_client.py`:

```python
def list_contexts(self):
    return self._request("GET", "/contexts").json()
```

`BaseClient` lanza `CerebroAPIError(status_code, detail)` con el mensaje del servidor, y `CerebroConnectionError` cuando no puede conectarse.

## Herramienta y comando {#adapters}

Adaptadores delgados. Una herramienta MCP devuelve los errores como `{"error": "..."}` para que el modelo pueda leerlos, y nunca deja pasar una excepción. Un comando imprime el error y termina con estado 1.

## No toda función tiene cuatro {#exceptions}

Algunas cosas se quedan en la API, por ejemplo lo que solo necesita el portal. El respaldo tiene comando pero no herramienta MCP, porque un volcado de la base de datos no tiene lugar en el contexto de un modelo. Las contraseñas tampoco tienen herramienta MCP: un secreto no debe pasar por un modelo.

Hay un ejemplo completo que nombra cada archivo en [contribuir](/docs/architecture/extending#endpoint).
