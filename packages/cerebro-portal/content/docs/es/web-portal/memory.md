# Pantallas de memoria {#memory-screens}

Lee, corrige y agrega lo que recuerdan tus asistentes.

## Registros {#records}

**Memoria › Registros** lista las memorias que puedes ver.

- **Buscar por significado**: escribe lo que buscas. Los resultados se ordenan por relevancia y no necesitan las mismas palabras.
- **Filtros**: contexto, tipo y estado. La lista empieza con las memorias activas; también puedes ver las reemplazadas y las archivadas. El filtro de estado se desactiva mientras buscas.
- **Vence**: la columna dice cuándo deja de aparecer una [memoria de corto plazo](/docs/concepts/memory); queda vacía en las permanentes.
- **Nueva memoria**: contenido, contexto y tipo, y opcionalmente un título, una importancia y la fecha en que ocurrió.

## Una memoria {#a-memory}

Al seleccionar un registro se ven su contenido, importancia, confianza, fechas, fuente y memorias relacionadas. Los vínculos entre memorias se muestran aquí; los crea un asistente a través de MCP.

**Editar** la cambia. Cambiar el contenido crea una versión nueva y conserva la anterior como reemplazada; cambiar solo el título, el tipo, la importancia o la fecha edita la misma memoria.

**Hacer permanente** le quita el vencimiento a una memoria de corto plazo.

**Olvidar** la archiva: deja de aparecer en las búsquedas, pero queda en la base de datos.

## Contextos {#contexts}

**Memoria › Contextos** muestra cada contexto con su tipo y cuántas memorias tiene. Puedes buscarlos, filtrar por tipo y saltar a los registros de uno. En la vista de tabla puedes ordenar por las columnas, incluida **Peso** (la barra de memorias activas).

- **Nuevo contexto**: un nombre, un identificador que no se puede cambiar después, un tipo y una descripción.
- **Editar**: quien creó el contexto o un administrador.
- **Eliminar**: solo administradores. El portal te dice cuántas memorias se eliminarán con él.

**Archivar** saca un contexto de las listas y las búsquedas, y deja de admitir memorias nuevas o cambios; no se borra nada. **Archivados**, arriba de la lista, muestra los archivados con su fecha y **Restaurar**. Solo quien creó el contexto o un administrador puede archivarlo o restaurarlo.

El panel de edición lista además las **Compactaciones** que todavía se pueden deshacer. Compactar lo hace tu asistente, no el portal: pídele «compacta este contexto». **Ver antes y después** muestra cada resumen y las memorias que reemplazó, y **Deshacer** las recupera.

Consulta [contextos y desambiguación](/docs/concepts/contexts).
