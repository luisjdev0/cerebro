# Autenticación y autorización {#authentication-and-authorization}

Un solo sistema de identidad para todas las partes, guardado en el esquema `cerebro_auth`. Solo `cerebro-auth` escribe en él; los demás servicios lo leen en cada petición.

## Tipos de token {#tokens}

| Token | De dónde sale | Cuánto dura |
|---|---|---|
| Token raíz | `API_TOKEN` en el entorno. No tiene fila en la base de datos | Hasta que lo cambies |
| Token de API | Lo crea un administrador, para un usuario o para un servicio | Hasta que se revoque. Se puede desactivar y activar |
| Token de sesión | Iniciar sesión con usuario y contraseña | 12 horas por defecto. Desde la línea de comandos, hasta que se revoque |
| Token de conector | Iniciar sesión al agregar un conector MCP | Un token de sesión, renovado con un token de actualización que dura hasta que se revoque |

Los tokens se guardan como hashes SHA-256 y las contraseñas con argon2id, así que ninguno se puede volver a leer. Cinco contraseñas incorrectas bloquean la cuenta por un rato. El `ADMIN_USER` del entorno puede iniciar sesión sin existir en la base de datos, y así una instalación nueva obtiene su primer administrador.

## OAuth para conectores {#oauth}

A conectores como claude.ai no se les puede dar un encabezado, así que `cerebro-auth` es además un servidor de autorización OAuth 2.1.

```diagram
Conector :: Llama a /mcp sin token; recibe 401
↓
Descubrimiento :: /.well-known/oauth-*; dónde registrarse e iniciar sesión
↓
Registro :: Registro dinámico de clientes; sin secreto
↓
Página de inicio de sesión :: Usuario y contraseña; en tu navegador
↓
Intercambio :: Código de un solo uso y PKCE; tokens de acceso y de actualización
```

El token de acceso es un token de sesión normal, así que los demás servicios no necesitan nada especial. Cerrar la sesión revoca también el token de actualización.

## Dos compuertas {#gates}

Cada petición pasa por dos revisiones independientes.

```diagram
Petición :: Token válido
↓
Compuerta 1: visibilidad :: Módulos; memory, docs, flows | Contextos y categorías
↓
Compuerta 2: propiedad :: De quién es el contenido; dueño de cada fila
↓
Resultado :: Lo que pasa las dos
```

El nivel de acceso del usuario o del token (`user`, `owner` o `admin`) decide cómo se resuelve cada compuerta. Las reglas están en [qué ve cada rol](/docs/concepts/roles); las piezas, en [usuarios, grupos y tokens](/docs/concepts/users-groups-tokens).
