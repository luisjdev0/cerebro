# El gateway interno {#the-internal-gateway}

Un servicio Caddy que pone todas las partes detrás de un solo puerto, para que el proxy de tu servidor necesite una sola regla. Su configuración es `gateway/Caddyfile`.

## Rutas {#routes}

```diagram
Un puerto :: Gateway
↓ según la ruta
Hacia :: /api/...; las cuatro API | /mcp; servidor MCP | /install; scripts | lo demás; portal y documentación
```

| Ruta | Va a |
|---|---|
| `/api/memory/`, `/api/docs/`, `/api/flows/`, `/api/auth/` | Cada API, sin el prefijo |
| `/api` y `/api/` | Una redirección a la [referencia de la API](/docs/api/overview) |
| `/mcp` | El servidor MCP |
| `/.well-known/oauth-*` | Descubrimiento para conectores, que responde `cerebro-auth` |
| `/install/` | Los scripts de instalación de la línea de comandos |
| `/health` | El estado del gateway |
| `/docs` | Esta documentación |
| Cualquier otra | El portal web |

## Direcciones anteriores {#older-addresses}

`/memory/`, `/docs/`, `/flows/` y `/auth/` siguen llegando a las API, para que los scripts antiguos funcionen. En los nuevos usa `/api/<service>`.

`/docs` se comparte: solo las rutas de la API de documentos (health, stats, size, activity, categories, documents y `openapi.json`) van a esa API, y el resto es esta documentación.

## Agregar un servicio {#adding-a-service}

Un módulo nuevo agrega aquí su propia ruta, para que quien despliegue cerebro nunca tenga que cambiar su proxy.
