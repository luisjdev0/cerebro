# Projects, stages and tasks

The planner keeps track of work that lasts longer than a conversation: what each project has to get done and where it stands.

## Projects

A project has a slug that never changes, a name, a description and, optionally, a target date. It can name a memory context and a document category; these are references only, so nothing is copied and the planner does not read them.

Only its creator or an administrator can edit, archive or delete a project and change its stages. Archiving hides it and its tasks from lists and makes them read only, without deleting anything; it can be restored.

## Stages

Stages are the ordered parts of a project, each with an optional start and target date. Their state is worked out from their tasks:

| State | When |
|---|---|
| Done | It has tasks and all of them are done |
| In progress | Some task is in progress, blocked or done |
| Pending | Otherwise |

The current stage of a project is the first one that is not done.

## Tasks

A task has a title, a description, a status (`pending`, `in_progress`, `blocked` with its reason, or `done`), an optional start and due date, and a place in its column of the board. Anyone who can use the project can add tasks; who can see and change each one depends on [who owns it](/docs/concepts/roles).

Progress is the number of done tasks out of all of them, for a project and for each stage.

## Views

| View | What it shows |
|---|---|
| Projects | Every project with its progress, current stage and blocked and overdue tasks |
| Board | The tasks of one project in one column per status |
| Stages | The stages of one project, each with its tasks |
| Tasks | Tasks across projects, filtered by project, status or due date |

The same views are in the [web portal](/docs/web-portal/planner), for an [assistant](/docs/agents/planner-tools) and on the [command line](/docs/cli/planner).
