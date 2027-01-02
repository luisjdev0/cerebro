# Pantallas de documentos {#document-screens}

Escribe, importa, lee y edita documentos y sus categorías.

## Categorías {#categories}

**Documentos › Categorías** muestra cada categoría con su número de documentos. Filtra por todas, visibles u ocultas. En la vista de tabla se ordena por sus columnas, incluida **Peso**.

Una categoría nueva tiene un nombre, un identificador que no se puede cambiar después, una descripción y la opción **Oculta de las listas normales**. Quien la creó o un administrador puede editarla, y solo un administrador puede eliminarla, junto con sus documentos. Una [categoría bloqueada](/docs/concepts/categories#locked-categories) no se puede crear desde el portal.

**Archivar** saca una categoría y sus documentos de las listas y las búsquedas, y deja de admitir documentos nuevos o cambios. **Archivadas**, arriba de la lista, muestra las archivadas con su fecha y **Restaurar**. Solo quien la creó o un administrador puede hacerlo.

## Exportar e importar una categoría {#export-and-import-a-category}

En el panel de una categoría, **Exportar** descarga su `.zip`. **Importar**, junto a **Nueva categoría**, abre un panel: eliges el `.zip`, ves qué documentos son nuevos, cuáles ya están y cuáles no se pueden importar, cambias el nombre o el identificador si quieres (un identificador que ya existe añade a esa categoría), eliges si omitir o reemplazar los que ya están y confirmas. Nada cambia hasta que confirmas. Consulta [qué lleva el archivo y quién puede importarlo](/docs/concepts/categories#export-and-import).

## La lista de documentos {#the-document-list}

**Documentos › Documentos** tiene un cuadro de búsqueda y filtros por categoría y por estado: activo, archivado o cualquiera. Al seleccionar un documento se abre en su propia pestaña.

## Documento nuevo {#new-document}

**Nuevo documento** abre un panel donde puedes escribir en Markdown, con vista previa. **Abrir en una pestaña** continúa en una pestaña completa y conserva lo que escribiste.

También puedes arrastrar archivos `.md` o `.txt`, de hasta 2 MB cada uno:

- Un archivo rellena el formulario, para que lo revises antes de crearlo.
- Varios archivos se importan como un lote a una categoría. El título es el primer `# encabezado` o el nombre del archivo, y el identificador sale del nombre del archivo. Eliges si omitir o actualizar los que ya existen.

## Leer y editar {#reading-and-editing}

La pestaña de un documento muestra el texto como **Vista previa** o como **Markdown**, con botones para copiarlo o descargarlo. A un lado están su índice, sus detalles y sus versiones; al seleccionar una versión antigua se muestra.

El portal no carga nada de otros sitios: una imagen con una dirección remota se muestra como un enlace a ella.

**Editar** cambia el título, la categoría y el contenido, y guarda una versión nueva. Cambiar la categoría [mueve el documento](/docs/concepts/moved-documents).

**Archivar** lo saca de las listas y las búsquedas, y **Restaurar** lo devuelve. **Eliminar** lo borra con todo su historial y no se puede deshacer.
