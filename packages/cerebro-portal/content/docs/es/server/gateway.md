# El gateway interno {#the-internal-gateway}

Un servicio Caddy que pone todas las partes detrás de un solo puerto. Su configuración es `gateway/Caddyfile`.

## Rutas {#routes}

| Ruta | Va a |
|---|---|
| `/api/memory/`, `/api/docs/`, `/api/flows/`, `/api/auth/` | Cada API, sin el prefijo |
| `/api` y `/api/` | Una redirección a la [referencia de la API](/docs/api/overview) |
| `/mcp` | El servidor MCP |
| `/.well-known/oauth-*` | El descubrimiento para conectores, que responde `cerebro-auth` |
| `/install/` | Los scripts de instalación de la línea de comandos |
| `/health` | El estado del gateway |
| `/docs` | Esta documentación |
| Cualquier otra | El portal web |

## Direcciones anteriores {#older-addresses}

`/memory/`, `/docs/`, `/flows/` y `/auth/` siguen llegando a las API, para que los scripts antiguos funcionen. En los nuevos usa `/api/<service>`.

`/docs` es compartida: solo las rutas de la API de documentos (health, stats, size, activity, categories, documents y `openapi.json`) van a esa API, y el resto es esta documentación.

## Agregar un servicio {#adding-a-service}

Un módulo nuevo agrega aquí su propia ruta, para que quien despliega cerebro nunca tenga que cambiar su proxy.
