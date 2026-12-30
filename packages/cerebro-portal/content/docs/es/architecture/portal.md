# El portal y este sitio {#the-portal-and-this-site}

`packages/cerebro-portal` es una sola compilación con dos páginas: el portal web y esta documentación.

## Tecnologías {#stack}

React, TypeScript, Vite y Tailwind. Las pantallas usan componentes de Ixchel y la interfaz de Tabdeck UI (pestañas, barra lateral y búsqueda), incluida como archivo empaquetado en `vendor/`. nginx sirve el resultado como archivos estáticos.

```diagram
Compilación :: index.html; portal web | docs.html; documentación
↓
nginx :: Archivos estáticos; /docs es docs.html, lo demás es el portal
↓
Navegador :: /api/...; mismo origen, token Bearer
```

El portal no tiene servidor propio. Inicia sesión contra `cerebro-auth`, guarda el token de sesión en el navegador y llama a las API como cualquier cliente. En desarrollo, `VITE_GATEWAY_URL` lo apunta a un gateway en funcionamiento.

## El sitio de documentación {#docs-site}

Es público y no usa sesión.

- Las páginas son archivos Markdown, uno por idioma, en `content/docs/en/` y `content/docs/es/`. La lista y el orden de las páginas están en `src/docs/manifest.ts`.
- Una prueba falla cuando falta una página en un idioma, los encabezados no coinciden o un enlace está roto.
- Los diagramas son bloques de texto que dibuja el propio sitio, así que sus palabras se traducen con la página.
- La [referencia de la API](/docs/api/overview) se arma en el navegador a partir del documento OpenAPI de cada servicio. Solo se usa un token si escribes uno para probar una llamada.
