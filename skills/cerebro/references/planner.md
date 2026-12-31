# cerebro-planner (`planner_*`)

Where work that lasts longer than a conversation stands: **project → ordered stages →
tasks**. A task has a status (`pending`, `in_progress`, `blocked` with its reason,
`done`), optional start and due dates and a place in its column of a kanban board.
Progress (done/total), the current stage (first one not done) and a stage's state are
derived from the tasks: nothing to set.

It is not a memory: a decision or a fact about the project still goes to
`memory_remember`, and a long text to `docs_save`. A project can name its memory
context and document category (slugs, references only).

## Tools

| Tool | Use it to |
|---|---|
| `planner_projects` | See where every project stands (cheap); with `project`, its stages and their ids. Start here. |
| `planner_tasks` | Open tasks of one project or all of them (`due="overdue"`, `"this_week"`, `"none"`); `task_id` for one with its description. |
| `planner_create_project` | Create a project, with `stages` in order. Only when none fits. |
| `planner_update_project` | Rename, set dates or references, archive or restore. |
| `planner_stage` | Add, edit, reorder or delete a stage. |
| `planner_add_task` | Add a task (the current stage if you give none). |
| `planner_update_task` | Change status, texts, dates or stage; `before_id` reorders the column. |
| `planner_delete` | Delete a task or a project. Irreversible. |

## Rules

1. When the user talks about progress, pending work or "what is next", read
   `planner_projects` / `planner_tasks` before answering.
2. Keep the board true: when you finish or block a task you were working on, update its
   status, and say so.
3. Do not create projects, stages or many tasks on your own initiative: propose them and
   wait, unless the user asked for that.
4. Before `planner_delete`, or `force=true`, confirm with the user. Prefer archiving a
   project (`planner_update_project(archived=true)`): nothing is lost and it can be restored.
5. Only a project's creator or an admin changes the project or its stages; report that
   error as it is. A `user`-level account can read the tasks of a project its group names,
   but changes only its own.

`content_size(module="planner")` reports how much text the tasks hold.
