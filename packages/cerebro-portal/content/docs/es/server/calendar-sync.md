# Calendarios conectados {#connected-calendars}

Los eventos se pueden sincronizar en doble vía con Google Calendar, Microsoft (Outlook) y servidores CalDAV (iCloud y otros). Un administrador configura Google y Microsoft una vez para el servidor; después cada persona conecta sus propias cuentas. CalDAV no necesita configuración.

## Cómo funciona {#how}

- **Los calendarios son personales.** Solo tú ves tus cuentas, sus calendarios y sus eventos. Los administradores ven cuántas cuentas hay conectadas, nunca de quién ni qué contienen.
- **Solo eventos.** Los vencimientos de tareas, las fechas de proyectos y las ejecuciones programadas nunca se envían a un proveedor.
- Eliges qué calendarios de una cuenta se sincronizan, cada uno en **doble vía** o **solo lectura**.
- Los cambios hechos aquí suelen enviarse en menos de un minuto. Cada calendario se lee cada 15 minutos (puedes poner otro intervalo) y puedes sincronizarlo al momento.
- Cuando el mismo evento cambió en los dos lados, **gana el cambio más reciente**. Un evento editado en un lado y eliminado en el otro sigue la misma regla.
- En el proveedor solo se elimina un evento que tú eliminas. Una lectura fallida o incompleta no borra nada.
- Quitar un calendario sincronizado o desconectar una cuenta elimina la copia de cerebro y **no borra nada en el proveedor**. Los cambios aún sin enviar se pierden.
- El color de un evento o de un calendario es tuyo: no se envía.

## Qué queda en solo lectura {#read-only}

Algunos eventos se muestran pero no se cambian desde cerebro, porque hacerlo avisaría a otras personas o perdería información:

- Reuniones con invitados, eventos que organiza otra persona y reuniones en línea.
- Entradas especiales del proveedor (como cumpleaños o ubicación de trabajo).
- Reglas de repetición que cerebro no puede expresar, series con repeticiones cambiadas una a una y textos demasiado largos para conservarlos enteros.

Cámbialos en la aplicación del proveedor. Outlook guarda un solo recordatorio por evento y no puede expresar todas las reglas de repetición, así que un evento así se rechaza en un calendario de Outlook.

## Antes de empezar {#requirements}

1. Define `CALENDAR_SECRET_KEY` (`openssl rand -hex 32`). Las credenciales se guardan cifradas con ella.
2. Define `CEREBRO_PUBLIC_URL`. Con una dirección `https://` (o `localhost`), el proveedor devuelve el navegador a cerebro y la conexión termina sola.
3. Sin HTTPS, la dirección que se registra es `http://localhost:53682/cerebro/oauth`. Después de dar acceso, el navegador llega a una página que no carga: copia su dirección completa y pégala en cerebro.

En el portal, los administradores configuran las integraciones en **Administración › Integraciones**, que muestra la dirección de retorno exacta que hay que registrar, el estado de cada una y un aviso 30 días antes de que caduque una credencial; para Microsoft además descarga, renueva y activa el certificado. La API da lo mismo, y también `cerebro calendar integrations` desde la línea de comandos.

## Google Calendar {#google}

1. En la [consola de Google Cloud](https://console.cloud.google.com/), crea un proyecto y activa la **Google Calendar API**.
2. Configura la pantalla de consentimiento de OAuth (Google Auth Platform). Elige **Internal** (interna) si todos pertenecen a tu Google Workspace; si no, **External** (externa).
3. Añade los permisos `https://www.googleapis.com/auth/calendar.events` y `https://www.googleapis.com/auth/calendar.calendarlist.readonly`.
4. Crea un cliente de OAuth de tipo **Web application** y añade la dirección de retorno que muestra cerebro.
5. Entrega a cerebro el id de cliente y el secreto: `cerebro calendar integration-set google --client-id <id>` (el secreto se pide aparte).

> Mientras una aplicación externa está en **Testing** (pruebas), Google solo deja entrar a los usuarios de prueba indicados y su acceso termina a los 7 días. Publica la aplicación para evitarlo. Una aplicación publicada y no verificada por Google muestra un aviso al conectar y tiene un número limitado de usuarios.

> Para publicar la app, Google pide una página principal y una política de privacidad: este sitio puede servir las tuyas, ver [páginas legales](/docs/server/configuration#legal).

## Microsoft (Outlook) {#microsoft}

1. En el [centro de administración de Microsoft Entra](https://entra.microsoft.com/), registra una aplicación. Elige qué cuentas pueden usarla.
2. Añade un URI de redirección de plataforma **Web** con la dirección que muestra cerebro.
3. En los permisos de API, añade los permisos delegados de Microsoft Graph `Calendars.ReadWrite`, `offline_access`, `openid`, `email` y `profile`. Algunas organizaciones exigen que un administrador dé el consentimiento.
4. Entrega a cerebro el id de aplicación (cliente): `cerebro calendar integration-set microsoft --client-id <id>`. Usa `--tenant` con el id del directorio si la aplicación es solo para tu organización (por defecto es `common`).
5. Elige la credencial:
   - **Certificado** (por defecto). cerebro genera el par de claves. Descarga el certificado público con `cerebro calendar certificate show > cerebro.crt` y súbelo en **Certificates & secrets**. La clave privada nunca sale del servidor.
   - **Secreto de cliente.** Créalo en Entra y añade `--credential secret`, con `--secret-expires-on AAAA-MM-DD` para recibir el aviso antes de que caduque.

**Renovar el certificado** (dura dos años): `cerebro calendar certificate new`, descárgalo con `certificate show --pending`, súbelo a Entra y después `certificate activate`. El anterior se sigue usando hasta que actives el nuevo.

## CalDAV: Apple y otros {#caldav}

No hay nada que configurar. Cada persona da la dirección del servidor, su usuario y una contraseña de aplicación: `cerebro calendar connect caldav`.

- **iCloud:** el servidor es `https://caldav.icloud.com` y el usuario, la dirección de tu cuenta de Apple. Crea una contraseña específica de aplicación en [account.apple.com](https://account.apple.com/) (requiere la autenticación de dos factores). Cambiar la contraseña de Apple la revoca: vuelve a conectar con una nueva.
- **Otros servidores:** usa la dirección CalDAV que indique tu proveedor o tu servidor.

La dirección tiene que ser `https://` y pública. Para llegar a un servidor de tu propia red, el operador tiene que [permitir direcciones privadas](/docs/server/configuration#calendar).

## Conectar tu cuenta {#connect}

En el portal, en **Calendario › Conexiones › Conectar calendario** (ver [pantallas del calendario](/docs/web-portal/calendar#connections)), o en la línea de comandos:

```bash
cerebro calendar connect google              # o microsoft, o caldav
cerebro calendar accounts
cerebro calendar account-calendars <cuenta>
cerebro calendar link <cuenta> <id remoto>   # --read-only para no enviar cambios nunca
cerebro calendar disconnect <cuenta>
```

Conectar requiere haber iniciado sesión, o un token con `write` que no esté limitado a algunos calendarios. Los asistentes no pueden conectar cuentas ni configurar integraciones; trabajan con los eventos de los calendarios que sincronizaste.

## Cuando algo falla {#problems}

Cada calendario muestra su última sincronización correcta y el último problema. Si el proveedor deja de aceptar el inicio de sesión (acceso revocado, contraseña cambiada, credencial caducada), la cuenta pide que se conecte de nuevo: conectar la misma cuenta la renueva y conserva sus calendarios.

## Dispositivos: cerebro como servidor CalDAV {#devices}

El sentido contrario: teléfonos y computadores se conectan a cerebro ([qué pueden hacer](/docs/concepts/calendar#devices)). No hay que activar nada. Cada persona crea en el portal una contraseña de aplicación por dispositivo.

- La dirección es `/dav/` detrás del [gateway](/docs/architecture/gateway); `/.well-known/caldav` redirige allí, así que a la mayoría de aplicaciones les basta el nombre del servidor.
- **Usa HTTPS.** La contraseña de aplicación viaja en cada petición, y los iPhone lo esperan. Define `CEREBRO_PUBLIC_URL`, que es la dirección que el portal indica escribir.
- Un proxy inverso delante debe dejar pasar `/dav` y `/.well-known/caldav`, con los métodos `OPTIONS`, `PROPFIND`, `REPORT`, `PUT`, `DELETE` y `PROPPATCH` y las cabeceras `Authorization`, `Depth`, `If-Match` e `If-None-Match`. No los guardes en caché ni les añadas un inicio de sesión propio.
- Define `CEREBRO_TRUSTED_PROXIES` detrás de un proxy, para que los intentos fallidos se limiten por cliente. El servicio solo cree la dirección reenviada si llega de `TRUSTED_PROXIES` (rangos privados por defecto).

### Qué se acepta {#devices-limits}

Lo que una aplicación envía y cerebro no modela (otras alarmas, categorías y similares) se conserva y se devuelve a las aplicaciones. En un calendario conectado se queda en cerebro y no se envía al proveedor. Un evento que cerebro no puede guardar fielmente se **rechaza**, y la aplicación muestra el error:

- Horas sin zona horaria, zonas desconocidas y eventos repetidos cuya zona no es una estándar (IANA).
- `RDATE`, `EXRULE`, cambios de «este y los siguientes» y reglas de repetición que cerebro [no puede expresar](/docs/concepts/calendar#events).
- Eventos de más de 366 días, textos más largos de lo que cerebro guarda, objetos de más de 1 MB y tareas o notas (`VTODO`, `VJOURNAL`).
- En calendarios conectados, además, invitados, cambios en fechas sueltas de una serie y el estado cancelado.

Una serie con fechas cambiadas solo se puede borrar entera en el portal; cámbiala desde la aplicación. Los calendarios nuevos, los nombres y los colores se gestionan en cerebro, y mover un evento a otro calendario en una aplicación lo crea allí y borra el original.
