# YAML reference

The fields of a flow definition.

## Example

```yaml
metadata:
  name: Publish release notes
  category: releases
entry: draft
procedure:
  - id: draft
    type: task
    description: Write the notes from the merged changes.
    next: breaking
  - id: breaking
    type: decision
    description: Does the release break compatibility?
    branches:
      yes: warn
      no: publish
  - id: warn
    type: task
    description: Add an upgrade section.
    next: publish
  - id: publish
    type: task
    description: Publish the notes.
    next: done
    checkpoint:
      prompt: Have the notes been reviewed?
      on_reject: draft
  - id: done
    type: task
    terminal: true
```

## Top level

| Field | Required | Content |
|---|---|---|
| `metadata` | yes | `name` and `category`; optionally `description`, `author`, `status`, `created_at`, `updated_at`, `references` |
| `entry` | yes | Id of the first step |
| `procedure` | yes | The list of steps |
| `input` | no | `required` and `optional` lists of `name`, `type`, `description` |
| `output` | no | `type` and `properties` |
| `rules` | no | List of `id`, `rule`, `applies_to` (step ids) |
| `tools` | no | Tools the steps need. Listing any adds the prerequisites step |
| `execution_policy` | no | `autonomy` and `confirmation_required` |

Unknown fields are rejected.

## Steps

| Field | Content |
|---|---|
| `id` | Unique within the flow |
| `type` | `task`, `decision` or `delegate` |
| `description` | What to do |
| `next` | The following step. Required unless the step is terminal or a decision |
| `branches` | Only for `decision`: each answer and the step it leads to |
| `delegate` | Only for `delegate`: `agent_type`, and optionally `prompt_ref` and `parallel_group` |
| `checkpoint` | `prompt`, `on_reject` and `required` (true unless stated) |
| `terminal` | Ends the run. A terminal step has no `next` or `branches` |
| `tools_allowed` | Tools the step may use |

> Reaching a terminal step completes the run. The step is handed out with `status: "completed"` and there is no `next` after it, so use it for closing instructions.

## Rules of a valid flow

- Every step named by `entry`, `next`, `branches` or `on_reject` exists.
- At least one step is terminal.
- All steps of a parallel group share the same `next`.
- Branch names such as `yes` and `no` are read as text, not as booleans.
- Anchors and aliases (`&`, `*`) are not accepted, and the file takes at most 256 KB.

The flow's code, such as `REL-3`, and its version number are assigned by the server and are not written in the YAML. Check a file before saving it with `cerebro flow validate --yaml-file FILE`, or in the editor of the portal.

`references` can list documents as `cerebro-docs://category/slug`. Whoever runs the step reads them; the engine does not.
