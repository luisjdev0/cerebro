# Comandos de documentos {#document-commands}

`cerebro docs`.

## Categorías {#categories}

```bash
cerebro docs category list [--include-archived]
cerebro docs category create <slug> [--name TEXT] [--description TEXT] [--hidden] [--locked]
cerebro docs category rename <slug> <new_slug> [--name TEXT] [--description TEXT] [--hidden | --visible]
cerebro docs category archive <slug>
cerebro docs category unarchive <slug>
cerebro docs category delete <slug> [--force]
```

## Exportar e importar una categoría {#export-and-import-a-category}

```bash
cerebro docs category export <slug> [--output FILE] [--force]
cerebro docs category import <file> [--slug SLUG] [--name TEXT] [--existing skip|replace] [--dry-run]
```

`export` escribe `<slug>.zip`, o `--output`, y no sobrescribe un archivo sin `--force`. `import` usa el identificador y el nombre del archivo salvo que des otros, y omite lo que ya existe salvo `--existing replace`. Con `--dry-run` solo dice qué haría. Consulta [las reglas](/docs/concepts/categories#export-and-import).

## Leer {#read}

```bash
cerebro docs list [--category SLUG] [--archived] [--limit N] [--offset N]
cerebro docs search <query> [--category SLUG] [--limit N] [--offset N]
cerebro docs get <category> <slug>
cerebro docs history <document_id>
cerebro docs stats
```

`get` imprime el contenido, así que puedes redirigirlo a un archivo.

## Escribir {#write}

```bash
cerebro docs save <category> <title> [--content-file FILE] [--slug SLUG]
cerebro docs update <document_id> <title> <category> [--content-file FILE] [--slug SLUG]
cerebro docs archive <document_id>
cerebro docs unarchive <document_id>
cerebro docs delete <document_id> [--yes]
```

Sin `--content-file` el contenido se lee de la entrada estándar. `delete` no se puede deshacer y pregunta antes, salvo que agregues `--yes`.

## Editar una sección {#edit-one-section}

```bash
cerebro docs patch-section <document_id> <heading> replace --body-file notes.md
```

La operación es `replace`, `append`, `insert_after`, `insert_before` o `delete`. El texto viene de `--body` o `--body-file`. `--create-if-missing` agrega el encabezado si no existe, en el nivel de `--new-heading-level` (2).

## Importar una carpeta {#import-a-folder}

```bash
cerebro docs import-markdown <file or folder> --category <slug> --dry-run
```

Un documento por archivo, con el texto sin cambios. El título es el primer `# encabezado` o el nombre del archivo, y el identificador sale del nombre del archivo. Los documentos existentes se omiten salvo que agregues `--update`.
