# Comandos del planner {#planner-commands}

`cerebro planner` administra [proyectos, etapas y tareas](/docs/concepts/planner).

## Proyectos {#projects}

```bash
cerebro planner project list [--include-archived] [--limit N] [--offset N]
cerebro planner project show <slug>
cerebro planner project create <slug> [name] [--stage NAME]... [--description TEXT] [--target-date YYYY-MM-DD] [--memory-context SLUG] [--docs-category SLUG]
cerebro planner project update <slug> [--name TEXT] [--description TEXT] [--target-date YYYY-MM-DD] [--memory-context SLUG] [--docs-category SLUG]
cerebro planner project archive <slug>
cerebro planner project unarchive <slug>
cerebro planner project delete <slug> [--force]
cerebro planner board <slug> [--stage NAME] [--limit N]
```

`--force` elimina también las tareas del proyecto. En `update`, `""` borra un campo.

## Etapas {#stages}

```bash
cerebro planner stage add <slug> <name> [--start-date D] [--target-date D] [--position N]
cerebro planner stage update <slug> <stage-id> [--name TEXT] [--start-date D] [--target-date D] [--position N]
cerebro planner stage delete <slug> <stage-id> [--force]
```

## Tareas {#tasks}

```bash
cerebro planner task list [--project SLUG] [--stage NAME] [--status S]... [--due overdue|this_week|none]
cerebro planner task show <task-id>
cerebro planner task add <slug> <title> [--stage NAME] [--status S] [--description TEXT] [--start-date D] [--due-date D]
cerebro planner task update <task-id> [--status S] [--blocked-reason TEXT] [--title TEXT] [--stage NAME] [--due-date D]
cerebro planner task move <task-id> [--status S] [--before TASK-ID]
cerebro planner task delete <task-id>
```
