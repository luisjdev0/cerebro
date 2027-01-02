# cerebro-planner (`planner_*`)

Where work that lasts longer than a conversation stands: **project → ordered stages →
tasks**. A task has a status (`pending`, `in_progress`, `blocked` with its reason,
`done`), optional start and due dates (each with an optional time of day) and a place in its column of a kanban board.
Progress (done/total), the current stage (first one not done) and a stage's state are
derived from the tasks: nothing to set.

It is not a memory: a decision or a fact about the project still goes to
`memory_remember`, and a long text to `docs_save`.

## Dates and times

A date alone means all day. Give `start_time` / `due_time` (`HH:MM`, 24-hour) only when the
user says an hour, never invent one. A time needs its date and `timezone`, the user's IANA zone
(e.g. `America/Bogota`): ask if you do not know it. Both times of a task share that zone, so
to change the zone send every time the task keeps. `""` clears a time; clearing a date clears
its time. A task with a due time is overdue once that moment passes.

## The project's context and category

A project is created with its own memory context and document category
(`memory_context` and `docs_category` in `planner_projects(project=...)`, normally the
project's slug). It may instead be linked to an existing one.

- When working on a project, search those first (`memory_search(context=...)`,
  `docs_search(category=...)`), and save the project's decisions and documents there.
- Everyone who can use the project has full access inside its own context and category,
  including editing and deleting what others wrote. Treat other people's content with
  care: change or delete it only when the user asks.
- Archiving the project archives them; deleting it deletes them with everything inside.
  They cannot be archived or deleted by themselves (the error says so).
- A linked context or category is only a reference: its usual permissions apply and it
  survives the project.

## Tools

| Tool | Use it to |
|---|---|
| `planner_projects` | See where every project stands (cheap); with `project`, its stages and their ids. Start here. |
| `planner_tasks` | Open tasks of one project or all of them (`due="overdue"`, `"this_week"`, `"none"`); `task_id` for one with its description. |
| `planner_create_project` | Create a project (with its own context and category), with `stages` in order. Only when none fits. |
| `planner_update_project` | Rename, set dates or references, set `status` (`active`, `paused`, `done`, `cancelled`), archive or restore. A status only says where it stands; archiving is what hides and locks a project. |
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
4. Before `planner_delete`, or `force=true`, confirm with the user. Deleting a project
   also deletes its own memories and documents: call it without `force` first, and tell
   the user the counts in the error (including how many other people created). Prefer
   archiving (`planner_update_project(archived=true)`): nothing is lost and it can be restored.
5. Only a project's creator or an admin changes the project or its stages; report that
   error as it is. A `user`-level account can read the tasks of a project its group names,
   but changes only its own.

`content_size(module="planner")` reports how much text the tasks hold.
