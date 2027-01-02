# Pantallas del calendario {#calendar-screens}

Tu [calendario](/docs/concepts/calendar) en el portal. La sección **Calendario** tiene tres pantallas, **Calendario**, **Conexiones** y **Dispositivos**. Cada persona ve solo sus calendarios; las tareas, las fechas de proyectos y etapas y las programaciones son las que alcanza su cuenta.

## Mes, semana y día {#views}

**Calendario › Calendario** muestra un mes, siete días por horas con **Semana**, o uno solo con **Día**, que se abre en el día que tenías seleccionado. Las flechas pasan al anterior o al siguiente y **Hoy** vuelve. Las semanas empiezan en lunes, o el domingo si así lo eliges en [tus preferencias](/docs/web-portal/account).

A la derecha, una casilla muestra u oculta cada origen: tus calendarios, **Tareas**, **Proyectos y etapas**, **Programaciones** (solo administradores, ocultas hasta que las pidas) y los calendarios que conectaste. La elección se guarda en este navegador.

Al seleccionar algo, su detalle aparece en ese mismo lugar; seleccionarlo otra vez, o `Escape`, lo cierra. Tus eventos tienen **Editar** y **Eliminar**, también los de un [calendario conectado](/docs/server/calendar-sync) en dos sentidos: al eliminar uno de esos se elimina también en el proveedor. Un evento que no se puede cambiar dice por qué (por ejemplo, porque tiene invitados). Todo lo demás es de solo lectura: las tareas y las fechas enlazan al [planificador](/docs/web-portal/planner) y las ejecuciones a su [programación](/docs/web-portal/schedules). Las ejecuciones de una programación en un mismo día aparecen como una sola entrada con su número, y el detalle lista las horas. Al seleccionar un día en la vista de mes, en cualquier punto fuera de sus entradas, se lista todo lo que hay en él.

## Nuevo evento {#event}

En las vistas de semana y día, arrastra sobre las horas para marcar un tiempo (en pasos de 15 minutos) o haz clic para una hora; en **Todo el día**, arrastra sobre los días. Con el dedo, toca: arrastrar desplaza la vista. Eso, o **Nuevo evento**, abre el formulario al lado, con el bloque dibujado en el calendario y moviéndose con las horas que escribas. `Escape` lo descarta, preguntando antes si escribiste algo. **Abrir en pestaña** continúa en una pestaña propia, con lo que llevabas.

El formulario tiene el título, el inicio y el fin (o **Todo el día**, con el último día incluido), el lugar y la descripción. A la derecha, el calendario donde se **guarda**, su **repetición** y hasta cinco **avisos**. cerebro no envía notificaciones: los avisos viajan en tu enlace de suscripción y los muestra la otra aplicación. Se ofrecen los calendarios en los que puedes escribir, incluidos los conectados en dos sentidos; un evento que ya está en un proveedor no puede pasar a otro calendario.

Editar un evento que se repite cambia toda la serie, y eliminarlo también.

## Conexiones {#connections}

**Calendario › Conexiones** lista los calendarios que conectaste o importaste, con su proveedor, el sentido de la sincronización, la última lectura y su estado. Al seleccionar uno se abre un panel para sincronizarlo ahora, cambiar su nombre, color, intervalo o sentido (dos sentidos o solo lectura), o quitarlo. El color es uno de la paleta o cualquier otro, elegido con el último círculo. Pasar a solo lectura con cambios sin enviar pregunta antes de descartarlos. Quitarlo no borra nada en su origen.

Debajo, **Cuentas conectadas** lista tus cuentas. Al seleccionar una puedes elegir más calendarios suyos, sincronizarlos, volver a conectarla cuando el proveedor deja de aceptar la autorización, o desconectarla.

**Conectar calendario** pregunta de dónde es el calendario:

- **Google** u **Outlook / Microsoft 365**: cuando un [administrador los ha configurado](/docs/server/calendar-sync), autorizas a cerebro en el proveedor. En un servidor sin dirección HTTPS el proveedor se abre en otra ventana y termina en una página de `localhost` que no carga; es lo esperado: copia su dirección completa y pégala en cerebro.
- **Apple, Nextcloud u otro (CalDAV)**: la dirección del servidor, tu usuario y una contraseña de aplicación.
- **Enlace de calendario (.ics)**: un nombre, la dirección, un color y cada cuánto leerlo. Es de solo lectura.

Después de conectar una cuenta, pulsa **Agregar** en cada calendario que quieras, en dos sentidos o solo lectura. Un calendario que tu cuenta no puede escribir se agrega en solo lectura. El usuario maestro y el token raíz no pueden conectar cuentas.

## Dispositivos {#devices}

**Calendario › Dispositivos** lista los teléfonos y computadores que leen y cambian tus calendarios por [CalDAV](/docs/concepts/calendar#devices), con el día en que se agregó cada uno y su último uso. **Conectar dispositivo** pide un nombre y si incluir tareas y fechas de proyectos, y después muestra, **solo esa vez**, el servidor, tu usuario y la contraseña de aplicación, cada uno con **Copiar**. Al seleccionar un dispositivo se ve su detalle y **Revocar**.

- **iPhone o iPad:** Ajustes, Calendario, Cuentas, Añadir cuenta (en algunas versiones: Apps, Calendario, Cuentas de calendario); **Otra**, **Añadir cuenta CalDAV**; escribe el servidor, el usuario y la contraseña.
- **macOS:** Calendario, Ajustes, Cuentas, agrega una cuenta **CalDAV**, tipo **Manual**.
- **Android:** con [DAVx⁵](https://www.davx5.com/), agrega una cuenta con **URL y usuario**, usando la dirección completa que muestra el panel (`https://tu-servidor/dav/`).
- **Thunderbird:** Nuevo calendario, **En la red**, con tu usuario y la misma dirección completa.

El [servidor necesita HTTPS](/docs/server/calendar-sync#devices). El usuario maestro y el token raíz no pueden conectar dispositivos.

## Tu calendario en otra aplicación {#feed}

Debajo de la lista, **Ver cerebro en tu otro calendario** crea tu [enlace de suscripción](/docs/concepts/calendar#feed). Con **Copiar** lo llevas a la otra aplicación; elige qué incluye, usa **Cambiar enlace** si se filtró o **Desactivar**.
