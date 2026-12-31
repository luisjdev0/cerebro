# Hooks {#hooks}

Un hook es algo que el servidor hace según una programación, sin que nadie lo pida en ese momento: llama a un webhook, o ejecuta un comando o un script de shell.

Los hooks son solo para administradores, también para leerlos: el token raíz, o un usuario o token con nivel `admin`. Un token limitado a otros módulos se rechaza. Cambiar o ejecutar un hook necesita además el permiso `write`.

## Programación {#schedule}

Un hook se ejecuta una sola vez, en una fecha y hora, o de forma repetida, según una expresión cron de cinco campos: minuto, hora, día del mes, mes y día de la semana. Ambas se interpretan en la zona horaria IANA del hook, como `Europe/Madrid` (`UTC` si no se indica). Como en cron, cuando se restringen a la vez el día del mes y el de la semana, cuenta el día que cumpla cualquiera de los dos.

El cambio de hora funciona como en cron:

| Programación | Cuando cambian los relojes |
|---|---|
| Horas fijas, como `30 2 * * *` | Una hora que se salta se ejecuta tras el salto (las 02:30 pasan a las 03:30), y una hora repetida se ejecuta una sola vez |
| Cada hora, como `*/15 * * * *` | Sigue el tiempo real, así que se mantiene el intervalo entre ejecuciones |

Una programación se puede previsualizar antes de guardarla: sus tres próximas ejecuciones.

Un hook deshabilitado no se ejecuta según su programación. Un hook de una sola vez se deshabilita solo después de ejecutarse. Si el servicio estaba caído cuando tocaba un hook, se ejecuta una vez al volver, no una por cada vez que faltó. Un hook nunca se ejecuta dos veces a la vez.

## Webhooks {#webhooks}

Un hook de webhook envía una petición HTTP: método, URL, cabeceras y cuerpo. Tiene éxito cuando la respuesta es un 2xx. Se puede reintentar hasta tres veces tras un error de conexión, un tiempo agotado, un 429 o un 5xx. Se permiten direcciones internas de tu red.

Una cabecera marcada como **secreta** se guarda cifrada y nunca se devuelve ni se escribe en un log. Al editar un hook, una cabecera secreta enviada sin valor conserva el guardado, salvo que la URL pase a otro host, puerto o esquema: entonces hay que enviar su valor otra vez. Si una redirección lleva a otro host, puerto o esquema, las cabeceras secretas y de credenciales no se envían allí.

> Un secreto se envía a la URL que tenga el hook. Quien puede editar un hook puede apuntarlo a otro sitio y recibirlo, y solo pueden los administradores. La URL y el cuerpo no se cifran: pon las claves en cabeceras secretas.

## Comandos {#commands}

Un hook de comando ejecuta una línea de bash, o un script `.sh` subido, con argumentos. Los scripts se guardan en la base de datos, así que una copia de seguridad los incluye, y no se puede eliminar un script que un hook esté usando.

Los comandos se ejecutan en el **ejecutor**, un contenedor aparte que está apagado hasta que [lo enciendes](/docs/server/configuration#hooks). Tiene `bash`, `curl`, `wget`, `jq`, `git`, `rsync`, `ssh`, `zip`, `unzip`, `gzip` y `python3`. No puede llegar a la base de datos ni a los demás servicios, no tiene ninguno de sus secretos, corre sin privilegios y solo puede escribir en un directorio temporal que no sobrevive a un reinicio.

```mermaid
flowchart LR
    api["cerebro-hooks"] -->|"trabajo, por HTTP"| runner["ejecutor"]
    api --> db[("PostgreSQL")]
    api -->|"webhooks"| out["Otros sistemas"]
    runner --> out
```

Cada ejecución tiene un tiempo límite que termina todos los procesos que inició, y conserva el final de su salida. Un comando nunca se reintenta, porque ejecutarlo dos veces puede no ser seguro. Un hook de este tipo se puede guardar con el ejecutor apagado; sus ejecuciones fallan hasta que esté encendido.

> El ejecutor tiene acceso a internet y a tu red. Los trabajos que corren a la vez comparten usuario, así que uno puede ver los archivos de otro. Trata un script como código que se ejecuta en tu servidor.

## Ejecuciones {#runs}

Cada ejecución registra cuándo empezó y terminó, si tuvo éxito, el estado HTTP o el código de salida, el final de la respuesta o de la salida y el error. De cada hook solo se guardan las últimas 50. Una ejecución interrumpida por un reinicio queda marcada como fallida.

Un hook guardado se puede ejecutar en cualquier momento sin cambiar su programación, y una definición se puede probar una vez antes de guardarla.

Las mismas operaciones están en la API, en la línea de comandos (`cerebro hooks`) y como herramientas para un [asistente](/docs/agents/connect). El portal web todavía no tiene pantallas de hooks.
