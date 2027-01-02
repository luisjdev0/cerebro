# Autenticación {#authentication}

Cómo demuestra quien llama que es quien dice ser. Lo que puede hacer después es la [autorización](/docs/architecture/authorization). Las tablas están en el [modelo de datos de acceso](/docs/architecture/data-access).

## Tokens {#tokens}

Cada petición lleva un token Bearer. `cerebro-auth` los crea como `cbra_` seguido de 32 bytes aleatorios (`secrets.token_urlsafe(32)`). Solo se guarda el resumen SHA-256 en hexadecimal, así que un token perdido no se puede recuperar. Por la alta entropía del token basta un hash rápido aquí, y para las contraseñas se usa argon2id.

| Tipo | Cómo se crea | Vence |
|---|---|---|
| Raíz | `API_TOKEN` del entorno, sin fila en la base de datos | Nunca. Se rota editando `.env` |
| Token de API | `POST /tokens` (admin) | Solo si se revoca o se apaga, salvo que se le haya puesto vencimiento |
| Sesión del portal | `POST /login/password` | `SESSION_TTL_HOURS`, 12 por defecto |
| Sesión de línea de comandos | Igual, con `remember: true` | Nunca, hasta que se revoque |
| Sesión de conector MCP | Canje de código o de refresh de OAuth | 12 horas, renovada con el refresh token |

`api_tokens.origin` registra `portal`, `cli` o `mcp`. Un token funciona solo mientras `revoked_at` y `disabled_at` estén vacíos, `expires_at` esté vacío o en el futuro, y su usuario, si tiene, no esté revocado.

## Inicio de sesión con contraseña {#password}

```mermaid
sequenceDiagram
    participant C as Cliente
    participant A as cerebro-auth
    participant P as PostgreSQL
    C->>A: POST /login/password
    A->>A: cuenta el intento (cuenta, dirección)
    alt límite alcanzado
        A-->>C: 429 antes de revisar la contraseña
    else nombre o contraseña incorrectos
        A->>P: fila de la cuenta
        A-->>C: 401 con un mensaje genérico
    else correcto
        A->>P: bloqueo consultivo de la cuenta
        A->>P: inserta la fila de sesión en api_tokens
        A-->>C: token y vencimiento
    end
```

- Las contraseñas tienen de 10 a 256 caracteres, se guardan con argon2id (valores por defecto de `PasswordHasher`) y se vuelven a calcular cuando cambian los parámetros (`passwords.py`).
- Un nombre desconocido verifica un hash ficticio, así el tiempo no revela si la cuenta existe.
- Los inicios de sesión fallidos se limitan en memoria (`throttle.py`), durante 15 minutos (`LOCKOUT_MINUTES`): 5 por nombre y dirección del cliente, 20 por nombre desde cualquier dirección (quedan exentas las que ya entraron) y 30 por dirección pública. El intento se cuenta antes de revisar la contraseña, y los nombres desconocidos se tratan igual que los existentes. La dirección del cliente sale de `X-Forwarded-For` a través de `TRUSTED_PROXIES`; consulta [HTTPS](/docs/server/https#client-addresses).
- El usuario maestro (`ADMIN_USER`, `ADMIN_PASSWORD`) vive solo en el entorno. Recibe una sesión `admin` sin fila de usuario. Cambiar o quitar esos valores cierra sus sesiones y conectores en el siguiente arranque (para notarlo solo se guarda un hash argon2).
- Cambiar una contraseña revoca las sesiones y autorizaciones OAuth del usuario, no sus tokens de API.

## OAuth para conectores MCP {#oauth}

Un conector que no puede enviar un encabezado inicia sesión con OAuth 2.1, implementado en `oauth.py`.

```mermaid
sequenceDiagram
    participant C as Conector
    participant M as cerebro-mcp
    participant A as cerebro-auth
    participant B as Navegador de la persona
    C->>M: POST /mcp sin token
    M-->>C: 401 con la dirección de resource_metadata
    C->>A: GET /.well-known/oauth-protected-resource
    C->>A: GET /.well-known/oauth-authorization-server
    C->>A: POST /oauth/register
    A-->>C: client_id
    C->>B: abre /oauth/authorize con code_challenge S256
    B->>A: GET /oauth/authorize
    A-->>B: página para entrar o confirmar
    B->>A: POST /oauth/authorize
    A-->>B: redirección con código de un uso (60 s)
    B-->>C: código
    C->>A: POST /oauth/token con code_verifier
    A-->>C: token de acceso de 12 h y refresh token
    C->>A: POST /oauth/token con refresh_token
    A-->>C: nuevo par, la sesión anterior termina
```

- El **registro** es abierto, por eso se restringen las direcciones de redirección: `https`, `http` en loopback, esquemas de aplicación y `OAUTH_REDIRECT_ALLOWLIST`; se rechazan las que llevan datos de usuario o un host no ASCII o codificado. Como máximo 10 direcciones de 2.000 caracteres, 16 KB por petición y 30 registros por hora y dirección pública. Los clientes con más de un día sin conexión se purgan, y pasados 1000 de ellos se descarta el más antiguo.
- **Authorize** nunca redirige a una dirección que no haya validado. PKCE con `S256` es obligatorio. Si el navegador ya tiene una sesión del portal, ofrece confirmar con ella. Solo confirma una sesión viva cuyo `origin` sea `portal`: se rechazan los tokens de la línea de comandos, de conectores y de servicio.
- Los **códigos** se guardan como hash y se consumen con `DELETE ... RETURNING`, con el bloqueo de la cuenta.
- **Refresh** rota el token y conserva un `connection_id` que identifica la conexión entre renovaciones. Se rechaza si la sesión asociada fue revocada o apagada. Volver a usar un refresh token viejo, pasados más de 30 segundos, cierra la conexión. No hay un endpoint de revocación de OAuth: una conexión se cierra desde el portal.

## Contraseñas de aplicación {#app-passwords}

Los clientes CalDAV no pueden llevar un token, así que cada dispositivo usa HTTP Basic con el usuario y una **contraseña de aplicación** (24 caracteres aleatorios, guardada como SHA-256). `cerebro-auth` las crea, lista y revoca en `/me/app-passwords` (`account.py`; con una sesión de portal o de contraseña, nunca con un token de API ni un conector MCP). Solo las acepta `/dav` de `cerebro-calendar`, a través de `cerebro_auth.app_password_check`, y allí no acepta nada más. Los intentos fallidos se limitan contando contraseñas erróneas distintas, así que un dispositivo revocado que reintenta no bloquea a los demás. Cambiar o restablecer la contraseña y desactivar la cuenta las revoca; cerrar sesiones no.

## Terminar sesiones {#revocation}

`POST /logout` revoca el token de sesión actual. `DELETE /me/sessions` y `/me/sessions/{id}` (`account.py`) cierran las sesiones y conexiones propias de quien llama, y borran también los refresh tokens. Un admin revoca un token con `DELETE /tokens/{name}` o lo apaga con `PATCH /tokens/{id}`.
