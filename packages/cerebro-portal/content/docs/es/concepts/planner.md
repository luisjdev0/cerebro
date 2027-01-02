# Proyectos, etapas y tareas {#projects-stages-and-tasks}

El planner lleva el control del trabajo que dura más que una conversación: qué tiene que lograr cada proyecto y en qué va.

## Proyectos {#projects}

Un proyecto tiene un slug que nunca cambia, un nombre, una descripción y, opcionalmente, una fecha objetivo.

Solo su creador o un administrador pueden editar, archivar o eliminar un proyecto y cambiar sus etapas. Archivarlo lo oculta junto con sus tareas de los listados y los deja en solo lectura, sin eliminar nada; se puede restaurar.

Un proyecto tiene además un **estado**: activo (por defecto), en pausa, terminado o cancelado. Dice en qué va el proyecto y no oculta ni bloquea nada. Solo lo cambia quien puede editar el proyecto. Cada persona puede también ordenar su propia lista de proyectos, sin cambiar lo que ven los demás.

## Su contexto de memoria y su categoría de documentos {#its-memory-context-and-document-category}

Un proyecto se crea con su propio [contexto de memoria](/docs/concepts/contexts) y su propia [categoría de documentos](/docs/concepts/categories), con su nombre, para que sus decisiones y documentos vivan con él. Su slug es el del proyecto, con `-2`, `-3` y así sucesivamente si ya está ocupado: nunca se adopta uno existente.

Al crear un proyecto puedes nombrar en su lugar un contexto o categoría existentes que puedas ver. Eso es solo un enlace: conserva sus propios permisos y no le pasa nada cuando el proyecto se archiva o se elimina.

Los que son propios del proyecto lo siguen:

- **Acceso.** Quien puede usar el proyecto tiene [acceso completo](/docs/concepts/roles#project-spaces) dentro de ellos.
- **Archivar** el proyecto los archiva, y restaurarlo los restaura.
- **Eliminar** el proyecto los borra definitivamente, con cada recuerdo, cada documento y su historial, incluido lo que escribieron otras personas. El planner informa cuánto es antes de que confirmes, y se niega a eliminar un proyecto con tareas o contenido si no lo fuerzas.
- No se pueden archivar ni eliminar por separado, cambiar a otro slug, ponerles caducidad ni reemplazarlos en el proyecto. Su nombre y descripción sí se pueden editar.

Los proyectos que ya existían conservan su contexto y categoría como enlaces.

## Etapas {#stages}

Las etapas son las partes ordenadas de un proyecto, cada una con fecha de inicio y fecha objetivo opcionales. Su estado se calcula a partir de sus tareas:

| Estado | Cuándo |
|---|---|
| Terminada | Tiene tareas y todas están terminadas |
| En curso | Alguna tarea está en curso, bloqueada o terminada |
| Pendiente | En cualquier otro caso |

La etapa actual de un proyecto es la primera que no está terminada.

## Tareas {#tasks}

Una tarea tiene título, descripción, estado (`pending`, `in_progress`, `blocked` con su motivo, o `done`), fechas de inicio y límite opcionales, cada una con una hora opcional, y un lugar en su columna del tablero. Cualquiera que pueda usar el proyecto puede agregar tareas; quién ve y cambia cada una depende de [quién es su propietario](/docs/concepts/roles).

Una fecha sin hora significa todo el día. Una hora necesita su fecha y una zona horaria IANA, compartida por las dos horas de la tarea; al borrar una fecha se borra su hora. Una tarea con hora límite está vencida cuando pasa ese momento; sin hora, desde el día siguiente.

El avance es la cantidad de tareas terminadas sobre el total, para un proyecto y para cada etapa.

## Vistas {#views}

| Vista | Qué muestra |
|---|---|
| Proyectos | Cada proyecto con su avance, etapa actual y tareas bloqueadas y vencidas |
| Tablero | Las tareas de un proyecto en una columna por estado |
| Etapas | Las etapas de un proyecto, cada una con sus tareas |
| Tareas | Las tareas de todos los proyectos, filtradas por proyecto, estado o fecha límite |

Las mismas vistas están en el [portal web](/docs/web-portal/planner), para un [asistente](/docs/agents/planner-tools) y en la [línea de comandos](/docs/cli/planner).
