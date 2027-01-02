# Flow screens

Define flows, see their diagrams and follow their runs.

## Categories

**Flows › Categories** groups the flows. Each category has a code, such as `OPS`, that prefixes the codes of its flows (`OPS-1`, `OPS-2`); a code you give when saving a flow has to have that form. The code and the identifier cannot change later. Only an administrator can delete a category, together with its flows and runs. The table view sorts by its columns, **Weight** included.

**Archive** takes a category and its flows out of lists; no flow is added, changed or started in it, and runs in progress go on. **Archived**, above the list, shows the archived ones with **Restore**. Only its creator or an administrator can do either.

## Export and import a category

In a category's panel, **Export** downloads its `.zip`. **Import**, next to **New category**, opens a panel: choose the `.zip`, see which flows are new, which are already there and which cannot be imported, change the name or identifier if you want (an identifier that exists adds to that category), choose to skip or replace what is already there, and confirm. Nothing changes until you do. See [what the file holds and who can import it](/docs/concepts/categories#export-and-import).

## The flow list

**Flows › Flows** can be searched by name, code or description and filtered by category. **Archived** lists the flows archived one by one, each with **Restore**.

**New flow** starts from a template in [YAML](/docs/concepts/yaml-reference). You can type, paste or drop a `.yaml` file, and **Validate** it before creating it.

## A flow

A flow tab shows it as a **Diagram** or as **YAML**.

- The diagram can be moved, zoomed and shown full screen, and exported as PNG, SVG, PDF or Mermaid source.
- At the side are its steps, its details, a link to its runs and its versions.
- **Related documents** lists the documents the flow refers to. If one does not exist yet, you can upload it from there.

**Edit** saves a new version; runs already in progress keep the version they started with. **Archive** keeps it but takes it out of lists, and it is not edited or started until you **Restore** it; only its creator or an administrator can. **Delete** removes the flow with its versions and runs.

## Runs

**Flows › Runs** lists the runs with their status, current step, start and duration. You can search by flow or run id, filter by category and status, or show only the ones **Awaiting approval**.

Selecting a run shows its current step, the question of its checkpoint and its timeline.

> The portal only shows runs. Advancing, approving, rejecting and aborting are done by an assistant through [MCP](/docs/agents/flow-tools#running-a-flow).
