# Flow commands

`cerebro flow` manages definitions. Running a flow is done by an assistant through [MCP](/docs/agents/flow-tools#running-a-flow): the command line has no commands for runs.

## Categories

```bash
cerebro flow category list [--include-archived]
cerebro flow category archive <slug>
cerebro flow category unarchive <slug>
cerebro flow category create <slug> <code> [--name TEXT] [--description TEXT]
```

## Export and import a category

```bash
cerebro flow category export <slug> [--output FILE] [--force]
cerebro flow category import <file> [--slug SLUG] [--name TEXT] [--code CODE] [--existing skip|replace] [--dry-run]
```

`export` writes `<slug>.zip`, or `--output`, and does not overwrite a file without `--force`. `import` uses the identifier and name in the file unless you give others, and skips what already exists unless you add `--existing replace`. With `--dry-run` it only says what it would do. See [the rules](/docs/concepts/categories#export-and-import).

## Flows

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

`diagram` prints Mermaid source. `update` saves a new version. `delete` removes the flow with its versions and runs.

See the [YAML reference](/docs/concepts/yaml-reference).
