# Pantallas de flujos {#flow-screens}

Define flujos, mira sus diagramas y sigue sus ejecuciones.

## Categorías {#categories}

**Flujos › Categorías** agrupa los flujos. Cada categoría tiene un código, como `OPS`, que es el prefijo de los códigos de sus flujos (`OPS-1`, `OPS-2`); un código que des al guardar un flujo tiene que tener esa forma. El código y el identificador no se pueden cambiar después. Solo un administrador puede eliminar una categoría, junto con sus flujos y ejecuciones. La vista de tabla se ordena por sus columnas, incluida **Peso**.

**Archivar** saca una categoría y sus flujos de las listas; en ella no se agregan, cambian ni inician flujos, y las ejecuciones en curso siguen. **Archivadas**, arriba de la lista, muestra las archivadas con **Restaurar**. Solo quien la creó o un administrador puede hacerlo.

## Exportar e importar una categoría {#export-and-import-a-category}

En el panel de una categoría, **Exportar** descarga su `.zip`. **Importar**, junto a **Nueva categoría**, abre un panel: eliges el `.zip`, ves qué flujos son nuevos, cuáles ya están y cuáles no se pueden importar, cambias el nombre o el identificador si quieres (un identificador que ya existe añade a esa categoría), eliges si omitir o reemplazar los que ya están y confirmas. Nada cambia hasta que confirmas. Consulta [qué lleva el archivo y quién puede importarlo](/docs/concepts/categories#export-and-import).

## La lista de flujos {#the-flow-list}

**Flujos › Flujos** se puede buscar por nombre, código o descripción y filtrar por categoría. **Archivados** lista los flujos archivados uno a uno, cada uno con **Restaurar**.

**Nuevo flujo** parte de una plantilla en [YAML](/docs/concepts/yaml-reference). Puedes escribir, pegar o arrastrar un archivo `.yaml`, y **Validar** antes de crearlo.

## Un flujo {#a-flow}

La pestaña de un flujo lo muestra como **Diagrama** o como **YAML**.

- El diagrama se puede mover, acercar y ver en pantalla completa, y exportar como PNG, SVG, PDF o código Mermaid.
- A un lado están sus pasos, sus detalles, un enlace a sus ejecuciones y sus versiones.
- **Documentos relacionados** lista los documentos que el flujo referencia. Si uno todavía no existe, puedes subirlo desde ahí.

**Editar** guarda una versión nueva; las ejecuciones en curso conservan la versión con la que empezaron. **Archivar** lo conserva pero lo saca de las listas, y no se edita ni se inicia hasta que lo **Restaures**; solo puede hacerlo quien lo creó o un administrador. **Eliminar** borra el flujo con sus versiones y ejecuciones.

## Ejecuciones {#runs}

**Flujos › Ejecuciones** lista las ejecuciones con su estado, paso actual, inicio y duración. Puedes buscar por flujo o id de ejecución, filtrar por categoría y estado, o ver solo las que están **Por aprobar**.

Al seleccionar una ejecución se ven su paso actual, la pregunta de su punto de control y su línea de tiempo.

> El portal solo muestra las ejecuciones. Avanzar, aprobar, rechazar y abortar lo hace un asistente a través de [MCP](/docs/agents/flow-tools#running-a-flow).
