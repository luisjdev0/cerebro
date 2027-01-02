# Herramientas de flujos {#flow-tools}

Las herramientas `flow_*`, para definir flujos y ejecutarlos.

## Definiciones {#definitions}

| Herramienta | Qué hace |
|---|---|
| `flow_list` | Lista flujos, opcionalmente de una `category` |
| `flow_get` | La definición de un flujo por su `code` |
| `flow_diagram` | Su diagrama en Mermaid, opcionalmente de una `version` anterior |
| `flow_validate` | Revisa una definición en [YAML](/docs/concepts/yaml-reference) y lista lo que está mal |
| `flow_save` | Crea un flujo en una `category` |
| `flow_update` | Guarda una versión nueva de un flujo |
| `flow_archive` | Archiva un flujo (`code`) o una `category` entera; `restore` lo devuelve (creador o admin) |
| `flow_delete` | Elimina un flujo con sus versiones y ejecuciones |
| `flow_categories` | Lista las categorías |
| `flow_create_category` | Crea una: `slug`, `code`, `name` y, opcionalmente, `description` |
| `flow_export_category` | Exporta una categoría como `.zip` y entrega el archivo o un enlace |
| `flow_import_category` | Importa ese `.zip`, con `dry_run` para ver antes qué pasaría |

## Ejecutar un flujo {#running-a-flow}

| Herramienta | Qué hace |
|---|---|
| `flow_start` | Inicia una ejecución de un `code` y devuelve su `run_id` y el primer paso |
| `flow_next` | Avanza, con `decision` cuando el paso es una decisión |
| `flow_approve_checkpoint` | Aprueba el [punto de control](/docs/concepts/checkpoints) abierto |
| `flow_reject_checkpoint` | Lo rechaza con un `reason` |
| `flow_abort` | Termina la ejecución definitivamente |

El asistente guarda el `run_id` para retomar una ejecución más tarde. Debe seguirla con `flow_next` y no leyendo la definición por adelantado.

## Exportar e importar {#export-and-import}

`flow_export_category` y `flow_import_category` funcionan como [las de documentos](/docs/agents/document-tools#export-and-import).
