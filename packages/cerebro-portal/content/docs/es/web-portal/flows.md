# Pantallas de flujos {#flow-screens}

Define flujos, mira sus diagramas y sigue sus ejecuciones.

## Categorías {#categories}

**Flujos › Categorías** agrupa los flujos. Cada categoría tiene un código, como `OPS`, que es el prefijo de los códigos de sus flujos (`OPS-1`, `OPS-2`); un código que des al guardar un flujo tiene que tener esa forma. El código y el identificador no se pueden cambiar después. Solo un administrador puede eliminar una categoría, junto con sus flujos y ejecuciones.

## La lista de flujos {#the-flow-list}

**Flujos › Flujos** se puede buscar por nombre, código o descripción y filtrar por categoría.

**Nuevo flujo** parte de una plantilla en [YAML](/docs/concepts/yaml-reference). Puedes escribir, pegar o arrastrar un archivo `.yaml`, y **Validar** antes de crearlo.

## Un flujo {#a-flow}

La pestaña de un flujo lo muestra como **Diagrama** o como **YAML**.

- El diagrama se puede mover, acercar y ver en pantalla completa, y exportar como PNG, SVG, PDF o código Mermaid.
- A un lado están sus pasos, sus detalles, un enlace a sus ejecuciones y sus versiones.
- **Documentos relacionados** lista los documentos que el flujo referencia. Si uno todavía no existe, puedes subirlo desde ahí.

**Editar** guarda una versión nueva; las ejecuciones en curso conservan la versión con la que empezaron. **Eliminar** borra el flujo con sus versiones y ejecuciones.

## Ejecuciones {#runs}

**Flujos › Ejecuciones** lista las ejecuciones con su estado, paso actual, inicio y duración. Puedes buscar por flujo o id de ejecución, filtrar por categoría y estado, o ver solo las que están **Por aprobar**.

Al seleccionar una ejecución se ven su paso actual, la pregunta de su punto de control y su línea de tiempo.

> El portal solo muestra las ejecuciones. Avanzar, aprobar, rechazar y abortar lo hace un asistente a través de [MCP](/docs/agents/flow-tools#running-a-flow).
