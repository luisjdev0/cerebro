# La API de cerebro {#the-cerebro-api}

Seis servicios detrás de una sola dirección. El menú lateral lista todos los endpoints, y **Probar**, a la derecha de cada uno, lo ejecuta contra esta instancia.

## Servicios {#services}

| Servicio | Dirección base | Qué guarda |
|---|---|---|
| Memoria | `/api/memory` | Memorias y contextos |
| Documentos | `/api/docs` | Documentos Markdown con su historial |
| Flujos | `/api/flows` | Procesos paso a paso |
| Planificador | `/api/planner` | Proyectos, etapas y tareas |
| Programaciones | `/api/hooks` | Webhooks y comandos programados (administradores) |
| Calendario | `/api/calendar` | Calendarios, eventos, importaciones y enlaces |
| Acceso | `/api/auth` | Usuarios, grupos y tokens |

Cada servicio publica su propio documento OpenAPI en `/api/<service>/openapi.json`, de donde salen estas páginas.

## Autenticación {#authentication}

Cada llamada lleva un token en una cabecera, salvo las comprobaciones de estado y el inicio de sesión:

```
Authorization: Bearer <token>
```

El token se crea en el [portal web](/docs/web-portal/administration), con la [línea de comandos](/docs/cli/access) o con la propia API. Iniciar sesión con nombre y contraseña, en `POST /api/auth/login/password`, devuelve un token de sesión. Lo que un token puede ver y hacer depende de su [acceso](/docs/concepts/users-groups-tokens).

## Errores {#errors}

Un error es un objeto JSON con el motivo en `detail`.

| Código | Significado |
|---|---|
| 401 | Falta el token o no es válido |
| 403 | El token no alcanza ese módulo, contexto o categoría |
| 404 | No existe o no es visible para ti |
| 409 | Choca con algo que ya existe, como un nombre en uso |
| 422 | Lo enviado no tiene el formato esperado |
| 413 | El cuerpo de la petición es demasiado grande |
| 429 | Demasiados inicios de sesión fallidos: espera y reintenta |

## Una primera llamada {#a-first-call}

```
curl https://tu-cerebro/api/memory/contexts \
  -H "Authorization: Bearer $CEREBRO_TOKEN"
```
