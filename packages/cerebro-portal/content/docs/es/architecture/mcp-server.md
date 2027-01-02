# Servidor MCP {#mcp-server}

`cerebro-mcp` expone el sistema como herramientas para un modelo. Código: `server.py` (herramientas) y `http.py` (transporte remoto). Las herramientas están documentadas para usuarios en [agentes](/docs/agents/connect).

## Dos transportes, un servidor {#transports}

| | stdio | HTTP con streaming |
|---|---|---|
| Punto de entrada | `cerebro-mcp` (`server.main`) | `cerebro-mcp-http` (`http.main`) |
| Quién | Una persona, en su equipo | Muchos, un solo proceso |
| Token | Del entorno o de la sesión guardada | El encabezado `Authorization` de cada petición |
| Estado | Un cliente por servicio | Sin estado, respuestas JSON, ruta `/mcp` |

Por HTTP nunca se usa el token del entorno. La protección contra DNS rebinding está apagada, porque un proxy reenvía cualquier `Host` y de todos modos cada llamada necesita un token.

## El camino de una llamada {#call}

```mermaid
sequenceDiagram
    participant C as Cliente del modelo
    participant H as Middleware Bearer
    participant T as Función de la herramienta
    participant X as _ClientProxy
    participant A as API de cerebro
    C->>H: tools/call con Bearer
    alt sin token o token rechazado
        H-->>C: 401 con WWW-Authenticate
    else aceptado
        H->>T: ejecuta la herramienta
        T->>X: _memory.search
        X->>X: cliente de este token
        X->>A: HTTP con el mismo token
        A-->>T: JSON o error
        T-->>C: resultado compacto o campo error
    end
```

- `token_is_rejected` pregunta a `cerebro-auth` (`POST /login`) y guarda en caché los tokens aceptados 30 segundos. Un 401 HTTP real es lo que hace que un conector use su refresh token. Si no se puede alcanzar auth, la petición sigue y deciden las API.
- `_ClientProxy` guarda un cliente por token, como máximo 64, así dos personas nunca comparten identidad.

## Herramientas {#tools}

`@_tool` registra una función y usa su docstring como la descripción que lee el modelo. Las familias son `memory_*`, `docs_*`, `flow_*`, `auth_*` y `content_size`. No hay herramientas de contraseñas.

## Respuestas pensadas para un modelo {#answers}

- Los errores se devuelven como `{"error": "..."}` con un texto sobre el que el modelo puede actuar, nunca como excepciones. Un contexto inexistente lista los que existen.
- Los recuerdos omiten los campos vacíos, el origen y los valores por defecto. Las cuentas en cero no se envían.
- `docs_get` devuelve el esquema en lugar de un documento de más de 12000 caracteres, así el modelo pide una sección. Una redirección seguida se señala.
- Cuando una búsqueda es ambigua, el servidor recuerda el id de desambiguación por persona. Si el siguiente `memory_search` nombra un contexto, la resuelve, que es como el motor [aprende](/docs/architecture/memory-retrieval#learning).

## Agregar una herramienta {#adding}

Agrega una función con `@_tool` en `server.py` que llame al cliente y atrape sus errores, una prueba en `tests/test_server.py`, y descríbela en `skills/cerebro/`.
