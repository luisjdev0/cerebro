# Planner tools

The `planner_*` tools, to follow [projects, stages and tasks](/docs/concepts/planner).

## Looking

| Tool | What it does |
|---|---|
| `planner_projects` | Where each project stands: done out of total, current stage, blocked and overdue. With `project`, its details and stages |
| `planner_tasks` | Open tasks of one project or of all, filtered by `stage`, `status` or `due`. With `task_id`, one task with its description |

## Changing

| Tool | What it does |
|---|---|
| `planner_create_project` | Creates a project, optionally with its `stages` |
| `planner_update_project` | Edits it, or archives and restores it with `archived` (creator or admin) |
| `planner_stage` | Adds, edits, reorders or deletes a stage (creator or admin) |
| `planner_add_task` | Adds a task |
| `planner_update_task` | Changes status, texts, dates or stage; `before_id` reorders the column |
| `planner_delete` | Deletes a task or a project for good |

At the start of a conversation about ongoing work, `planner_projects` answers cheaply where everything stands. `content_size` also reports how much text the planner holds.
