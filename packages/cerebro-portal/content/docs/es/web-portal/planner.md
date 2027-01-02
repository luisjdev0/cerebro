# Pantallas del planner {#planner-screens}

Sigue [proyectos, etapas y tareas](/docs/concepts/planner) en un tablero. La sección **Planificador** tiene tres pantallas, **Proyectos**, **Mis tareas** y **Cronograma**.

## Proyectos {#projects}

**Planificador › Proyectos** muestra cada proyecto como una tarjeta: las tareas hechas sobre el total, la fecha meta y la etapa actual. Al hacer clic en una tarjeta, el proyecto se abre en su propia pestaña.

**Nuevo proyecto** pide un nombre, un identificador que después no se puede cambiar y, opcionalmente, una descripción, una fecha meta y las primeras etapas, una por línea. En **Memorias y documentos**, **Espacio propio del proyecto** [crea un contexto y una categoría para él](/docs/concepts/planner); **Enlazar unos que ya existen** permite elegirlos, lo que solo los enlaza, y lo que dejes vacío se crea para el proyecto.

El lápiz junto al nombre del proyecto abre un panel lateral para editar esos campos, **Archivarlo** o eliminarlo. Solo pueden quien lo creó o un administrador. Eliminar un proyecto borra también su contexto y categoría propios con todo su contenido: la confirmación muestra cuántas tareas, memorias y documentos son, y cuántos son de otras personas, pide escribir el nombre del proyecto y ofrece **Mejor archivar**. **Archivados**, arriba de la lista, muestra los proyectos archivados con **Restaurar**; sus tableros son de solo lectura.

Cada proyecto muestra su **estado** (Activo, En pausa, Terminado o Cancelado) en la tarjeta y en la tabla. En la tabla se cambia en la misma fila, y las filas se arrastran para ordenarlas a tu gusto; ese orden es solo tuyo y lo siguen las tarjetas. **Estado**, arriba, filtra la lista, y **Vigentes** / **Archivados** separa los archivados.

## Un proyecto {#a-project}

La pestaña de un proyecto tiene su avance y enlaces a su contexto de memoria y a su categoría de documentos. El lápiz abre el panel de edición. **Tablero** y **Etapas** cambian la vista.

## El tablero {#the-board}

Las tareas en cuatro columnas: **Pendiente**, **En curso**, **Bloqueada** y **Hecha**. Los botones de arriba filtran por etapa. **Nueva tarea**, o el **+** de una columna, crea una.

Mueve una tarjeta a otra columna, o arriba y abajo dentro de la suya:

- Con el ratón, arrástrala.
- Con el dedo, mantenla pulsada un momento y después arrástrala.
- Con el teclado, pulsa `Espacio` para cogerla, elige el destino con las flechas y pulsa `Espacio` otra vez. `Escape` cancela.

Al seleccionar una tarjeta, la tarea se abre en un panel lateral: título, descripción, estado, el motivo cuando está bloqueada, etapa, fechas de inicio y límite, y eliminar. Cambiar ahí el estado también mueve la tarjeta. Una tarea sin hacer con la fecha límite pasada, o la hora límite cuando la tiene, se marca como **Vencida**.

Junto a cada fecha hay una hora opcional (**Hora de inicio**, **Hora límite**): déjala vacía para todo el día. Está deshabilitada hasta que haya fecha. Las horas se escriben y se muestran en la zona horaria de tu navegador. La tabla de tareas muestra la hora después de la fecha límite; las tarjetas, las etapas y el Gantt muestran solo fechas.

## Etapas {#stages}

Las etapas en orden, cada una con su avance, estado y fecha meta. Abre una para ver sus tareas. **Nueva etapa** agrega una, y el menú de una etapa le cambia el nombre y las fechas, la sube o la baja, o la elimina con sus tareas. También puedes arrastrar una etapa por su asa.

## Mis tareas {#my-tasks}

## Vista de lista {#list}

Un proyecto tiene la vista **Lista** junto a su tablero, **Mis tareas** cambia entre **Tablero** y **Lista**, y **Proyectos** entre tarjetas y tabla.

En una lista de tareas, el estado se cambia en la misma fila y una fila se mueve con el asa de la izquierda, o con Espacio y las flechas. Dentro de un proyecto ese orden es el del proyecto, el mismo que siguen las columnas del tablero; en **Mis tareas** es solo tuyo. El encabezado de una columna ordena la tabla; un tercer clic, o **Volver al orden manual**, regresa a tu orden. En el celular las filas se ven como tarjetas, sin el asa.

**Planificador › Mis tareas** es el mismo tablero con las tareas de todos los proyectos que ves, cada tarjeta etiquetada con su proyecto. Filtra por **Proyecto** y por **Fecha**: **Vencidas**, **Esta semana** o **Sin fecha**. Las tarjetas se mueven entre columnas y dentro de una. Una columna empieza ordenada por fecha límite; cuando mueves una tarjeta en ella, conserva tu orden, y las tareas nuevas van después. Ese orden es solo tuyo: no cambia el tablero de un proyecto ni lo que ven los demás.

## Cronograma {#timeline}

**Planificador › Cronograma** dibuja las fechas en un mismo eje de tiempo, con una línea roja en el día de hoy. **Proyecto**, **Estado** y **Responsable** lo filtran y **Limpiar filtros** los quita; quedan en la dirección, así que al recargar se conservan. El responsable de una tarea es quien la creó. **Semanas** y **Meses** cambian la escala, y **Hoy** vuelve al día de hoy.

- Con **Todos** los proyectos hay una fila por cada uno: una barra desde su primera etapa o tarea con fecha hasta su última fecha o su meta, rellena según el avance, y un rombo en la fecha meta. Un proyecto atrasado lleva el borde rojo. Despliega una fila para ver sus etapas.
- Con un solo proyecto, sus etapas se despliegan en sus tareas, coloreadas por estado, y la última fila es la meta del proyecto. Una etapa sin fechas propias se dibuja punteada, sobre lo que cubren sus tareas.

**Estado** y **Responsable** deciden qué filas se ven; la barra de un proyecto o de una etapa sigue cubriendo todas sus tareas. Al seleccionar una barra, un nombre o **Sin fechas · poner**, la tarea, etapa o proyecto se abre en el panel lateral, y al volver a seleccionarlo se cierra.

Donde puedes editar, las fechas se cambian arrastrando: la barra mueve las dos, y sus extremos cambian la fecha de inicio o la límite (en una etapa, su inicio y su meta). El rombo de la meta también se mueve. Se guarda al soltar; `Escape` cancela. Con el dedo, mantén pulsada la barra un momento antes, para que deslizar siga desplazando. Con el teclado, abre el elemento y cambia sus fechas en el panel. Los proyectos archivados no se arrastran, y la meta y las etapas de un proyecto solo las mueve quien lo creó o un administrador.
