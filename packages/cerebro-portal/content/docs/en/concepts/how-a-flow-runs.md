# How a flow runs

A flow hands out one step at a time, so whoever follows it cannot jump ahead or skip a [checkpoint](/docs/concepts/checkpoints).

## Starting a run

Starting a flow creates a **run** and returns only its first step. The full definition is never needed to follow it.

If the flow declares the tools it needs, the first thing returned is a prerequisites step: check that the tools are there, then continue.

## Moving forward

After doing a step, the assistant asks for the next one. For a decision step, it also says which branch applies; the server checks that it is one the flow declares.

```
flow_start      -> step 1
flow_next       -> step 2 (a decision)
flow_next "yes" -> step 3
flow_next       -> completed
```

Some steps can be handed to other agents. Steps of the same parallel group are returned together.

## How it ends

- **Completed**: the run reaches a terminal step.
- **Aborted**: someone decides not to continue. This is final.
- **Expired**: a run that has been idle too long, 72 hours unless the server says otherwise, can no longer move on. Start a new one.

## Changes to a flow

Saving a flow again makes a new version. Runs already started keep the version they began with.

## Where to watch

The portal lists runs with their current step and timeline, and shows which are waiting for approval. Runs are read-only there, and the command line only manages definitions: running a flow is done by an assistant through MCP.
