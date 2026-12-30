# Estructura del repositorio {#repository-layout}

Un solo repositorio contiene todas las partes. Cada paquete de `packages/` es independiente, con sus propias dependencias y pruebas.

## Carpetas {#folders}

| Carpeta | Qué contiene |
|---|---|
| `packages/` | Los ocho paquetes, descritos abajo |
| `gateway/` | La configuración de Caddy y los scripts de instalación de la línea de comandos |
| `skills/cerebro/` | La skill que enseña a un modelo a usar las herramientas MCP |
| `scripts/` | Utilidades del repositorio, como el generador de la colección de Postman |
| `docs/` | Los manuales y la colección de Postman |
| `compose.yaml`, `.env.example` | Cómo se ejecuta y configura todo el conjunto |
| `.github/workflows/` | Pruebas y publicación de versiones |

## Paquetes {#packages}

```diagram
Quienes llaman :: cerebro-cli; línea de comandos | cerebro-mcp; servidor MCP
↓ usan
SDK :: cerebro-clients; HTTP, sin lógica de negocio
↓ llama
API :: cerebro-memory | cerebro-docs | cerebro-flows | cerebro-auth
```

`cerebro-portal` va aparte: está escrito en TypeScript y llama a las API por su cuenta.

## Qué puede hacer cada paquete {#boundaries}

| Paquete | Hace | No hace |
|---|---|---|
| `cerebro-memory` | Guarda memorias, las busca y las asigna a un contexto. Es dueño de `cerebro_memory` | Escribir en otros esquemas |
| `cerebro-docs` | Documentos, categorías, versiones y redirecciones. Es dueño de `cerebro_docs` | Escribir en otros esquemas |
| `cerebro-flows` | Valida y ejecuta flujos. Es dueño de `cerebro_flows` y de los punteros en Redis | Ejecutar las herramientas que menciona un paso: eso lo hace quien llama |
| `cerebro-auth` | Usuarios, grupos, tokens, inicio de sesión, OAuth y respaldo. Es dueño de `cerebro_auth` | Estar en el camino de las demás peticiones |
| `cerebro-clients` | Un método por endpoint e informe de errores | Validar, reintentar con criterio propio ni decidir nada |
| `cerebro-mcp` | Convierte llamadas en llamadas del cliente y devuelve resultados pequeños para un modelo | Tener lógica de negocio ni manejar contraseñas |
| `cerebro-cli` | Comandos y menús interactivos sobre el cliente | Tener lógica de negocio |
| `cerebro-portal` | El portal web y esta documentación | Tocar la base de datos: solo llama a las API |

Los servicios no se importan entre sí. Algunas cosas pequeñas, como leer los encabezados de Markdown, se repiten a propósito en lugar de crear una biblioteca compartida. La única excepción entre quienes llaman es que la línea de comandos reutiliza el importador de Markdown de `cerebro-memory`.
