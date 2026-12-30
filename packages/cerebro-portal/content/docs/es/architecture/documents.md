# Versiones y búsqueda de documentos {#versions-and-search-of-documents}

Lo que hace `cerebro-docs` cuando un documento cambia y cuando alguien busca.

## Versiones {#versions}

```diagram
Cambio :: Reemplazar o editar una sección
↓ una transacción, fila bloqueada
Copia :: Título y contenido anteriores; a document_versions
↓
Escritura :: Contenido nuevo; vector de búsqueda nuevo
```

Una versión es una copia completa, no una diferencia. El historial se puede leer; no hay un endpoint que restaure una versión, así que restauras volviendo a escribir su contenido. Borrar un documento borra sus versiones. Archivarlo solo lo quita de los listados.

## Ediciones parciales {#partial-edits}

Una sección va desde un encabezado hasta el siguiente del mismo nivel o superior. Una edición puede reemplazarla, agregar al final, insertar antes o después, o borrarla. Si el encabezado está repetido, el servicio se niega en lugar de adivinar.

## Documentos movidos {#moved}

Cambiar el slug o la categoría deja una fila en `slug_redirects`, así que la dirección anterior sigue funcionando y dice dónde está ahora el documento. Mira [documentos movidos](/docs/concepts/moved-documents).

## Búsqueda {#search}

Búsqueda de texto completo de PostgreSQL sobre título y contenido, sin distinguir acentos y con raíces de palabras en español. Deben coincidir todas las palabras. Si ninguna coincidencia es total, se devuelven los documentos con al menos la mitad de las palabras con significado. Las comillas, `-palabra` y `or` se respetan tal como se escriben. El buscador del portal también encuentra fragmentos de palabras.
