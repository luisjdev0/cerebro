# Contextos y desambiguación {#contexts-and-disambiguation}

Un contexto es un espacio aparte para un proyecto, un cliente o un área de tu vida, para que no se mezclen cosas que no tienen relación.

## Contextos {#contexts}

Un contexto tiene un identificador fijo (el slug), un nombre, un tipo como `project`, `domain`, `person` u `org`, y una descripción. La descripción ayuda a distinguir los contextos, así que vale la pena escribirla.

Cualquiera que pueda ver un contexto puede agregarle memorias. Solo quien lo creó, o un administrador, puede editarlo. Solo un administrador puede eliminarlo, y al eliminar uno con memorias se eliminan también.

## Archivar un contexto {#archiving-a-context}

El contexto de un proyecto terminado se puede archivar en lugar de eliminar. Sale de la lista, de las búsquedas que no lo nombran, de la línea de tiempo y de las estadísticas, y no admite memorias nuevas ni cambios. No se pierde nada: si se nombra en una búsqueda, sus memorias siguen apareciendo, y se puede restaurar cuando quieras. Solo quien lo creó o un administrador puede archivarlo o restaurarlo.

## Contextos temporales {#temporary-contexts}

A un contexto para algo que tiene un final, como un evento o un encargo corto, se le puede poner vencimiento: un número de días o una fecha y hora exactas. Desde ese momento se comporta como archivado, con esa fecha como fecha de archivo. No se borra nada ni tiene que ejecutarse nada a esa hora.

Restaurar un contexto vencido lo vuelve permanente. Solo quien lo creó o un administrador puede poner o cambiar su vencimiento.

## Buscar sin nombrar un contexto {#searching-without-naming-a-context}

Cuando una búsqueda no dice en qué contexto mirar, el servidor hace primero una búsqueda amplia y puntúa los contextos encontrados. No usa un modelo de lenguaje para ello.

- Si un contexto destaca con claridad, la búsqueda se limita a él.
- Si ninguno destaca, la respuesta es **ambigua**: en lugar de mezclar resultados, devuelve algunos contextos candidatos con algo de evidencia de cada uno.

El asistente elige según la conversación o te pregunta: "¿Es sobre la tienda en línea o sobre la aplicación móvil?"

## Aprender de la respuesta {#learning-from-the-answer}

Cuando el asistente repite la búsqueda con el contexto que querías, el servidor recuerda esa elección y se inclina por ella en preguntas parecidas. Lo que aprende de tus respuestas es tuyo: no cambia cómo se delimitan las búsquedas de otras personas.
