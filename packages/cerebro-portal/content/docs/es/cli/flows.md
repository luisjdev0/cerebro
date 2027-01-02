# Comandos de flujos {#flow-commands}

`cerebro flow` administra definiciones. Los flujos los ejecuta un asistente a través de [MCP](/docs/agents/flow-tools#running-a-flow): la línea de comandos no tiene comandos para ejecuciones.

## Categorías {#categories}

```bash
cerebro flow category list [--include-archived]
cerebro flow category archive <slug>
cerebro flow category unarchive <slug>
cerebro flow category create <slug> <code> [--name TEXT] [--description TEXT]
```

## Exportar e importar una categoría {#export-and-import-a-category}

```bash
cerebro flow category export <slug> [--output FILE] [--force]
cerebro flow category import <file> [--slug SLUG] [--name TEXT] [--code CODE] [--existing skip|replace] [--dry-run]
```

`export` escribe `<slug>.zip`, o `--output`, y no sobrescribe un archivo sin `--force`. `import` usa el identificador y el nombre del archivo salvo que des otros, y omite lo que ya existe salvo `--existing replace`. Con `--dry-run` solo dice qué haría. Consulta [las reglas](/docs/concepts/categories#export-and-import).

## Flujos {#flows}

```bash
cerebro flow validate --yaml-file flow.yaml
cerebro flow save <category> --yaml-file flow.yaml [--code CODE]
cerebro flow list [--category SLUG] [--limit N] [--offset N] [--include-archived]
cerebro flow get <code>
cerebro flow diagram <code> [--version N]
cerebro flow update <code> --yaml-file flow.yaml
cerebro flow archive <code>
cerebro flow unarchive <code>
cerebro flow delete <code> [--yes]
cerebro flow stats
```

`diagram` imprime código Mermaid. `update` guarda una versión nueva. `delete` borra el flujo con sus versiones y ejecuciones.

Consulta la [referencia de YAML](/docs/concepts/yaml-reference).
