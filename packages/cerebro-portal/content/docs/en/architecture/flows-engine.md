# The flow engine

A flow is a graph of steps written in YAML. The engine gives a run one step at a time, so whoever follows it cannot read ahead or skip.

## Where the state is {#state}

```diagram
PostgreSQL :: Definitions; every version | Runs; version and outcome | Events; full history
Redis :: Pointer; current step of each run in progress
```

The definition is read from PostgreSQL on every step. Redis holds only the pointer, which expires after 72 hours without activity (`FLOW_RUN_TTL_HOURS`); the history stays. Redis writes to disk, so the pointers survive a restart.

## A run {#run}

```diagram
Start :: Run created; current version fixed
↓
Prerequisites :: Only if the flow lists tools
↓
Step :: Task | Decision; choose a branch | Delegate; maybe in parallel
↓ next
Checkpoint? :: Approve; continue | Reject; go to on_reject
↓
End :: Completed | Aborted
```

A step with a required checkpoint does not advance until it is approved or rejected. Steps of one `parallel_group` are handed out together. A run keeps the version it started with, even if the flow is edited meanwhile.

## Validation

A definition is checked when it is saved: unknown fields, repeated ids, references to steps that do not exist and flows without an end are refused, with the exact reason. See the [YAML reference](/docs/concepts/yaml-reference).

The engine does not execute anything. It tells the caller what to do, and the caller, usually a model, does it with its own tools.
