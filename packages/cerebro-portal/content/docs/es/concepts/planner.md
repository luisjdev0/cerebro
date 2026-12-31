# Proyectos, etapas y tareas {#projects-stages-and-tasks}

El planner lleva el control del trabajo que dura más que una conversación: qué tiene que lograr cada proyecto y en qué va.

## Proyectos {#projects}

Un proyecto tiene un slug que nunca cambia, un nombre, una descripción y, opcionalmente, una fecha objetivo. Puede nombrar un contexto de memoria y una categoría de documentos; son solo referencias, así que no se copia nada y el planner no los lee.

Solo su creador o un administrador pueden editar, archivar o eliminar un proyecto y cambiar sus etapas. Archivarlo lo oculta junto con sus tareas de los listados y los deja en solo lectura, sin eliminar nada; se puede restaurar.

## Etapas {#stages}

Las etapas son las partes ordenadas de un proyecto, cada una con fecha de inicio y fecha objetivo opcionales. Su estado se calcula a partir de sus tareas:

| Estado | Cuándo |
|---|---|
| Terminada | Tiene tareas y todas están terminadas |
| En curso | Alguna tarea está en curso, bloqueada o terminada |
| Pendiente | En cualquier otro caso |

La etapa actual de un proyecto es la primera que no está terminada.

## Tareas {#tasks}

Una tarea tiene título, descripción, estado (`pending`, `in_progress`, `blocked` con su motivo, o `done`), fechas de inicio y límite opcionales y un lugar en su columna del tablero. Cualquiera que pueda usar el proyecto puede agregar tareas; quién ve y cambia cada una depende de [quién es su propietario](/docs/concepts/roles).

El avance es la cantidad de tareas terminadas sobre el total, para un proyecto y para cada etapa.

## Vistas {#views}

| Vista | Qué muestra |
|---|---|
| Proyectos | Cada proyecto con su avance, etapa actual y tareas bloqueadas y vencidas |
| Tablero | Las tareas de un proyecto en una columna por estado |
| Etapas | Las etapas de un proyecto, cada una con sus tareas |
| Tareas | Las tareas de todos los proyectos, filtradas por proyecto, estado o fecha límite |

Las mismas vistas están en el [portal web](/docs/web-portal/planner), para un [asistente](/docs/agents/planner-tools) y en la [línea de comandos](/docs/cli/planner).
