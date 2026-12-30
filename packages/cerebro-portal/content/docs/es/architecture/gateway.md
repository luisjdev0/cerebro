# Gateway {#gateway}

El servicio `gateway` es un Caddy (`gateway/Caddyfile`) y el único puerto pensado para ser accesible. Escucha en el puerto 80 dentro de la red; `compose.yaml` lo publica en `CEREBRO_GATEWAY_BIND` (localhost por defecto) y `CEREBRO_GATEWAY_HOST_PORT` (8080). TLS es tarea de tu propio proxy por delante: mira [HTTPS](/docs/server/https).

## Tabla de rutas {#routes}

| Ruta | Va a | Nota |
|---|---|---|
| `/health` | El propio gateway | Texto plano |
| `/api/memory/*`, `/api/docs/*`, `/api/flows/*`, `/api/auth/*` | Las cuatro API en el puerto 8000 | Se quita el prefijo |
| `/api`, `/api/` | Redirige a `/docs/api` | Temporal, 302 |
| `/.well-known/oauth-*` | `cerebro-auth` | Descubrimiento OAuth |
| `/mcp*` | `cerebro-mcp` | No se quita el prefijo, envío inmediato |
| `/memory/*`, `/flows/*`, `/auth/*` | Las mismas API | Alias antiguos |
| Una lista de rutas bajo `/docs` | `cerebro-docs` | Alias antiguo, `@docs_api` |
| `/install/*` | Archivos de `gateway/install` | Instaladores de la línea de comandos |
| Todo lo demás | `cerebro-portal` | Portal y documentación |

## Cómo se elige una ruta {#order}

```mermaid
flowchart TD
    r["Petición"] --> api{"¿/api/SERVICIO?"}
    api -->|"sí"| svc["Esa API"]
    api -->|"no"| mcp{"¿/mcp o descubrimiento OAuth?"}
    mcp -->|"sí"| m["cerebro-mcp o cerebro-auth"]
    mcp -->|"no"| legacy{"¿Alias antiguo?"}
    legacy -->|"sí"| svc
    legacy -->|"no"| portal["cerebro-portal"]
```

## Dos cosas a tener presentes {#caveats}

- `/docs` es a la vez el sitio de documentación y el alias antiguo de la API de documentos. Una ruta nueva de primer nivel en `cerebro-docs` debe agregarse a `@docs_api` para alcanzarse sin `/api`, y ninguna sección del sitio puede usar uno de esos nombres.
- Un módulo nuevo necesita su propio `handle_path /api/<module>/*`, para que quien despliega no tenga que cambiar su proxy.

## Detrás de tu propio proxy {#forwarded}

El bloque `servers` del Caddyfile confía en las cabeceras reenviadas (`X-Forwarded-Proto`, `Host`) de un proxy que se conecta desde una dirección privada o local, como uno en el mismo servidor. Así el descubrimiento OAuth anuncia `https`. Un proxy que se conecta desde una dirección pública no es de confianza: define `CEREBRO_PUBLIC_URL`.

Las rutas del portal no deben empezar con un prefijo que el gateway envíe a una API.
