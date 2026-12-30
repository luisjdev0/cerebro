# Checkpoints

A checkpoint stops a run until the step is approved or rejected.

## What it looks like

```yaml
- id: publish
  type: task
  description: Publish the release notes.
  next: done
  checkpoint:
    prompt: Have the release notes been reviewed?
    on_reject: draft
```

The step is handed out, and the server refuses to give the next one while its checkpoint is open.

## Approving and rejecting

- **Approve**: the next request moves on as the step says.
- **Reject**, with a reason: the run jumps at once to the step named in `on_reject`. The reason is kept in the history of the run.

Rejecting does not abort the run. It usually leads back to an earlier step, although the author can point it at a terminal step to end there.

## Who approves

Approval and rejection are sent by the assistant through MCP. The server enforces the stop, but it cannot tell whether a person was asked. The assistant is instructed to confirm with you before approving anything it is not sure about; if it matters, say in the checkpoint prompt that a person has to agree.

## Optional checkpoints

With `required: false` the checkpoint does not stop the run.
