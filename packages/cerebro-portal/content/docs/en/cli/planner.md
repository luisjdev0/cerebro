# Planner commands

`cerebro planner` manages [projects, stages and tasks](/docs/concepts/planner).

## Projects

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

`create` without `--memory-context` or `--docs-category` gives the project [its own](/docs/concepts/planner); with them it only links to existing ones. `delete-preview` shows what a deletion would take. `--force` also deletes the tasks, memories and documents of the project. In `update`, `""` clears a field; the project's own context and category cannot be changed.

## Stages

```bash
cerebro planner stage add <slug> <name> [--start-date D] [--target-date D] [--position N]
cerebro planner stage update <slug> <stage-id> [--name TEXT] [--start-date D] [--target-date D] [--position N]
cerebro planner stage delete <slug> <stage-id> [--force]
```

## Tasks

```bash
cerebro planner task list [--project SLUG] [--stage NAME] [--status S]... [--due overdue|this_week|none]
cerebro planner task show <task-id>
cerebro planner task add <slug> <title> [--stage NAME] [--status S] [--description TEXT] [--start-date D] [--due-date D] [--start-time HH:MM] [--due-time HH:MM] [--timezone ZONE]
cerebro planner task update <task-id> [--status S] [--blocked-reason TEXT] [--title TEXT] [--stage NAME] [--due-date D] [--due-time HH:MM] [--timezone ZONE]
cerebro planner task move <task-id> [--status S] [--before TASK-ID]
cerebro planner task delete <task-id>
```
