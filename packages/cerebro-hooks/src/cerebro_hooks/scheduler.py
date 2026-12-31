"""Claims due hooks and runs them in the background.

Any number of API processes may run a scheduler: a due hook is claimed under `FOR UPDATE SKIP
LOCKED` and its next time is moved in the same transaction, and a partial unique index allows one
running run per hook. After downtime a hook that is overdue runs once: the next time is computed
from now, never from the missed one. A run whose process died stops sending heartbeats and is
marked failed by any scheduler.
"""

import asyncio
import json
import logging
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

import asyncpg
import httpx

from cerebro_hooks import cron, execute
from cerebro_hooks.config import Settings

logger = logging.getLogger("cerebro_hooks.scheduler")

INTERRUPTED = "interrupted: the service stopped while it was running"


class AlreadyRunning(RuntimeError):
    pass


class Busy(RuntimeError):
    pass


def hook_from_row(row: asyncpg.Record) -> dict[str, Any]:
    hook = dict(row)
    if isinstance(hook.get("headers"), str):  # asyncpg does not decode jsonb
        hook["headers"] = json.loads(hook["headers"])
    return hook


INSERT_RUN = """
    INSERT INTO runs (hook_id, trigger, scheduled_for) VALUES ($1, $2, $3)
    ON CONFLICT (hook_id) WHERE status = 'running' DO NOTHING
    RETURNING *
"""


class Scheduler:
    def __init__(self, pool: asyncpg.Pool, settings: Settings):
        self.pool = pool
        self.settings = settings
        # Replaced by tests: the network of webhooks and of the runner.
        self.webhook_transport: httpx.AsyncBaseTransport | None = None
        self.runner_transport: httpx.AsyncBaseTransport | None = None
        self.tasks: set[asyncio.Task] = set()
        self._loop: asyncio.Task | None = None
        self._claiming = asyncio.Lock()
        self._testing = 0

    # ----------------------------------------------------------------- lifecycle

    def start(self) -> None:
        self._loop = asyncio.create_task(self._run_forever())

    async def stop(self) -> None:
        if self._loop is not None:
            self._loop.cancel()
            await asyncio.gather(self._loop, return_exceptions=True)
        for task in list(self.tasks):
            task.cancel()
        await asyncio.gather(*self.tasks, return_exceptions=True)

    async def join(self) -> None:
        """Waits for the runs in flight."""
        while self.tasks:
            await asyncio.gather(*self.tasks, return_exceptions=True)

    async def _run_forever(self) -> None:
        while True:
            try:
                await self.tick()
            except asyncio.CancelledError:
                raise
            except Exception:  # noqa: BLE001 - the database may be away for a while
                logger.exception("scheduler tick failed")
            await asyncio.sleep(self.settings.hooks_tick_seconds)

    # ----------------------------------------------------------------- claiming

    @property
    def free_slots(self) -> int:
        return max(0, self.settings.hooks_max_concurrent - len(self.tasks))

    async def fail_stale(self) -> None:
        await self.pool.execute(
            "UPDATE runs SET status = 'failed', finished_at = now(), error = $1 "
            "WHERE status = 'running' AND heartbeat_at < now() - $2::interval",
            INTERRUPTED,
            timedelta(seconds=self.settings.hooks_stale_seconds),
        )

    async def tick(self, now: datetime | None = None) -> int:
        """Starts what is due, up to the free slots; returns how many runs it started."""
        await self.fail_stale()
        async with self._claiming:
            if not self.free_slots:
                return 0
            claimed = await self._claim_due(now or datetime.now(UTC), self.free_slots)
            for hook, run in claimed:
                self._launch(hook, run["id"])
        return len(claimed)

    async def _claim_due(self, now: datetime, limit: int) -> list[tuple[dict[str, Any], asyncpg.Record]]:
        claimed = []
        async with self.pool.acquire() as conn, conn.transaction():
            rows = await conn.fetch(
                "SELECT h.* FROM hooks h WHERE h.enabled AND h.next_run_at <= $1 "
                "AND NOT EXISTS (SELECT 1 FROM runs r WHERE r.hook_id = h.id AND r.status = 'running') "
                "ORDER BY h.next_run_at LIMIT $2 FOR UPDATE OF h SKIP LOCKED",
                now,
                limit,
            )
            for row in rows:
                run = await conn.fetchrow(INSERT_RUN, row["id"], "schedule", row["next_run_at"])
                if run is None:
                    continue
                following = None
                if row["cron"] is not None:
                    try:
                        following = cron.next_run(row["cron"], row["timezone"], now)
                    except cron.CronError:
                        logger.exception("hook %s has a schedule that no longer works: disabling it", row["name"])
                await conn.execute(
                    "UPDATE hooks SET next_run_at = $2, enabled = $3 WHERE id = $1",
                    row["id"],
                    following,
                    following is not None,
                )
                claimed.append((hook_from_row(row), run))
        return claimed

    async def run_now(self, hook_id: UUID) -> asyncpg.Record:
        """Starts a manual run, without touching the schedule."""
        await self.fail_stale()
        async with self._claiming:
            if not self.free_slots:
                raise Busy
            async with self.pool.acquire() as conn, conn.transaction():
                row = await conn.fetchrow("SELECT * FROM hooks WHERE id = $1 FOR UPDATE", hook_id)
                run = None if row is None else await conn.fetchrow(INSERT_RUN, hook_id, "manual", None)
            if run is None:
                raise AlreadyRunning
            self._launch(hook_from_row(row), run["id"])
        return run

    async def test(self, hook: dict[str, Any]) -> execute.Outcome:
        """Runs a definition that is not saved, once, and records nothing."""
        if self._testing >= self.settings.hooks_max_concurrent:
            raise Busy
        self._testing += 1
        try:
            return await self._execute(hook)
        finally:
            self._testing -= 1

    # ----------------------------------------------------------------- running

    def _launch(self, hook: dict[str, Any], run_id: UUID) -> None:
        task = asyncio.create_task(self._run(hook, run_id))
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)

    async def _execute(self, hook: dict[str, Any]) -> execute.Outcome:
        if hook["kind"] == "webhook":
            return await execute.run_webhook(hook, self.settings, transport=self.webhook_transport)
        script = None
        if hook["script_id"] is not None:
            script = await self.pool.fetchval("SELECT content FROM scripts WHERE id = $1", hook["script_id"])
            if script is None:
                return execute.Outcome(False, attempts=0, error="the script of this hook no longer exists")
        return await execute.run_command(hook, script, self.settings, transport=self.runner_transport)

    async def _heartbeat(self, run_id: UUID, work: asyncio.Task) -> None:
        while True:
            await asyncio.sleep(self.settings.hooks_heartbeat_seconds)
            try:
                alive = await self.pool.fetchval(
                    "UPDATE runs SET heartbeat_at = now() WHERE id = $1 AND status = 'running' RETURNING true", run_id
                )
            except Exception:  # noqa: BLE001
                logger.exception("heartbeat of run %s failed", run_id)
                continue
            if not alive:  # the hook was deleted, or the run was given up as interrupted
                work.cancel()
                return

    async def _run(self, hook: dict[str, Any], run_id: UUID) -> None:
        work = asyncio.create_task(self._execute(hook))
        heartbeat = asyncio.create_task(self._heartbeat(run_id, work))
        try:
            outcome = await work
        except asyncio.CancelledError:
            work.cancel()
            await self._finish(hook["id"], run_id, execute.Outcome(False, error=INTERRUPTED))
            return
        except Exception as exc:  # noqa: BLE001 - a run always ends with a record
            # Only the type: a message could carry a secret.
            logger.error("run %s of hook %s failed inside the service: %s", run_id, hook["name"], type(exc).__name__)
            outcome = execute.Outcome(False, error=f"internal error: {type(exc).__name__}")
        finally:
            heartbeat.cancel()
        await self._finish(hook["id"], run_id, outcome)

    async def _finish(self, hook_id: UUID, run_id: UUID, outcome: execute.Outcome) -> None:
        await self.pool.execute(
            "UPDATE runs SET status = $2, finished_at = now(), attempts = $3, http_status = $4, exit_code = $5, "
            "output = $6, error = $7 WHERE id = $1 AND status = 'running'",
            run_id,
            "success" if outcome.ok else "failed",
            outcome.attempts,
            outcome.http_status,
            outcome.exit_code,
            outcome.output,
            outcome.error,
        )
        await self.pool.execute(
            "DELETE FROM runs WHERE hook_id = $1 AND status <> 'running' AND id NOT IN "
            "(SELECT id FROM runs WHERE hook_id = $1 ORDER BY started_at DESC, id LIMIT $2)",
            hook_id,
            self.settings.hooks_keep_runs,
        )
