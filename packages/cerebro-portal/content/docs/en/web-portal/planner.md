# Planner screens

Follow [projects, stages and tasks](/docs/concepts/planner) on a board. The **Planner** section has three screens, **Projects**, **My tasks** and **Timeline**.

## Projects

**Planner › Projects** shows each project as a card: the tasks done out of all of them, the target date and the current stage. Clicking a card opens the project in its own tab.

**New project** asks for a name, an identifier that cannot change later and, optionally, a description, a target date and the first stages, one per line. Under **Memories and documents**, **The project’s own space** [creates a context and a category for it](/docs/concepts/planner); **Link existing ones** lets you choose them, which only links to them, and whatever you leave empty is created for the project.

The pencil next to the name of a project opens a panel at the side, to edit those fields, **Archive** it or delete it. Only its creator or an administrator can. Deleting a project also deletes its own context and category with everything in them: the confirmation shows how many tasks, memories and documents that is, and how many are other people’s, asks you to type the project’s name and offers **Archive instead**. **Archived**, above the list, shows the archived projects with **Restore**; their boards are read only.

Each project shows its **status** (Active, Paused, Done or Cancelled) on its card and in the table. In the table it is changed in the row, and rows are dragged to order them; that order is yours alone and the cards follow it. **Status**, above, filters the list, and **Current** / **Archived** separates the archived ones.

## A project

The tab of a project has its progress and links to its memory context and document category. The pencil opens the edit panel. **Board** and **Stages** change the view.

## The board

The tasks in four columns: **Pending**, **In progress**, **Blocked** and **Done**. The buttons above filter by stage. **New task**, or the **+** of a column, creates one.

Move a card to another column, or up and down within it:

- With the mouse, drag it.
- With a finger, hold it for a moment and then drag it.
- With the keyboard, press `Space` to pick it up, choose the place with the arrows and press `Space` again. `Escape` cancels.

Selecting a card opens the task in a panel at the side: title, description, status, the reason when it is blocked, stage, start and due dates, and delete. Changing the status there also moves the card. A task past its due date, or its due time when it has one, that is not done is marked **Overdue**.

Beside each date there is an optional time (**Start time**, **Due time**): leave it empty for the whole day. It is disabled until the date is set. Times are written and shown in your browser's time zone. The task table shows the time after the due date; cards, stages and the Gantt show dates only.

## Stages

The stages in order, each with its progress, state and target date. Open one to see its tasks. **New stage** adds one, and the menu of a stage renames it, sets its dates, moves it up or down, or deletes it with its tasks. You can also drag a stage by its handle.

## My tasks

## List view {#list}

A project has a **List** view next to its board, **My tasks** switches between **Board** and **List**, and **Projects** between cards and a table.

In a list of tasks, the status is changed in the row itself and a row is moved with the handle on its left, or with Space and the arrow keys. Inside a project that order is the project's, the same its board columns follow; in **My tasks** it is yours alone. A column header sorts the table; a third click, or **Back to my order**, returns to the manual order. On a phone the rows are shown as cards, without the handle.

**Planner › My tasks** is the same board with the tasks of every project you can see, each card tagged with its project. Filter by **Project** and by **Date**: **Overdue**, **This week** or **No date**. Cards move between columns and inside one. A column starts ordered by due date; once you move a card in it, it keeps your order, and new tasks go after it. That order is yours alone: it does not change a project's board or what other people see.

## Timeline

**Planner › Timeline** draws the dates on one time axis, with a red line on today. **Project**, **Status** and **Assignee** filter it and **Clear filters** resets them; they stay in the address, so reloading keeps them. A task's assignee is whoever created it. **Weeks** and **Months** change the scale, and **Today** returns to today.

- With **All** projects there is a row for each: a bar from its earliest dated stage or task to its latest date or target, filled up to its progress, and a diamond on the target date. A late project is outlined in red. Open a row to see its stages.
- With one project, its stages open to their tasks, coloured by status, and the last row is the project's target. A stage with no dates of its own is drawn dashed, over what its tasks cover.

**Status** and **Assignee** say which rows show; a project's and a stage's bar still cover all their tasks. Selecting a bar, a name or **No dates · set** opens the task, stage or project in the panel at the side, and selecting it again closes it.

Where you may edit, dates change by dragging: a bar moves both, and its ends change the start or the due date (for a stage, its start and target). The target diamond moves too. It is saved when you let go; `Escape` cancels. With a finger, hold the bar for a moment first, so that swiping still scrolls. With the keyboard, open the item and change its dates in the panel. Archived projects cannot be dragged, and only the creator of a project or an administrator moves its target and its stages.
