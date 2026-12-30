# Comandos de memoria {#memory-commands}

`cerebro memory`, para los contextos y el mantenimiento de las memorias.

## Contextos {#contexts}

```bash
cerebro memory context list
cerebro memory context create <slug> <name> <kind> [--description TEXT]
cerebro memory context update <slug> [--name TEXT] [--kind KIND] [--description TEXT]
cerebro memory context delete <slug> [--force]
```

Eliminar requiere un administrador, y `--force` si el contexto tiene memorias.

## Memorias {#memories}

```bash
cerebro memory stats
cerebro memory update <memory_id> [--content TEXT] [--title TEXT] [--type TYPE]
                      [--importance N] [--confidence N] [--occurred-at DATE]
```

Los tipos son `semantic`, `episodic`, `procedural` y `decision`. Para buscar y agregar memorias, usa el portal o un asistente.

## Importar Markdown {#import-markdown}

```bash
cerebro memory import-markdown <file or folder> --context <slug> --dry-run
```

Convierte archivos `.md` en memorias y omite los duplicados. `--dry-run` muestra lo que se importaría, `--type` fuerza el tipo y `--create-context` crea el contexto, con `--context-description`. Los bloques de código de más de 30 líneas se recortan: conserva el texto completo como [documentos](/docs/cli/documents#import-a-folder).

## Exportar desambiguaciones {#export-disambiguations}

```bash
cerebro memory export-disambiguations [--output FILE] [--resolved-only]
```

Escribe el registro de las [búsquedas ambiguas](/docs/concepts/contexts#searching-without-naming-a-context) como líneas JSON. Requiere el token raíz.

> `cerebro memory token` quedó de una versión anterior y no funciona. Usa [`cerebro token`](/docs/cli/access#tokens).
