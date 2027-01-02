# Referencia de YAML {#yaml-reference}

Los campos de la definición de un flujo.

## Ejemplo {#example}

```yaml
metadata:
  name: Publish release notes
  category: releases
entry: draft
procedure:
  - id: draft
    type: task
    description: Write the notes from the merged changes.
    next: breaking
  - id: breaking
    type: decision
    description: Does the release break compatibility?
    branches:
      yes: warn
      no: publish
  - id: warn
    type: task
    description: Add an upgrade section.
    next: publish
  - id: publish
    type: task
    description: Publish the notes.
    next: done
    checkpoint:
      prompt: Have the notes been reviewed?
      on_reject: draft
  - id: done
    type: task
    terminal: true
```

## Nivel superior {#top-level}

| Campo | Obligatorio | Contenido |
|---|---|---|
| `metadata` | sí | `name` y `category`; opcionalmente `description`, `author`, `status`, `created_at`, `updated_at`, `references` |
| `entry` | sí | Id del primer paso |
| `procedure` | sí | La lista de pasos |
| `input` | no | Listas `required` y `optional` de `name`, `type`, `description` |
| `output` | no | `type` y `properties` |
| `rules` | no | Lista de `id`, `rule`, `applies_to` (ids de pasos) |
| `tools` | no | Herramientas que necesitan los pasos. Si se listan, se agrega el paso de requisitos |
| `execution_policy` | no | `autonomy` y `confirmation_required` |

Los campos desconocidos se rechazan.

## Pasos {#steps}

| Campo | Contenido |
|---|---|
| `id` | Único dentro del flujo |
| `type` | `task`, `decision` o `delegate` |
| `description` | Qué hacer |
| `next` | El paso siguiente. Obligatorio salvo que el paso sea terminal o una decisión |
| `branches` | Solo para `decision`: cada respuesta y el paso al que lleva |
| `delegate` | Solo para `delegate`: `agent_type` y, opcionalmente, `prompt_ref` y `parallel_group` |
| `checkpoint` | `prompt`, `on_reject` y `required` (verdadero si no se indica) |
| `terminal` | Termina la ejecución. Un paso terminal no tiene `next` ni `branches` |
| `tools_allowed` | Herramientas que el paso puede usar |

> Llegar a un paso terminal completa la ejecución. El paso se entrega con `status: "completed"` y no hay `next` después, así que úsalo para las instrucciones de cierre.

## Reglas de un flujo válido {#rules-of-a-valid-flow}

- Todos los pasos nombrados en `entry`, `next`, `branches` u `on_reject` existen.
- Al menos un paso es terminal.
- Todos los pasos de un grupo paralelo comparten el mismo `next`.
- Los nombres de rama como `yes` y `no` se leen como texto, no como booleanos.
- No se aceptan anclas ni alias (`&`, `*`), y el archivo admite como máximo 256 KB.

El código del flujo, como `REL-3`, y su número de versión los asigna el servidor y no se escriben en el YAML. Revisa un archivo antes de guardarlo con `cerebro flow validate --yaml-file FILE`, o en el editor del portal.

`references` puede listar documentos como `cerebro-docs://category/slug`. Los lee quien ejecuta el paso; el motor no.
