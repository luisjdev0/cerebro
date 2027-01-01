# Pantallas de administración {#administration-screens}

Usuarios, grupos, tokens, logs, integraciones y respaldos. Solo los ven los administradores.

## Usuarios {#users}

**Administración › Usuarios** lista las cuentas, con filtros por nivel y por activas o inactivas.

Un usuario nuevo tiene un nombre de usuario, que no se puede cambiar, y opcionalmente un correo, una contraseña de al menos 10 caracteres y algunos grupos. Sin contraseña la cuenta solo funciona con tokens.

Desde el panel de un usuario puedes cambiar el correo, el nivel y los grupos, asignar o restablecer la contraseña, y **Desactivar usuario** o **Reactivar usuario**. Desactivar detiene todos sus tokens y conserva su contenido. No se puede quitar al último administrador activo.

## Grupos {#groups}

**Administración › Grupos** define lo que comparten los miembros: los módulos y, opcionalmente, solo algunos contextos, categorías o proyectos. En el mismo panel agregas y quitas miembros. Los grupos dan acceso a los usuarios de nivel `owner` y permiten a los de nivel `user` leer los contextos, categorías y proyectos nombrados uno por uno; consulta los [roles](/docs/concepts/roles).

## Tokens {#tokens}

**Administración › Tokens** crea y controla los [tokens](/docs/concepts/users-groups-tokens#tokens).

- Un token pertenece a un usuario, o es un token de **Servicio** con su propio nivel (**owner** o **admin**) y sus módulos. El token de un administrador lo alcanza todo y no se puede acotar.
- Sus permisos son **Lectura**, **Escritura** o ambos.
- El secreto se muestra una sola vez. Cópialo antes de cerrar el panel.
- El interruptor apaga y vuelve a encender un token. **Revocar** es permanente.

Las sesiones de ingreso se ocultan a menos que pidas verlas.

## Logs {#logs}

**Administración › Logs** muestra lo que han registrado los servicios de memoria y de flujos, de lo más reciente a lo más antiguo. Puedes filtrar las líneas, cargar más antiguas, activar **En vivo** para actualizar cada cinco segundos, y copiarlas o descargarlas. Las horas están en UTC.

## Integraciones {#integrations}

**Administración › Integraciones** configura Google y Microsoft para que cada persona pueda [conectar sus calendarios](/docs/server/calendar-sync). Muestra cuántas cuentas hay conectadas, nunca de quién. Los secretos se guardan cifrados y no se vuelven a mostrar; al quitar una integración las cuentas se conservan y dejan de sincronizar hasta que se configure de nuevo.

## Respaldo {#backup}

**Administración › Respaldo** descarga una copia SQL completa de la base de datos. En instancias grandes usa `cerebro backup`, que escribe directo al disco. La restauración se hace en el servidor; consulta los [respaldos](/docs/server/backups).

> El archivo contiene todo, incluidos los hashes de contraseñas y tokens. Guárdalo en un lugar seguro.
