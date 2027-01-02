# Flow engine {#flow-engine}

How `cerebro-flows` validates a flow and walks it one step at a time. Code: `schema.py`, `engine.py`, `api.py`, `diagram.py`. Tables: [flows data model](/docs/architecture/data-flows).

## The YAML {#yaml}

`validate_flow_yaml` parses with a loader where only `true` and `false` are booleans (so `yes` and `no` stay text) into `FlowDefinitionSchema`, which forbids unknown fields.

| Part | Contents |
|---|---|
| `metadata`, `input`, `output` | Description of the flow |
| `entry` | Id of the first step |
| `procedure` | The steps |
| `rules`, `execution_policy` | Stated in the file, not enforced by the engine and not sent with the steps |
| `tools` | Tools the caller must have before starting |

A step has `id`, `type` (`task`, `decision` or `delegate`), `description`, and either `next`, `branches` or `terminal`, plus optional `checkpoint` (`required`, `prompt`, `on_reject`), `tools_allowed` and `delegate` (`agent_type`, `prompt_ref`, `parallel_group`). Validation checks the shape of each type, unique ids, that `entry` and every target exist, that steps of a parallel group share `next`, that rules apply to existing steps and that at least one step is terminal. It does not check reachability or cycles. `POST /flows/validate` returns the errors without saving.

YAML sent by a caller (validate, create, update) goes through `validate_submitted_flow_yaml` first: at most 256 KB and 64 levels of nesting, and no anchors or aliases (422). A submitted `metadata.name` takes up to 500 characters and `metadata.description` up to 10,000. Stored definitions are read without these limits, but a full list or version history of more than one item stops at 5,000,000 characters of YAML (413: use `view=summary`). A code given to `POST /flows` must be `<category code>-<number>`, so no category can take the codes of another; flows saved earlier keep theirs. In the diagram, flow text is escaped as Mermaid entities, so it is shown literally, and the portal allows only text formatting in diagram labels (`lib/mermaidConfig.ts`).

## Where the state is {#state}

| Store | Holds |
|---|---|
| `flow_definitions`, `flow_definition_versions` | The YAML, one row per version |
| `flow_runs` | Which version a run uses, and its status |
| `flow_run_events` | The audit trail, written on every transition |
| Redis `flow_run:<run_id>` | The pointer: current step and checkpoint approval, with a TTL |

A run is pinned to the version it started with: editing the flow does not change running runs. The definition is read and parsed again on each step.

## A run {#run}

```mermaid
stateDiagram-v2
    [*] --> Prerequisites : the flow lists tools
    [*] --> Step : no tools
    Prerequisites --> Step : next
    Step --> Step : next or decision
    Step --> Waiting : checkpoint
    Waiting --> Step : approve, or reject to on_reject
    Step --> Completed : terminal step
    Step --> Expired : TTL without activity
    Step --> Aborted : abort
    Expired --> Aborted : abort
    Completed --> [*]
    Aborted --> [*]
```

`Waiting` is not stored as a status: the row stays `in_progress` and the listing derives `awaiting_approval` from the step. `Expired` is the same: the row says `in_progress` but the pointer is gone, so no one can advance it, only abort it. The TTL is `FLOW_RUN_TTL_HOURS` (72) from the last activity.

```mermaid
sequenceDiagram
    participant C as Caller
    participant F as cerebro-flows
    participant R as Redis
    participant P as PostgreSQL
    C->>F: POST /flows/CODE/start
    F->>P: insert flow_runs
    F->>R: save pointer
    F-->>C: run_id and first step
    C->>F: POST /runs/ID/next
    F-->>C: 409 while a required checkpoint is pending
    C->>F: POST /runs/ID/approve
    F->>R: mark approved
    C->>F: POST /runs/ID/next with decision
    F->>P: insert event
    F->>R: move pointer
    F-->>C: next step
```

## Rules of the engine {#rules}

- When the flow lists `tools`, the first step is the synthetic `__prerequisites__`, which asks the caller to confirm it has them.
- A `decision` step needs one of its `branches`, or 422.
- Reaching a terminal step completes the run, deletes the pointer and returns that step with `status: "completed"`.
- A step with a `parallel_group` returns all the steps of the group at once; the pointer holds the one that was the target.
- Reading a run (`get_run_state`) returns one step, also inside a parallel group.
- Rejecting a checkpoint records the reason and enters `on_reject`.
- The engine reveals steps; the caller executes them. Approval is another call with the same token, so what enforces a human decision is the client asking the person.
- One change of a run at a time: advance, approve, reject and abort take a Redis lock (`flow_lock:<run_id>`, `_exclusive` in `engine.py`). A second call while it is held gets 409; it is not queued, because it would act on a step its caller never saw.

## Codes and diagram {#codes}

A flow gets a code made of its category code and a number (the highest suffix plus one, under a lock of the category), or the one given. `GET /flows/{code}/diagram` returns the procedure as Mermaid (`diagram.py`).
