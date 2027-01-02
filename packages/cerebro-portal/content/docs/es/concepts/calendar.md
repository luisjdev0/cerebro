# Calendario {#calendar}

El calendario reúne tus propios eventos, los calendarios que conectas o importas de otros sitios y las fechas de tu trabajo: vencimientos de tareas, fechas objetivo de proyectos y etapas y, para los administradores, las ejecuciones de las [programaciones](/docs/concepts/hooks).

## Calendarios y eventos {#events}

Cada persona tiene un calendario llamado **My events**, que no se puede eliminar, y puede crear más, cada uno con su color. Un evento tiene un título, un inicio y un fin (con zona horaria) o días completos y, si se quiere, un lugar, una descripción, recordatorios, un color propio y una repetición.

Las repeticiones siguen el formato de reglas de iCalendar (`RRULE`): diaria, semanal, mensual o anual, como `FREQ=WEEKLY;BYDAY=MO,WE`. Una serie conserva su hora de reloj cuando cambia el horario de verano. Se modifica o se elimina entera.

## Quién ve qué {#access}

**Los calendarios son personales.** Un calendario y sus eventos, propios, importados o conectados, solo los lees y escribes tú. Nadie más los ve: ni los miembros de tus grupos, sea cual sea su [nivel](/docs/concepts/roles), ni los administradores. Un grupo no puede compartir un calendario. Un token puede limitarse a algunos de tus calendarios.

Tu calendario se alimenta además del trabajo al que tienes acceso: los vencimientos de tareas y las fechas objetivo de proyectos y etapas siguen las reglas del [planificador](/docs/concepts/planner), así que un `owner` o un administrador ven más que un `user`, y las ejecuciones programadas solo se muestran a los administradores. Puedes pedir únicamente lo tuyo.

Una tarea aparece en su fecha límite. Sin hora límite es de todo el día. Con ella es un bloque de media hora que empieza a esa hora o, cuando empieza ese mismo día a una hora fijada, un bloque desde el inicio hasta la hora límite. Las fechas de proyectos y etapas son siempre de todo el día. Las horas se muestran en tu zona horaria.

El token raíz no es de nadie, así que sus calendarios van aparte de los de todos.

## Calendarios conectados {#connected}

Se pueden conectar cuentas de Google Calendar, Outlook y CalDAV (como iCloud) para sincronizar sus eventos, en doble vía o solo lectura según elijas en cada calendario. Consulta [calendarios conectados](/docs/server/calendar-sync).

## Aplicaciones del teléfono y del computador {#devices}

La aplicación de calendario de tu teléfono o computador puede leer **y cambiar** tus calendarios: cerebro es un servidor CalDAV. Cada calendario aparece como un calendario propio en la aplicación; los que puedes escribir en cerebro se pueden escribir allí, incluidos los conectados en dos sentidos (el cambio llega entonces al proveedor), y el resto son de solo lectura. Un dispositivo también puede mostrar tus tareas y fechas de proyectos, en solo lectura. Las programaciones nunca se envían.

Cada dispositivo entra con su propia **contraseña de aplicación**, que se crea en [Dispositivos](/docs/web-portal/calendar#devices). Abre los calendarios por CalDAV y nada más, se muestra una vez y solo se guarda como hash. Al revocarla, ese dispositivo queda fuera; cambiar o restablecer tu contraseña, o desactivar tu cuenta, las revoca todas. Cerrar tus sesiones no.

## Calendarios importados {#imports}

Se puede importar un calendario publicado como dirección `.ics` (Google, Outlook, iCloud y otros la ofrecen). Es de **solo lectura**, se vuelve a leer cada hora salvo que se elija otro intervalo, y sus eventos se buscan y se leen como los propios. Se muestran la última lectura correcta y el último problema; cuando una lectura falla, los eventos que ya estaban se conservan.

La dirección es un secreto: se guarda cifrada y no se vuelve a mostrar. El servidor solo descarga de direcciones públicas, salvo que el operador [permita las privadas](/docs/server/configuration#calendar).

## Suscribirse desde otra aplicación {#feed}

Cada persona puede activar un enlace al que se suscriben otras aplicaciones de calendario. Es tu calendario: tus eventos y las fechas a las que tienes acceso, de los tipos que elijas.

> Quien tenga el enlace puede leer lo que incluye, sin iniciar sesión. Mantenlo en privado y sustitúyelo si se filtra: el anterior deja de funcionar al momento. También deja de funcionar cuando se desactiva tu cuenta.

Solo una cuenta puede tener enlace, no el token raíz ni el usuario maestro, y se gestiona con una sesión o un token que no esté limitado a algunos módulos, calendarios o proyectos.

Las mismas operaciones están en la API, en la línea de comandos (`cerebro calendar`) y, salvo importar y el enlace, como herramientas para un [asistente](/docs/agents/connect).
