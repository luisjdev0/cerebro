# Programaciones {#hooks}

Una programación es algo que el servidor hace cuando toca, sin que nadie lo pida en ese momento: llama a un webhook, o ejecuta un comando o un script de shell.

Las programaciones son solo para administradores, también para leerlas: el token raíz, o un usuario o token con nivel `admin`. Un token limitado a otros módulos se rechaza. Cambiar o ejecutar una programación necesita además el permiso `write`.

## Cuándo se ejecuta {#schedule}

Una programación se ejecuta una sola vez, en una fecha y hora, o de forma repetida, según una expresión cron de cinco campos: minuto, hora, día del mes, mes y día de la semana. Ambas se interpretan en la zona horaria IANA de la programación, como `Europe/Madrid` (`UTC` si no se indica). Como en cron, cuando se restringen a la vez el día del mes y el de la semana, cuenta el día que cumpla cualquiera de los dos.

El cambio de hora funciona como en cron:

| Horario | Cuando cambian los relojes |
|---|---|
| Horas fijas, como `30 2 * * *` | Una hora que se salta se ejecuta tras el salto (las 02:30 pasan a las 03:30), y una hora repetida se ejecuta una sola vez |
| Cada hora, como `*/15 * * * *` | Sigue el tiempo real, así que se mantiene el intervalo entre ejecuciones |

Antes de guardarla se pueden ver sus tres próximas ejecuciones.

Una programación deshabilitada no se ejecuta. Una de una sola vez se deshabilita sola después de ejecutarse. Si el servicio estaba caído cuando tocaba, se ejecuta una vez al volver, no una por cada vez que faltó. Una programación nunca se ejecuta dos veces a la vez.

## Webhooks {#webhooks}

Una programación de webhook envía una petición HTTP: método, URL, cabeceras y cuerpo. Tiene éxito cuando la respuesta es un 2xx. Se puede reintentar hasta tres veces tras un error de conexión, un tiempo agotado, un 429 o un 5xx. Se permiten direcciones internas de tu red.

Una cabecera marcada como **secreta** se guarda cifrada y nunca se devuelve ni se escribe en un log. Al editar, una cabecera secreta enviada sin valor conserva el guardado, salvo que la URL pase a otro host, puerto o esquema: entonces hay que enviar su valor otra vez. Si una redirección lleva a otro host, puerto o esquema, las cabeceras secretas y de credenciales no se envían allí.

> Un secreto se envía a la URL que tenga la programación. Quien puede editarla puede apuntarla a otro sitio y recibirlo, y solo pueden los administradores. La URL y el cuerpo no se cifran: pon las claves en cabeceras secretas.

## Comandos {#commands}

Una programación de comando ejecuta una línea de bash, o un script `.sh` subido, con argumentos. Los scripts se guardan en la base de datos, así que una copia de seguridad los incluye, y no se puede eliminar un script que una programación esté usando.

Los comandos se ejecutan en el **ejecutor**, un contenedor aparte que está apagado hasta que [lo enciendes](/docs/server/configuration#hooks). Tiene `bash`, `curl`, `wget`, `jq`, `git`, `rsync`, `ssh`, `zip`, `unzip`, `gzip` y `python3`. No puede llegar a la base de datos ni a los demás servicios, no tiene ninguno de sus secretos, corre sin privilegios y solo puede escribir en un directorio temporal que no sobrevive a un reinicio.

```mermaid
flowchart LR
    api["cerebro-hooks"] -->|"trabajo, por HTTP"| runner["ejecutor"]
    api --> db[("PostgreSQL")]
    api -->|"webhooks"| out["Otros sistemas"]
    runner --> out
```

Cada ejecución tiene un tiempo límite que termina todos los procesos que inició, y conserva el final de su salida. Un comando nunca se reintenta, porque ejecutarlo dos veces puede no ser seguro. Una programación de este tipo se puede guardar con el ejecutor apagado; sus ejecuciones fallan hasta que esté encendido.

> El ejecutor tiene acceso a internet y a tu red. Los trabajos que corren a la vez comparten usuario, así que uno puede ver los archivos de otro. Trata un script como código que se ejecuta en tu servidor.

## Ejecuciones {#runs}

Cada ejecución registra cuándo empezó y terminó, si tuvo éxito, el estado HTTP o el código de salida, el final de la respuesta o de la salida y el error. De cada programación solo se guardan las últimas 50. Una ejecución interrumpida por un reinicio queda marcada como fallida.

Una programación guardada se puede ejecutar en cualquier momento sin cambiar su horario, y una definición se puede probar una vez antes de guardarla.

Las mismas operaciones están en el portal web, en sus [pantallas de programaciones](/docs/web-portal/schedules), en la API, en la línea de comandos (`cerebro hooks`) y como herramientas para un [asistente](/docs/agents/connect).
