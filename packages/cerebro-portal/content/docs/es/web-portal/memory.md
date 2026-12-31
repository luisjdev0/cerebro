# Pantallas de memoria {#memory-screens}

Lee, corrige y agrega lo que recuerdan tus asistentes.

## Registros {#records}

**Memoria › Registros** lista las memorias que puedes ver.

- **Buscar por significado**: escribe lo que buscas. Los resultados se ordenan por relevancia y no necesitan las mismas palabras.
- **Filtros**: contexto, tipo y estado. La lista empieza con las memorias activas; también puedes ver las reemplazadas y las archivadas. El filtro de estado se desactiva mientras buscas.
- **Vence**: la columna dice cuándo deja de aparecer una [memoria de corto plazo](/docs/concepts/memory); queda vacía en las permanentes.
- **Nueva memoria**: contenido, contexto y tipo, y opcionalmente un título, una importancia, la fecha en que ocurrió y un [vencimiento](#expiry).

## Una memoria {#a-memory}

Al seleccionar un registro se ven su contenido, importancia, confianza, fechas, fuente y memorias relacionadas. Los vínculos entre memorias se muestran aquí; los crea un asistente a través de MCP.

**Editar** la cambia. Cambiar el contenido crea una versión nueva y conserva la anterior como reemplazada; cambiar solo el título, el tipo, la importancia o la fecha edita la misma memoria.

**Hacer permanente** le quita el vencimiento a una memoria de corto plazo.

### Vencimiento {#expiry}

Los formularios de memorias y contextos tienen una lista **Vencimiento**: **Permanente**, **En 1 día**, **En 7 días**, **En 30 días** y **Otro…**, que abre un calendario con hora y minuto, en la zona horaria de tu dispositivo. Al editar algo que ya vence, la lista muestra su fecha; dejarla como está no cambia nada.

**Olvidar** la archiva: deja de aparecer en las búsquedas, pero queda en la base de datos.

## Contextos {#contexts}

**Memoria › Contextos** muestra cada contexto con su tipo y cuántas memorias tiene. Puedes buscarlos, filtrar por tipo y saltar a los registros de uno. En la vista de tabla puedes ordenar por las columnas, incluida **Peso** (la barra de memorias activas).

- **Nuevo contexto**: un nombre, un identificador que no se puede cambiar después, un tipo, una descripción y un [vencimiento](#expiry) si es temporal.
- **Editar**: quien creó el contexto o un administrador, incluido su vencimiento.
- **Eliminar**: solo administradores. El portal te dice cuántas memorias se eliminarán con él.

**Archivar** saca un contexto de las listas y las búsquedas, y deja de admitir memorias nuevas o cambios; no se borra nada. **Archivados**, arriba de la lista, muestra los archivados con su fecha y **Restaurar**. Solo quien creó el contexto o un administrador puede archivarlo o restaurarlo. Un [contexto temporal](/docs/concepts/contexts#temporary-contexts) que venció también aparece aquí, y restaurarlo lo vuelve permanente.

El panel de edición lista además las **Compactaciones** que todavía se pueden deshacer. Compactar lo hace tu asistente, no el portal: pídele «compacta este contexto». **Ver antes y después** muestra cada resumen y las memorias que reemplazó, y **Deshacer** las recupera.

Consulta [contextos y desambiguación](/docs/concepts/contexts).
