# Flow screens

Define flows, see their diagrams and follow their runs.

## Categories

**Flows › Categories** groups the flows. Each category has a code, such as `OPS`, that prefixes the codes of its flows (`OPS-1`, `OPS-2`); a code you give when saving a flow has to have that form. The code and the identifier cannot change later. Only an administrator can delete a category, together with its flows and runs.

## The flow list

**Flows › Flows** can be searched by name, code or description and filtered by category.

**New flow** starts from a template in [YAML](/docs/concepts/yaml-reference). You can type, paste or drop a `.yaml` file, and **Validate** it before creating it.

## A flow

A flow tab shows it as a **Diagram** or as **YAML**.

- The diagram can be moved, zoomed and shown full screen, and exported as PNG, SVG, PDF or Mermaid source.
- At the side are its steps, its details, a link to its runs and its versions.
- **Related documents** lists the documents the flow refers to. If one does not exist yet, you can upload it from there.

**Edit** saves a new version; runs already in progress keep the version they started with. **Delete** removes the flow with its versions and runs.

## Runs

**Flows › Runs** lists the runs with their status, current step, start and duration. You can search by flow or run id, filter by category and status, or show only the ones **Awaiting approval**.

Selecting a run shows its current step, the question of its checkpoint and its timeline.

> The portal only shows runs. Advancing, approving, rejecting and aborting are done by an assistant through [MCP](/docs/agents/flow-tools#running-a-flow).
