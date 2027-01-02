# Motor de flujos {#flow-engine}

Cómo `cerebro-flows` valida un flujo y lo recorre un paso a la vez. Código: `schema.py`, `engine.py`, `api.py`, `diagram.py`. Tablas: [modelo de datos de flujos](/docs/architecture/data-flows).

## El YAML {#yaml}

`validate_flow_yaml` lo interpreta con un cargador en el que solo `true` y `false` son booleanos (así `yes` y `no` siguen siendo texto) hacia `FlowDefinitionSchema`, que prohíbe campos desconocidos.

| Parte | Contenido |
|---|---|
| `metadata`, `input`, `output` | Descripción del flujo |
| `entry` | Id del primer paso |
| `procedure` | Los pasos |
| `rules`, `execution_policy` | Se declaran en el archivo, el motor no las hace cumplir ni las envía con los pasos |
| `tools` | Herramientas que quien llama debe tener antes de empezar |

Un paso tiene `id`, `type` (`task`, `decision` o `delegate`), `description`, y `next`, `branches` o `terminal`, además de `checkpoint` (`required`, `prompt`, `on_reject`), `tools_allowed` y `delegate` (`agent_type`, `prompt_ref`, `parallel_group`) opcionales. La validación revisa la forma de cada tipo, ids únicos, que `entry` y cada destino existan, que los pasos de un grupo paralelo compartan `next`, que las reglas apunten a pasos existentes y que haya al menos un paso terminal. No revisa alcanzabilidad ni ciclos. `POST /flows/validate` devuelve los errores sin guardar.

El YAML que envía quien llama (validar, crear, actualizar) pasa antes por `validate_submitted_flow_yaml`: como máximo 256 KB y 64 niveles de anidamiento, y sin anclas ni alias (422). Las definiciones guardadas se leen sin estos límites. En el diagrama, el texto del flujo se escapa como entidades de Mermaid, así que se muestra literal, y el portal solo admite formato de texto en las etiquetas (`lib/mermaidConfig.ts`). Un `metadata.name` enviado admite hasta 500 caracteres y `metadata.description` hasta 10,000. Un listado completo o un historial de versiones con más de un elemento se corta en 5,000,000 de caracteres de YAML (413: usa `view=summary`). Un código dado a `POST /flows` debe ser `<código de la categoría>-<número>`, así ninguna categoría puede ocupar los códigos de otra; los flujos guardados antes conservan el suyo.

## Dónde está el estado {#state}

| Almacén | Guarda |
|---|---|
| `flow_definitions`, `flow_definition_versions` | El YAML, una fila por versión |
| `flow_runs` | Qué versión usa una ejecución y su estado |
| `flow_run_events` | La bitácora, escrita en cada transición |
| Redis `flow_run:<run_id>` | El puntero: paso actual y aprobación del punto de control, con TTL |

Una ejecución queda fijada a la versión con la que empezó: editar el flujo no cambia las ejecuciones en curso. La definición se lee e interpreta de nuevo en cada paso.

## Una ejecución {#run}

```mermaid
stateDiagram-v2
    [*] --> Requisitos : el flujo lista herramientas
    [*] --> Paso : sin herramientas
    Requisitos --> Paso : next
    Paso --> Paso : next o decisión
    Paso --> Esperando : control
    Esperando --> Paso : approve, o reject a on_reject
    Paso --> Completada : paso terminal
    Paso --> Vencida : TTL sin actividad
    Paso --> Abortada : abort
    Vencida --> Abortada : abort
    Completada --> [*]
    Abortada --> [*]
```

`Esperando` no se guarda como estado: la fila sigue `in_progress` y el listado deduce `awaiting_approval` a partir del paso. `Vencida` es igual: la fila dice `in_progress` pero el puntero ya no está, así que nadie puede avanzarla, solo abortarla. El TTL es `FLOW_RUN_TTL_HOURS` (72) desde la última actividad.

```mermaid
sequenceDiagram
    participant C as Quien llama
    participant F as cerebro-flows
    participant R as Redis
    participant P as PostgreSQL
    C->>F: POST /flows/CODE/start
    F->>P: inserta flow_runs
    F->>R: guarda el puntero
    F-->>C: run_id y primer paso
    C->>F: POST /runs/ID/next
    F-->>C: 409 mientras haya un punto de control requerido pendiente
    C->>F: POST /runs/ID/approve
    F->>R: marca aprobado
    C->>F: POST /runs/ID/next con decisión
    F->>P: inserta evento
    F->>R: mueve el puntero
    F-->>C: siguiente paso
```

## Reglas del motor {#rules}

- Cuando el flujo lista `tools`, el primer paso es el sintético `__prerequisites__`, que pide confirmar que se tienen.
- Un paso `decision` necesita una de sus `branches`, o responde 422.
- Llegar a un paso terminal completa la ejecución, borra el puntero y devuelve ese paso con `status: "completed"`.
- Un paso con `parallel_group` devuelve todos los pasos del grupo a la vez; el puntero conserva el que era el destino.
- Leer una ejecución (`get_run_state`) devuelve un solo paso, también dentro de un grupo paralelo.
- Rechazar un punto de control registra el motivo y entra en `on_reject`.
- El motor revela los pasos; quien llama los ejecuta. Aprobar es otra llamada con el mismo token, así que lo que hace cumplir una decisión humana es que el cliente le pregunte a la persona.
- Un solo cambio de una ejecución a la vez: avanzar, aprobar, rechazar y abortar toman un bloqueo en Redis (`flow_lock:<run_id>`, `_exclusive` en `engine.py`). Una segunda llamada mientras está tomado recibe 409; no se encola, porque actuaría sobre un paso que quien llama nunca vio.

## Códigos y diagrama {#codes}

Un flujo recibe un código formado por el código de su categoría y un número (el mayor sufijo más uno, con la categoría bloqueada), o el que se indique. `GET /flows/{code}/diagram` devuelve el procedimiento como Mermaid (`diagram.py`).
