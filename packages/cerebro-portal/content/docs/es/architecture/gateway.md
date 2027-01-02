# Gateway {#gateway}

El servicio `gateway` es un Caddy (`gateway/Caddyfile`) y el único puerto pensado para ser accesible. Escucha en el puerto 80 dentro de la red; `compose.yaml` lo publica en `CEREBRO_GATEWAY_BIND` (localhost por defecto) y `CEREBRO_GATEWAY_HOST_PORT` (8080). TLS es tarea de tu propio proxy por delante: mira [HTTPS](/docs/server/https).

## Tabla de rutas {#routes}

| Ruta | Va a | Nota |
|---|---|---|
| `/health` | El propio gateway | Texto plano |
| `/api/memory/*`, `/api/docs/*`, `/api/flows/*`, `/api/planner/*`, `/api/hooks/*`, `/api/calendar/*`, `/api/auth/*` | Las siete API en el puerto 8000 | Se quita el prefijo |
| `/api`, `/api/` | Redirige a `/docs/api` | Temporal, 302 |
| `/.well-known/oauth-*` | `cerebro-auth` | Descubrimiento OAuth |
| `/mcp*` | `cerebro-mcp` | No se quita el prefijo, envío inmediato |
| `/dav`, `/dav/*` | `cerebro-calendar` | CalDAV para [dispositivos](/docs/server/calendar-sync#devices). No se quita el prefijo, 2 MB como máximo |
| `/.well-known/caldav` | Redirige a `/dav/` | Permanente, 301 |
| `/memory/*`, `/flows/*`, `/auth/*` | Las mismas API | Alias antiguos. El planner y las programaciones no tienen |
| `/docs/legal/about`, `/docs/legal/privacy` | La página del sitio con el texto propio de la instancia escrito dentro | Solo mientras exista `legal/<nombre>.md` |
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

- El cuerpo de las peticiones está limitado: 64 KB para `cerebro-auth` (`/api/auth`, `/auth`, descubrimiento OAuth) y 16 MB para el resto (`413`).
- Una cabecera `X-Forwarded-For` entrante solo se conserva si viene de `CEREBRO_TRUSTED_PROXIES` (ninguno por defecto).
- `/docs` es a la vez el sitio de documentación y el alias antiguo de la API de documentos. Una ruta nueva de primer nivel en `cerebro-docs` debe agregarse a `@docs_api` para alcanzarse sin `/api`, y ninguna sección del sitio puede usar uno de esos nombres.
- Un módulo nuevo necesita su propio `handle_path /api/<module>/*`, para que quien despliega no tenga que cambiar su proxy.

## Detrás de tu propio proxy {#forwarded}

El gateway reenvía `X-Forwarded-Proto: https`, así el descubrimiento OAuth anuncia `https` detrás de un proxy TLS que conserve la cabecera `Host`. La dirección del cliente es distinta: solo se conserva si viene de [`CEREBRO_TRUSTED_PROXIES`](/docs/server/https#client-addresses).

Las rutas del portal no deben empezar con un prefijo que el gateway envíe a una API.
