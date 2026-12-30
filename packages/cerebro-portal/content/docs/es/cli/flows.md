# Comandos de flujos {#flow-commands}

`cerebro flow` administra definiciones. Los flujos los ejecuta un asistente a través de [MCP](/docs/agents/flow-tools#running-a-flow): la línea de comandos no tiene comandos para ejecuciones.

## Categorías {#categories}

```bash
cerebro flow category list
cerebro flow category create <slug> <code> [--name TEXT] [--description TEXT]
```

## Flujos {#flows}

```bash
cerebro flow validate --yaml-file flow.yaml
cerebro flow save <category> --yaml-file flow.yaml [--code CODE]
cerebro flow list [--category SLUG] [--limit N] [--offset N]
cerebro flow get <code>
cerebro flow diagram <code> [--version N]
cerebro flow update <code> --yaml-file flow.yaml
cerebro flow delete <code> [--yes]
cerebro flow stats
```

`diagram` imprime código Mermaid. `update` guarda una versión nueva. `delete` borra el flujo con sus versiones y ejecuciones.

Consulta la [referencia de YAML](/docs/concepts/yaml-reference).
