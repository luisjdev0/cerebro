"""The "traffic light" execution engine (luisjdev-pendientes/cerebro-flows SS3-4).
The model never receives the full YAML -- each function here reveals only the step
whose turn it is.

Redis (`flow_run:<run_id>`) stores ONLY the mutable pointer of where the execution
currently is; the definition is reread and reparsed from Postgres on every step
(the full procedure is never cached in Redis, see SS5 of the design document).
Postgres (`flow_run_events`) is the audit trail, written incrementally on every
real transition -- it survives even if the run is abandoned and its Redis TTL
expires.

The first "step" that `start_run` returns is synthetic (`id="__prerequisites__"`),
generated from the YAML's `tools:` list -- the actual check is done by the model
(try ToolSearch, flag it if something is genuinely missing); the server only forces
it to appear first in the protocol (SS4).
"""

from __future__ import annotations

import functools
import inspect
import json
from datetime import datetime, timezone
from typing import Any
from uuid import UUID

import asyncpg
import redis.asyncio as redis

from cerebro_flows.config import Settings
from cerebro_flows.schema import FlowDefinitionSchema, Step, validate_flow_yaml

PREREQUISITES_STEP_ID = "__prerequisites__"


class FlowNotFoundError(LookupError):
    """No active flow definition exists with that `code`."""


class RunNotFoundError(LookupError):
    """The `run_id` doesn't exist, or its Redis pointer expired from inactivity
    (the message distinguishes both cases by querying `flow_runs` in Postgres)."""


class RunAlreadyFinishedError(ValueError):
    """The run is already `completed`/`aborted` -- it doesn't accept any more
    transitions."""


class InvalidDecisionError(ValueError):
    """The current step is `decision` and the reported `decision` isn't one of its
    valid `branches`."""


class CheckpointPendingError(ValueError):
    """The current step has a checkpoint that hasn't been approved/rejected --
    `flow_next` can't advance until `approve_checkpoint`/`reject_checkpoint`."""


class NotAtCheckpointError(ValueError):
    """`approve_checkpoint`/`reject_checkpoint` called on a step with no checkpoint
    (or one already resolved)."""


class RunBusyError(ValueError):
    """Another call is changing this run right now."""


def _exclusive(fn):
    """One change of a run at a time. The pointer is read, checked and written back, so two
    calls at once would both act on the same step. The second one is refused, not queued:
    queued, it would act on a step its caller never saw."""
    signature = inspect.signature(fn)

    @functools.wraps(fn)
    async def wrapper(*args, **kwargs):
        arguments = signature.bind(*args, **kwargs).arguments
        # The timeout only frees the lock of a process that died while holding it.
        lock = arguments["redis_client"].lock(f"flow_lock:{arguments['run_id']}", timeout=30, blocking=False)
        if not await lock.acquire():
            raise RunBusyError(f"run_id '{arguments['run_id']}' is being changed by another call -- read its state and retry")
        try:
            return await fn(*args, **kwargs)
        finally:
            await lock.release()

    return wrapper


def _redis_key(run_id: str) -> str:
    return f"flow_run:{run_id}"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


async def _load_pointer(redis_client: redis.Redis, run_id: str) -> dict[str, Any] | None:
    raw = await redis_client.get(_redis_key(run_id))
    return json.loads(raw) if raw else None


async def _save_pointer(redis_client: redis.Redis, settings: Settings, run_id: str, pointer: dict[str, Any]) -> None:
    pointer["last_activity_at"] = _now()
    await redis_client.set(
        _redis_key(run_id), json.dumps(pointer), ex=settings.flow_run_ttl_hours * 3600
    )


async def _load_definition(pool: asyncpg.Pool, definition_id: str, version: int) -> FlowDefinitionSchema:
    row = await pool.fetchrow(
        "SELECT yaml_content FROM flow_definition_versions WHERE definition_id = $1 AND version_number = $2",
        UUID(definition_id),
        version,
    )
    if row is None:
        raise FlowNotFoundError(f"definition {definition_id} version {version} not found")
    return validate_flow_yaml(row["yaml_content"])


async def _log_event(
    pool: asyncpg.Pool, run_id: str, event_type: str, step_id: str | None, payload: dict[str, Any] | None = None
) -> None:
    await pool.execute(
        "INSERT INTO flow_run_events (run_id, event_type, step_id, payload) VALUES ($1, $2, $3, $4)",
        UUID(run_id),
        event_type,
        step_id,
        json.dumps(payload) if payload is not None else None,
    )


def _prerequisites_step(tools: list[str]) -> dict[str, Any]:
    return {
        "id": PREREQUISITES_STEP_ID,
        "type": "prerequisites",
        "description": (
            "Before continuing, confirm that every tool listed in 'tools_required' is available. "
            "If one is deferred in your environment, try ToolSearch before treating it as missing. "
            "If one is really missing, tell the user and do not continue -- "
            "call flow_next only once you have all of them."
        ),
        "tools_required": tools,
    }


def _step_payload(step: Step) -> dict[str, Any]:
    return step.model_dump(exclude_none=True)


async def start_run(
    pool: asyncpg.Pool, redis_client: redis.Redis, settings: Settings, flow_code: str
) -> dict[str, Any]:
    def_row = await pool.fetchrow(
        "SELECT id, current_version FROM flow_definitions WHERE code = $1", flow_code
    )
    if def_row is None:
        raise FlowNotFoundError(flow_code)

    definition_id = str(def_row["id"])
    version = def_row["current_version"]
    parsed = await _load_definition(pool, definition_id, version)

    run_row = await pool.fetchrow(
        """
        INSERT INTO flow_runs (definition_id, definition_version)
        VALUES ($1, $2) RETURNING run_id
        """,
        def_row["id"],
        version,
    )
    run_id = str(run_row["run_id"])

    pointer = {
        "flow_code": flow_code,
        "definition_id": definition_id,
        "definition_version": version,
        "current_step_id": None,
        "status": "in_progress",
        "pending_checkpoint": None,
        "started_at": _now(),
    }

    if parsed.tools:
        pointer["current_step_id"] = PREREQUISITES_STEP_ID
        await _save_pointer(redis_client, settings, run_id, pointer)
        await _log_event(pool, run_id, "step_entered", PREREQUISITES_STEP_ID)
        return {"run_id": run_id, "status": "in_progress", "step": _prerequisites_step(parsed.tools)}

    # No prerequisites: go straight into `entry` -- reuse `_enter_step` so that an
    # entry which is already terminal (a single-step flow) gets marked `completed`
    # just like any other transition into a terminal step, instead of being left
    # `in_progress` stuck on a step that can never be "advanced".
    return await _enter_step(pool, redis_client, settings, run_id, pointer, parsed, parsed.entry, "step_entered")


async def _require_pointer(pool: asyncpg.Pool, redis_client: redis.Redis, run_id: str) -> dict[str, Any]:
    pointer = await _load_pointer(redis_client, run_id)
    if pointer is not None:
        return pointer

    row = await pool.fetchrow("SELECT status FROM flow_runs WHERE run_id = $1", UUID(run_id))
    if row is None:
        raise RunNotFoundError(f"run_id '{run_id}' does not exist")
    if row["status"] in ("completed", "aborted"):
        raise RunAlreadyFinishedError(f"run_id '{run_id}' is already '{row['status']}'")
    raise RunNotFoundError(
        f"run_id '{run_id}' expired from inactivity (TTL) before completing -- consider calling flow_start again"
    )


@_exclusive
async def advance(
    pool: asyncpg.Pool,
    redis_client: redis.Redis,
    settings: Settings,
    run_id: str,
    *,
    decision: str | None = None,
) -> dict[str, Any]:
    pointer = await _require_pointer(pool, redis_client, run_id)

    if pointer["current_step_id"] == PREREQUISITES_STEP_ID:
        parsed = await _load_definition(pool, pointer["definition_id"], pointer["definition_version"])
        return await _enter_step(pool, redis_client, settings, run_id, pointer, parsed, parsed.entry, "step_entered")

    parsed = await _load_definition(pool, pointer["definition_id"], pointer["definition_version"])
    current = parsed.step(pointer["current_step_id"])

    pending = pointer.get("pending_checkpoint")
    if current.checkpoint is not None and current.checkpoint.required and not (pending and pending.get("approved")):
        raise CheckpointPendingError(
            f"step '{current.id}' has a pending checkpoint -- call flow_approve_checkpoint "
            "or flow_reject_checkpoint before flow_next"
        )

    if current.type == "decision":
        if decision is None or decision not in (current.branches or {}):
            valid = sorted((current.branches or {}).keys())
            raise InvalidDecisionError(
                f"step '{current.id}' is a decision -- pass 'decision' with one of: {valid}"
            )
        next_id = current.branches[decision]
        event_type = "decision_taken"
        event_payload = {"decision": decision}
    else:
        next_id = current.next
        event_type = "step_entered"
        event_payload = None

    return await _enter_step(pool, redis_client, settings, run_id, pointer, parsed, next_id, event_type, event_payload)


async def _enter_step(
    pool: asyncpg.Pool,
    redis_client: redis.Redis,
    settings: Settings,
    run_id: str,
    pointer: dict[str, Any],
    parsed: FlowDefinitionSchema,
    next_id: str,
    event_type: str,
    event_payload: dict[str, Any] | None = None,
) -> dict[str, Any]:
    next_step = parsed.step(next_id)

    if next_step.terminal:
        await pool.execute(
            "UPDATE flow_runs SET status = 'completed', completed_at = now() WHERE run_id = $1",
            UUID(run_id),
        )
        await _log_event(pool, run_id, event_type, next_id, event_payload)
        await _log_event(pool, run_id, "completed", next_id)
        await redis_client.delete(_redis_key(run_id))
        # The end has content too (the closing instructions): this is the only time it is handed out.
        return {"run_id": run_id, "status": "completed", "step": _step_payload(next_step)}

    steps_payload: Any
    if next_step.delegate is not None and next_step.delegate.parallel_group is not None:
        group = next_step.delegate.parallel_group
        siblings = [
            s for s in parsed.procedure if s.delegate is not None and s.delegate.parallel_group == group
        ]
        steps_payload = [_step_payload(s) for s in siblings]
    else:
        steps_payload = _step_payload(next_step)

    pointer["current_step_id"] = next_id
    pointer["pending_checkpoint"] = None
    await _save_pointer(redis_client, settings, run_id, pointer)
    await _log_event(pool, run_id, event_type, next_id, event_payload)

    return {"run_id": run_id, "status": "in_progress", "step": steps_payload}


@_exclusive
async def approve_checkpoint(pool: asyncpg.Pool, redis_client: redis.Redis, settings: Settings, run_id: str) -> dict[str, Any]:
    pointer = await _require_pointer(pool, redis_client, run_id)
    parsed = await _load_definition(pool, pointer["definition_id"], pointer["definition_version"])
    current = parsed.step(pointer["current_step_id"])
    if current.checkpoint is None:
        raise NotAtCheckpointError(f"step '{current.id}' has no checkpoint")

    pointer["pending_checkpoint"] = {"step_id": current.id, "approved": True}
    await _save_pointer(redis_client, settings, run_id, pointer)
    await _log_event(pool, run_id, "checkpoint_approved", current.id)

    return {"run_id": run_id, "status": "in_progress", "step": _step_payload(current)}


@_exclusive
async def reject_checkpoint(
    pool: asyncpg.Pool, redis_client: redis.Redis, settings: Settings, run_id: str, reason: str
) -> dict[str, Any]:
    pointer = await _require_pointer(pool, redis_client, run_id)
    parsed = await _load_definition(pool, pointer["definition_id"], pointer["definition_version"])
    current = parsed.step(pointer["current_step_id"])
    if current.checkpoint is None:
        raise NotAtCheckpointError(f"step '{current.id}' has no checkpoint")

    await _log_event(pool, run_id, "checkpoint_rejected", current.id, {"reason": reason})
    return await _enter_step(
        pool, redis_client, settings, run_id, pointer, parsed, current.checkpoint.on_reject, "step_entered"
    )


@_exclusive
async def abort_run(pool: asyncpg.Pool, redis_client: redis.Redis, run_id: str, reason: str | None = None) -> dict[str, Any]:
    row = await pool.fetchrow(
        """
        UPDATE flow_runs SET status = 'aborted', completed_at = now()
        WHERE run_id = $1 AND status = 'in_progress'
        RETURNING run_id
        """,
        UUID(run_id),
    )
    if row is None:
        existing = await pool.fetchrow("SELECT status FROM flow_runs WHERE run_id = $1", UUID(run_id))
        if existing is None:
            raise RunNotFoundError(f"run_id '{run_id}' does not exist")
        raise RunAlreadyFinishedError(f"run_id '{run_id}' is already '{existing['status']}'")

    await _log_event(pool, run_id, "aborted", None, {"reason": reason} if reason else None)
    await redis_client.delete(_redis_key(run_id))
    return {"run_id": run_id, "status": "aborted"}


async def get_run_state(pool: asyncpg.Pool, redis_client: redis.Redis, run_id: str) -> dict[str, Any]:
    pointer = await _load_pointer(redis_client, run_id)
    if pointer is not None:
        parsed = await _load_definition(pool, pointer["definition_id"], pointer["definition_version"])
        step_id = pointer["current_step_id"]
        step_payload = (
            _prerequisites_step(parsed.tools) if step_id == PREREQUISITES_STEP_ID else _step_payload(parsed.step(step_id))
        )
        return {"run_id": run_id, "status": "in_progress", "step": step_payload}

    row = await pool.fetchrow("SELECT status FROM flow_runs WHERE run_id = $1", UUID(run_id))
    if row is None:
        raise RunNotFoundError(f"run_id '{run_id}' does not exist")
    return {"run_id": run_id, "status": row["status"], "step": None}


async def describe_in_progress(
    pool: asyncpg.Pool, redis_client: redis.Redis, runs: list[dict[str, Any]]
) -> dict[str, dict[str, Any]]:
    """Live position of in-progress runs, for listings (the portal's runs table and
    approval queue). `runs` items need `run_id`, `definition_id` and `definition_version`.
    Returns `{run_id: {"current_step_id", "awaiting_approval", "expired"}}`:
    - `expired`: the DB still says in_progress but the Redis pointer is gone (inactivity TTL),
      so nobody can advance it any more;
    - `awaiting_approval`: the current step has a required checkpoint nobody approved yet.
    """
    if not runs:
        return {}
    raws = await redis_client.mget([_redis_key(str(r["run_id"])) for r in runs])
    definitions: dict[tuple[str, int], FlowDefinitionSchema] = {}
    out: dict[str, dict[str, Any]] = {}
    for run, raw in zip(runs, raws):
        run_id = str(run["run_id"])
        if raw is None:
            out[run_id] = {"current_step_id": None, "awaiting_approval": False, "expired": True}
            continue
        pointer = json.loads(raw)
        step_id = pointer["current_step_id"]
        awaiting = False
        if step_id != PREREQUISITES_STEP_ID:
            key = (str(run["definition_id"]), int(run["definition_version"]))
            if key not in definitions:
                definitions[key] = await _load_definition(pool, key[0], key[1])
            step = definitions[key].step(step_id)
            pending = pointer.get("pending_checkpoint")
            awaiting = bool(
                step.checkpoint is not None and step.checkpoint.required and not (pending and pending.get("approved"))
            )
        out[run_id] = {"current_step_id": step_id, "awaiting_approval": awaiting, "expired": False}
    return out
