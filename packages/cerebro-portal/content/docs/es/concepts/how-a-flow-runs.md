# Cómo se ejecuta un flujo {#how-a-flow-runs}

Un flujo entrega un paso a la vez, para que quien lo sigue no pueda adelantarse ni saltarse un [punto de control](/docs/concepts/checkpoints).

## Iniciar una ejecución {#starting-a-run}

Iniciar un flujo crea una **ejecución** y devuelve solo su primer paso. Nunca hace falta la definición completa para seguirlo.

Si el flujo declara las herramientas que necesita, lo primero que se devuelve es un paso de requisitos: comprobar que las herramientas están, y después continuar.

## Avanzar {#moving-forward}

Después de hacer un paso, el asistente pide el siguiente. En un paso de decisión, indica además qué rama corresponde; el servidor comprueba que sea una de las que el flujo declara.

```
flow_start      -> paso 1
flow_next       -> paso 2 (una decisión)
flow_next "yes" -> paso 3
flow_next       -> completada
```

Algunos pasos se pueden delegar a otros agentes. Los pasos de un mismo grupo paralelo se entregan juntos.

## Cómo termina {#how-it-ends}

- **Completada**: la ejecución llega a un paso terminal.
- **Abortada**: alguien decide no continuar. Es definitivo.
- **Expirada**: una ejecución sin actividad demasiado tiempo, 72 horas salvo que el servidor diga otra cosa, ya no puede avanzar. Inicia una nueva.

## Cambios en un flujo {#changes-to-a-flow}

Guardar un flujo de nuevo crea una versión nueva. Las ejecuciones ya iniciadas conservan la versión con la que empezaron.

## Dónde seguirlo {#where-to-watch}

El portal lista las ejecuciones con su paso actual y su línea de tiempo, y muestra cuáles esperan aprobación. Allí las ejecuciones son de solo lectura, y la línea de comandos solo administra definiciones: un flujo lo ejecuta un asistente a través de MCP.
