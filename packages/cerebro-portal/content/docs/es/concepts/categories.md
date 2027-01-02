# Categorías: archivadas, ocultas, bloqueadas {#categories-archived-hidden-locked}

Cada documento vive en una categoría. Las categorías se pueden ocultar y bloquear; los documentos se pueden archivar.

## Categorías {#categories}

Una categoría tiene un slug, un nombre y una descripción. Cualquiera que tenga permiso para usarla puede agregarle documentos. Solo quien la creó o un administrador puede renombrarla o editarla, y solo un administrador puede eliminarla.

## Exportar e importar {#export-and-import}

Una categoría, de documentos o de flujos, se puede sacar como un solo `.zip` y meterlo en esta o en otra instancia. Lleva `category.json` (slug, nombre, descripción y visibilidad de la categoría, y la lista de elementos) y un archivo Markdown por documento, o un YAML por flujo, así que se lee sin cerebro. Solo va la versión actual de cada elemento: sin historial, sin archivados y sin ejecuciones. No se incluyen los documentos de otras categorías que se referencien.

- **Exportar** se lleva lo que puedes leer.
- **Importar** requiere permiso de escritura en la categoría de destino. Los elementos van a la categoría con el identificador del archivo, o el que indiques; si no existe se crea, y una existente no se modifica. Lo importado es tuyo.
- Los elementos que la categoría ya tiene se **omiten**, o se **reemplazan** si lo pides y son tuyos (o eres administrador). Un documento reemplazado conserva el contenido anterior en su historial; un flujo reemplazado recibe una versión nueva.
- Un flujo conserva su número y toma el prefijo de código de la categoría de destino. Un código que pertenece a un flujo de otra categoría se informa y no se importa.
- Lo que no se puede importar se lista con su motivo, y el resto se guarda junto.

El archivo puede pesar como máximo 15 MB, con hasta 2,000 documentos (4 MB cada uno, 50 MB en total) o 500 flujos (1 MB cada uno, 10 MB en total).

## Documentos archivados {#archived-documents}

Un documento archivado sale de las listas y las búsquedas, pero se puede abrir por su dirección y desarchivar en cualquier momento.

## Categorías y flujos archivados {#archived-categories-and-flows}

Se puede archivar una categoría entera, de documentos o de flujos, y también un flujo suelto. Lo archivado sale de las listas, las búsquedas y las estadísticas, y no se puede crear ni editar dentro, pero se abre igual por su dirección, y nombrar la categoría sigue mostrando lo que contiene. Un flujo archivado no admite ejecuciones nuevas; las que están en curso se pueden terminar o abortar. Una categoría la archiva y restaura quien la creó o un administrador; un flujo suelto, quien pueda editarlo.

## Categorías ocultas {#hidden-categories}

Una categoría oculta no aparece en la lista de categorías ni en las búsquedas generales. Sus documentos los puede abrir quien conozca la dirección exacta y tenga permiso. Sirve para material de apoyo, como los prompts que usa un flujo.

El portal muestra las categorías ocultas cuando filtras por ellas, y se pueden volver visibles.

## Categorías bloqueadas {#locked-categories}

Una categoría bloqueada es una categoría oculta que nunca puede volver a mostrarse. Solo se puede bloquear al crearla, y no hay forma de deshacerlo.

> Ocultar no es control de acceso. Para dejar a alguien fuera de una categoría, limita las categorías que puede usar su [token o grupo](/docs/concepts/users-groups-tokens).
