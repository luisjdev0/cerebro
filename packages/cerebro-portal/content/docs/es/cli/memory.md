# Comandos de memoria {#memory-commands}

`cerebro memory`, para los contextos y el mantenimiento de las memorias.

## Contextos {#contexts}

```bash
cerebro memory context list [--include-archived]
cerebro memory context create <slug> <name> <kind> [--description TEXT]
                              [--expires-in-days N | --expires-at DATETIME]
cerebro memory context update <slug> [--name TEXT] [--kind KIND] [--description TEXT]
                              [--expires-in-days N | --expires-at DATETIME | --permanent]
cerebro memory context archive <slug>
cerebro memory context unarchive <slug>
cerebro memory context delete <slug> [--force]
```

`--expires-at` recibe un momento futuro en ISO 8601 con su zona horaria, como `2027-01-06T18:00:00-06:00`; consulta [contextos temporales](/docs/concepts/contexts#temporary-contexts).

Eliminar requiere un administrador, y `--force` si el contexto tiene memorias.

## Memorias {#memories}

```bash
cerebro memory stats
cerebro memory update <memory_id> [--content TEXT] [--title TEXT] [--type TYPE]
                      [--importance N] [--confidence N] [--occurred-at DATE]
                      [--expires-in-days N | --expires-at DATETIME | --permanent]
```

Los tipos son `semantic`, `episodic`, `procedural` y `decision`. Para buscar y agregar memorias, usa el portal o un asistente.

## Compactar {#compact}

```bash
cerebro memory compact <slug>
cerebro memory compact <slug> --plan plan.json [--apply]
cerebro memory compact <slug> --undo <compaction_id>
```

Sin opciones imprime un lote de memorias en JSON. `--plan` recibe una lista de `{content, type, replaces}` y solo la previsualiza; `--apply` la escribe. Un asistente hace lo mismo con [`memory_compact`](/docs/agents/memory-tools#write).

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
