# Tokens y seguridad {#tokens-and-security}

Qué protege una instancia y de qué tienes que ocuparte.

## Lo que hace el servidor {#what-the-server-does}

- Cada petición a las API y a `/mcp` necesita un token. De cada token solo se guarda un hash.
- Las contraseñas se guardan con argon2id. Cinco incorrectas desde una dirección rechazan allí esa cuenta durante 15 minutos (hay límites más altos por cuenta y por dirección), y todo intento fallido recibe la misma respuesta. Detrás de tu propio proxy, [reenvía la dirección del cliente](/docs/server/https#client-addresses).
- Los [niveles, grupos y alcances](/docs/concepts/roles) limitan lo que ve cada token.
- Los tokens y contraseñas de los [calendarios conectados](/docs/server/calendar-sync) se guardan cifrados y nunca se devuelven.
- Teléfonos y computadores llegan a los calendarios por CalDAV con [contraseñas de aplicación](/docs/concepts/calendar#devices), una por dispositivo, guardadas solo como hash y que no sirven para nada más.
- La memoria rechaza contenido que parezca un secreto. Los documentos y los flujos no se filtran.
- Cambiar una contraseña cierra las sesiones de ese usuario; cambiar `ADMIN_PASSWORD` cierra las del usuario maestro.
- Ningún servicio arranca si falta el token raíz, es corto o es un valor de ejemplo.
- [Exportar o importar una categoría](/docs/agents/document-tools#export-and-import) desde un conector remoto usa enlaces que sirven una vez, durante 10 minutos, sin token. De cada enlace solo se guarda un hash, y el gateway y los servicios lo dejan fuera de sus logs. Si pones tu propio proxy delante, excluye también de sus logs las rutas bajo `/api/docs/transfers/` y `/api/flows/transfers/`.
- El portal y este sitio no cargan nada de otros orígenes (`Content-Security-Policy`).

Esta documentación en `/docs`, incluida su referencia de la API, y el documento OpenAPI de cada servicio son públicos. Los datos que hay detrás no.

## El token raíz {#the-root-token}

`API_TOKEN` abre todo y no pertenece a ningún usuario. Resérvalo para la puesta en marcha y las emergencias, en un gestor de contraseñas. Para cambiarlo, edita `.env` y ejecuta `docker compose --profile full up -d`.

## Tokens para el día a día {#tokens-for-daily-work}

Dale a cada asistente, script o persona su propio [token](/docs/cli/access#tokens), solo con `read` si no escribe y, para una cuenta que no sea de administrador, solo con los módulos que necesita. Así puedes revocar uno sin tocar los demás.

## Lista de comprobación {#checklist}

- Un `API_TOKEN` y un `POSTGRES_PASSWORD` aleatorios.
- `.env` con permiso `600` y fuera de Git.
- Un usuario maestro con contraseña larga; quítalo de `.env` cuando tengas otros administradores.
- HTTPS delante del gateway, y ningún otro puerto abierto al exterior.
- `CEREBRO_PUBLIC_URL` definida, y `OAUTH_REDIRECT_ALLOWLIST` si solo algunos proveedores deben conectarse.
- Asistentes con tokens propios, no con el raíz.
- Respaldos programados, guardados fuera del servidor y una restauración probada.
