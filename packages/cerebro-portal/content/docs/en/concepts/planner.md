# Projects, stages and tasks

The planner keeps track of work that lasts longer than a conversation: what each project has to get done and where it stands.

## Projects

A project has a slug that never changes, a name, a description and, optionally, a target date.

Only its creator or an administrator can edit, archive or delete a project and change its stages. Archiving hides it and its tasks from lists and makes them read only, without deleting anything; it can be restored.

A project also has a **status**: active (the default), paused, done or cancelled. It says where the project stands and hides or locks nothing. Only who can edit the project changes it. Each person can also order their own list of projects, without changing what others see.

## Its memory context and document category

A project is created with its own [memory context](/docs/concepts/contexts) and [document category](/docs/concepts/categories), named after it, so its decisions and documents live with it. Their slug is the project's, with `-2`, `-3` and so on if that one is taken: an existing one is never adopted.

While creating a project you can name an existing context or category you can see instead. That is only a link: it keeps its own permissions, and nothing happens to it when the project is archived or deleted.

The ones a project owns follow it:

- **Access.** Whoever can use the project has [full access](/docs/concepts/roles#project-spaces) inside them.
- **Archiving** the project archives them, and restoring it restores them.
- **Deleting** the project permanently deletes them, with every memory, every document and their history, including what other people wrote. The planner reports how much that is before you confirm, and refuses to delete a project that has tasks or content unless you force it.
- They cannot be archived or deleted on their own, renamed to another slug, given an expiry or replaced in the project. Their name and description can be edited.

Projects that existed before this keep their context and category as links.

## Stages

Stages are the ordered parts of a project, each with an optional start and target date. Their state is worked out from their tasks:

| State | When |
|---|---|
| Done | It has tasks and all of them are done |
| In progress | Some task is in progress, blocked or done |
| Pending | Otherwise |

The current stage of a project is the first one that is not done.

## Tasks

A task has a title, a description, a status (`pending`, `in_progress`, `blocked` with its reason, or `done`), an optional start and due date, each with an optional time, and a place in its column of the board. Anyone who can use the project can add tasks; who can see and change each one depends on [who owns it](/docs/concepts/roles).

A date without a time means the whole day. A time needs its date and an IANA time zone, shared by the task's two times; clearing a date clears its time. A task with a due time is overdue once that moment passes; one without, from the next day.

Progress is the number of done tasks out of all of them, for a project and for each stage.

## Views

| View | What it shows |
|---|---|
| Projects | Every project with its progress, current stage and blocked and overdue tasks |
| Board | The tasks of one project in one column per status |
| Stages | The stages of one project, each with its tasks |
| Tasks | Tasks across projects, filtered by project, status or due date |

The same views are in the [web portal](/docs/web-portal/planner), for an [assistant](/docs/agents/planner-tools) and on the [command line](/docs/cli/planner).
