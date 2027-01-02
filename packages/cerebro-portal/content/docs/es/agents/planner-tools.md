# Herramientas del planner {#planner-tools}

Las herramientas `planner_*`, para seguir [proyectos, etapas y tareas](/docs/concepts/planner).

## Consultar {#looking}

| Herramienta | Qué hace |
|---|---|
| `planner_projects` | En qué va cada proyecto: terminadas sobre el total, etapa actual, bloqueadas y vencidas. Con `project`, sus detalles y etapas |
| `planner_tasks` | Tareas abiertas de un proyecto o de todos, filtradas por `stage`, `status` o `due`. Con `task_id`, una tarea con su descripción |

## Cambiar {#changing}

| Herramienta | Qué hace |
|---|---|
| `planner_create_project` | Crea un proyecto con su propio contexto de memoria y categoría de documentos, opcionalmente con sus `stages` |
| `planner_update_project` | Lo edita, o lo archiva y restaura con `archived` (creador o administrador) |
| `planner_stage` | Agrega, edita, reordena o elimina una etapa (creador o administrador) |
| `planner_add_task` | Agrega una tarea |
| `planner_update_task` | Cambia estado, textos, fechas o etapa; `before_id` reordena la columna |
| `planner_delete` | Elimina para siempre una tarea o un proyecto; un proyecto se lleva su contexto y categoría propios |

Las fechas son de todo el día salvo que digas una hora: entonces `planner_add_task` y `planner_update_task` reciben `start_time` o `due_time` (`HH:MM`) junto con tu zona horaria.

Al trabajar en un proyecto, el asistente busca primero en su [contexto y categoría](/docs/concepts/planner) propios y guarda ahí las decisiones y los documentos del proyecto.

Al empezar una conversación sobre trabajo en curso, `planner_projects` responde a bajo costo en qué va todo. `content_size` también informa cuánto texto guarda el planner.
