# Portal y sitio de documentación {#portal}

`packages/cerebro-portal` es una sola compilación de Vite con dos páginas: el portal web y este sitio. React, TypeScript, Tailwind y el armazón y los componentes de Tabdeck UI (empaquetado en `vendor/`). No tiene servidor propio.

## Compilación y entrega {#build}

```mermaid
flowchart LR
    a["index.html: src/main.tsx"] --> dist["dist: archivos estáticos"]
    b["docs.html: src/docs/main.tsx"] --> dist
    dist --> nginx["nginx en el contenedor"]
    nginx -->|"/docs y sus rutas"| docsite["docs.html"]
    nginx -->|"todo lo demás"| spa["index.html"]
```

En desarrollo, un middleware de `vite.config.ts` hace la misma reescritura que `nginx.conf`, y `VITE_GATEWAY_URL` apunta `/api` a un gateway en funcionamiento.

## Cabeceras de seguridad {#headers}

`nginx.conf` envía una `Content-Security-Policy` que solo permite scripts, peticiones, fuentes e imágenes del mismo origen (las imágenes también como `data:` y `blob:`, para exportar diagramas) y prohíbe incrustar el sitio en marcos, además de `X-Content-Type-Options`, `X-Frame-Options` y `Referrer-Policy`. Por eso no hay scripts en línea, y una imagen remota de un documento se muestra como un enlace a ella. Un recurso externo nuevo quedaría bloqueado.

## Capas del portal {#layers}

| Carpeta | Función |
|---|---|
| `src/pages/` | Una pantalla por panel |
| `src/components/` | Armazón, pestañas, paneles laterales y editores |
| `src/lib/` | Lógica sin React cuando se puede, cada una con sus pruebas |
| `src/locales/` | Los textos en inglés y español |

`lib/api.ts` es la única capa HTTP y `lib/auth.tsx` guarda la sesión: inicio, temporizador de vencimiento y sincronización entre pestañas del navegador con el evento `storage`.

## Armazón y pestañas {#shell}

`components/Shell.tsx` monta el armazón de Tabdeck UI; solo se monta la pestaña activa. Las reglas son funciones puras en `lib/shell.ts`: qué paneles existen, qué módulo necesita cada uno, cuáles puede ver el usuario y cómo una URL se convierte en pestañas.

```mermaid
flowchart TD
    url["Cambia la URL"] --> visit["visit: calcula el nuevo estado del armazón"]
    visit --> tabs["Abre o activa la pestaña"]
    tabs --> save["Guarda en localStorage cerebro.shell.USUARIO"]
    tabs --> screen["Monta la pantalla de la pestaña activa"]
```

El tablero del planner y la lista ordenable de etapas son componentes de Tabdeck UI (`tabdeck-ui/board`). La pestaña de un proyecto guarda en memoria su vista, el filtro por etapa y el panel abierto.

Como las pestañas inactivas se desmontan, el texto sin guardar vive en `lib/drafts.ts`: mapas en memoria, nunca en el almacenamiento, que se vacían al cerrar sesión, con los secretos aparte. Cerrar una pestaña con borrador, salir de la página o cerrar sesión pregunta antes.

El tema y el idioma se eligen como claro, oscuro o sistema e inglés, español o sistema (`lib/preferences.ts`). Un script pequeño, `public/theme.js`, aplica el tema antes de que cargue la aplicación.

## El sitio de documentación {#docs-site}

- Una página es `content/docs/<idioma>/<sección>/<slug>.md`, listada en `src/docs/manifest.ts`. Las páginas de un idioma se cargan cuando se necesitan.
- `src/docs/docs.test.ts` falla cuando los idiomas difieren en páginas o encabezados, o un enlace o ancla está roto.
- Los diagramas son bloques `mermaid`. `Mermaid.tsx` carga la biblioteca solo en las páginas que tienen uno, lo adapta a claro y oscuro, y permite acercar y arrastrar.
- La [referencia de la API](/docs/api/overview) se genera en el navegador a partir del documento OpenAPI de cada servicio, con los textos en español en `content/docs/es/api-reference.json`.
- El sitio no usa sesión y no importa la API ni las pantallas del portal.
