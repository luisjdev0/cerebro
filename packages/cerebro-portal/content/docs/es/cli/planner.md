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
cerebro planner project delete-preview <slug>
cerebro planner project delete <slug> [--force]
cerebro planner board <slug> [--stage NAME] [--limit N]
```

`create` sin `--memory-context` o `--docs-category` le da al proyecto [los suyos](/docs/concepts/planner); con ellos solo enlaza los existentes. `delete-preview` muestra qué se llevaría una eliminación. `--force` elimina también las tareas, los recuerdos y los documentos del proyecto. En `update`, `""` borra un campo; el contexto y la categoría propios del proyecto no se pueden cambiar.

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
cerebro planner task add <slug> <title> [--stage NAME] [--status S] [--description TEXT] [--start-date D] [--due-date D] [--start-time HH:MM] [--due-time HH:MM] [--timezone ZONE]
cerebro planner task update <task-id> [--status S] [--blocked-reason TEXT] [--title TEXT] [--stage NAME] [--due-date D] [--due-time HH:MM] [--timezone ZONE]
cerebro planner task move <task-id> [--status S] [--before TASK-ID]
cerebro planner task delete <task-id>
```
