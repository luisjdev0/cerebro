# El motor de flujos {#the-flow-engine}

Un flujo es un grafo de pasos escrito en YAML. El motor entrega a una ejecución un paso a la vez, así que quien lo sigue no puede adelantarse ni saltarse pasos.

## Dónde está el estado {#state}

```diagram
PostgreSQL :: Definiciones; todas las versiones | Ejecuciones; versión y resultado | Eventos; historial completo
Redis :: Puntero; paso actual de cada ejecución en curso
```

La definición se lee de PostgreSQL en cada paso. Redis solo guarda el puntero, que vence tras 72 horas sin actividad (`FLOW_RUN_TTL_HOURS`); el historial se conserva. Redis escribe en disco, así que los punteros sobreviven a un reinicio.

## Una ejecución {#run}

```diagram
Inicio :: Se crea la ejecución; versión actual fijada
↓
Requisitos :: Solo si el flujo enumera herramientas
↓
Paso :: Tarea | Decisión; elegir una rama | Delegar; quizá en paralelo
↓ siguiente
¿Punto de control? :: Aprobar; continúa | Rechazar; va a on_reject
↓
Fin :: Completada | Abortada
```

Un paso con un punto de control obligatorio no avanza hasta que se aprueba o se rechaza. Los pasos de un mismo `parallel_group` se entregan juntos. Una ejecución conserva la versión con la que empezó, aunque el flujo se edite mientras tanto.

## Validación {#validation}

Una definición se revisa al guardarla: se rechazan los campos desconocidos, los ids repetidos, las referencias a pasos que no existen y los flujos sin final, con el motivo exacto. Mira la [referencia de YAML](/docs/concepts/yaml-reference).

El motor no ejecuta nada. Le dice a quien llama qué hacer, y quien llama, normalmente un modelo, lo hace con sus propias herramientas.
