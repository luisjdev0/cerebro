# Calendario {#calendar}

El calendario reúne tus propios eventos, los calendarios que importas de otros sitios y las fechas de tu trabajo: vencimientos de tareas, fechas objetivo de proyectos y etapas y, para los administradores, las ejecuciones de las [programaciones](/docs/concepts/hooks).

## Calendarios y eventos {#events}

Cada persona tiene un calendario llamado **My events**, que no se puede eliminar, y puede crear más, cada uno con su color. Un evento tiene un título, un inicio y un fin (con zona horaria) o días completos y, si se quiere, un lugar, una descripción, recordatorios, un color propio y una repetición.

Las repeticiones siguen el formato de reglas de iCalendar (`RRULE`): diaria, semanal, mensual o anual, como `FREQ=WEEKLY;BYDAY=MO,WE`. Una serie conserva su hora de reloj cuando cambia el horario de verano. Se modifica o se elimina entera.

## Quién ve qué {#access}

A los calendarios se les aplican los [niveles](/docs/concepts/roles) de siempre, y los eventos siguen a su calendario:

| Nivel | Lee | Añade y cambia eventos en |
|---|---|---|
| `user` | Sus calendarios y los que un grupo suyo nombra uno a uno | Sus calendarios |
| `owner` | Los suyos y los de los miembros de sus grupos | Los mismos |
| `admin` | Todos | Todos |

Solo quien creó un calendario, o un administrador, puede renombrarlo o eliminarlo. Un grupo comparte un calendario nombrando su id en sus permisos (`calendar.calendars`); para los miembros `owner`, nombrar calendarios además los limita a los nombrados, como en cualquier otro módulo. Un token puede limitarse a algunos calendarios.

Las fechas de tareas, proyectos y etapas siguen las reglas del [planificador](/docs/concepts/planner), y las ejecuciones programadas solo se muestran a los administradores.

## Calendarios importados {#imports}

Se puede importar un calendario publicado como dirección `.ics` (Google, Outlook, iCloud y otros la ofrecen). Es de **solo lectura**, se vuelve a leer cada hora salvo que se elija otro intervalo, y sus eventos se buscan y se leen como los propios. Se muestran la última lectura correcta y el último problema; cuando una lectura falla, los eventos que ya estaban se conservan.

La dirección es un secreto: se guarda cifrada y no se vuelve a mostrar. El servidor solo descarga de direcciones públicas, salvo que el operador [permita las privadas](/docs/server/configuration#calendar).

## Suscribirse desde otra aplicación {#feed}

Cada persona puede activar un enlace al que se suscriben otras aplicaciones de calendario. Tú eliges qué incluye. De forma predeterminada solo lleva lo tuyo, no lo que otros comparten contigo.

> Quien tenga el enlace puede leer lo que incluye, sin iniciar sesión. Mantenlo en privado y sustitúyelo si se filtra: el anterior deja de funcionar al momento. También deja de funcionar cuando se desactiva tu cuenta.

Solo una cuenta puede tener enlace, no el token raíz ni el usuario maestro, y se gestiona con una sesión o un token que no esté limitado a algunos módulos, calendarios o proyectos.

Las mismas operaciones están en la API, en la línea de comandos (`cerebro calendar`) y, salvo importar y el enlace, como herramientas para un [asistente](/docs/agents/connect).
