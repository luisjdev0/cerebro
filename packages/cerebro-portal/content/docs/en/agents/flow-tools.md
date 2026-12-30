# Flow tools

The `flow_*` tools, to define flows and to run them.

## Definitions

| Tool | What it does |
|---|---|
| `flow_list` | Lists flows, optionally of one `category` |
| `flow_get` | The definition of a flow by its `code` |
| `flow_diagram` | Its diagram in Mermaid, optionally of an older `version` |
| `flow_validate` | Checks a [YAML](/docs/concepts/yaml-reference) definition and lists what is wrong |
| `flow_save` | Creates a flow in a `category` |
| `flow_update` | Saves a new version of a flow |
| `flow_archive` | Archives a flow (`code`) or a whole `category`; `restore` brings it back (creator or admin) |
| `flow_delete` | Deletes a flow with its versions and runs |
| `flow_categories` | Lists the categories |
| `flow_create_category` | Creates one: `slug`, `code`, `name` and optionally `description` |

## Running a flow

| Tool | What it does |
|---|---|
| `flow_start` | Starts a run of a `code` and returns its `run_id` and first step |
| `flow_next` | Moves on, with `decision` when the step is a decision |
| `flow_approve_checkpoint` | Approves the open [checkpoint](/docs/concepts/checkpoints) |
| `flow_reject_checkpoint` | Rejects it with a `reason` |
| `flow_abort` | Ends the run for good |

The assistant keeps the `run_id` to resume a run later. It should follow a run with `flow_next` and not by reading the definition ahead.
