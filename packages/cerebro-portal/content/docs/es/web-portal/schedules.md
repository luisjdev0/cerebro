# Pantallas de programaciones {#schedules-screens}

Ejecuta [webhooks y comandos](/docs/concepts/hooks) a una hora fija. La sección **Programaciones** es solo para administradores y tiene dos pantallas, **Programaciones** y **Scripts**. La API y la línea de comandos usan para ellas el identificador `hooks`.

## Programaciones {#schedules}

**Programaciones › Programaciones** es una tabla con el nombre, el tipo, cuándo se ejecuta, la próxima ejecución, el último resultado y un interruptor **Activo**. Arriba: cuántas están activas y cuántas ejecuciones fallaron en las últimas 24 horas. Las horas se muestran en la zona horaria del navegador.

Al seleccionar una fila se abre su **Historial** en un panel al costado: cuándo fue cada ejecución, cómo terminó y qué devolvió. **Ejecutar ahora** inicia una ejecución sin cambiar la programación, **Editar** la abre y **Eliminar** la borra junto con su historial, tras confirmarlo. Al seleccionar la misma fila otra vez, el panel se cierra.

## Crear y editar {#creating-and-editing}

**Nueva programación** se abre en su propia pestaña. En el centro: el nombre, qué hace (**Llamar un webhook** o **Ejecutar un comando**) y su definición. Un webhook tiene método, URL, cabeceras y cuerpo; un comando se escribe en el cuadro o es un script `.sh` subido, con sus argumentos. En el panel del costado: **Cuándo** (una vez o de forma repetida, con la zona horaria y las próximas ejecuciones) y **Ejecución** (tiempo máximo y, en los webhooks, reintentos).

**Probar ahora** ejecuta una vez lo que hay en pantalla y muestra el resultado sin guardar nada. **Crear**, o **Guardar**, la conserva.

El valor de una cabecera marcada como **Secreta** no se vuelve a mostrar: déjalo vacío para conservarlo. Si la URL pasa a otro esquema, host o puerto, escribe el valor de nuevo.

## Scripts {#scripts}

**Programaciones › Scripts** lista los scripts subidos con su tamaño, las programaciones que usan cada uno y cuándo cambiaron. **Subir .sh** añade uno. Al seleccionar un script se ve su contenido, con **Reemplazar archivo** y **Eliminar**; no se puede eliminar un script mientras una programación lo use.

Aparece un aviso cuando el [ejecutor de comandos](/docs/server/configuration#hooks) no está disponible: los comandos fallan hasta que lo esté.
