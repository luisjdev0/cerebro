"""FastAPI app: projects, their ordered stages and their tasks (kanban board, stage view,
tasks across projects), health.

Who can do what (same model as the other modules):

- A project is a container, like a docs category: only the user who created it, or an
  administrator, changes its fields or stages, archives or deletes it.
- Tasks are content: created and edited by whoever can write in the project, under the
  ownership gate (`user`: their own, plus reading the projects a group names; `owner`: theirs and
  their group members'; `admin`: all).
- Progress, the current stage and a stage's state are derived, on every read, from the tasks the
  caller can see. Nothing of it is stored.

- A project owns a memory context and a document category, created, archived and deleted with it,
  or links to existing ones (`spaces.py`).
"""

import logging
import re
from contextlib import asynccontextmanager
from datetime import date, datetime, time, timedelta, timezone
from typing import Annotated, Any, Literal
from uuid import UUID
from zoneinfo import ZoneInfo, available_timezones

import asyncpg
from fastapi import Depends, FastAPI, Header, HTTPException, Path, Query, Request, status
from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, PlainSerializer, StringConstraints, field_validator, model_validator

from cerebro_planner import spaces
from cerebro_planner.auth import Principal, get_principal, require_scope
from cerebro_planner.config import Settings, get_settings, require_api_token
from cerebro_planner.db import apply_migrations, check_health, create_pool

logger = logging.getLogger("cerebro_planner.api")

STATUSES = ("pending", "in_progress", "blocked", "done")
TaskStatus = Literal["pending", "in_progress", "blocked", "done"]
StageState = Literal["pending", "in_progress", "done"]
DueFilter = Literal["overdue", "this_week", "none"]

SLUG_PATTERN = r"^[a-z0-9]+(?:-[a-z0-9]+)*$"
MAX_NAME_CHARS = 200
MAX_TITLE_CHARS = 500
MAX_PROJECT_DESCRIPTION_CHARS = 4000
MAX_TASK_DESCRIPTION_CHARS = 20_000
MAX_REASON_CHARS = 2000
MAX_STAGES = 50
EXCERPT_CHARS = 200
# Most tasks one timeline carries.
TIMELINE_TASKS = 5000
# Order of the statuses inside a stage and in the tasks across projects.
STATUS_RANK = "array_position(ARRAY['in_progress','blocked','pending','done']::text[], t.status)"
TIME_PATTERN = re.compile(r"([01]\d|2[0-3]):[0-5]\d")
# Names the system lists that are no IANA zone.
ZONES = frozenset(available_timezones()) - {"localtime", "Factory"}
# The instant a timed task is due; NULL without a time.
DUE_AT = "((t.due_date + t.due_time) AT TIME ZONE t.timezone)"


# --------------------------------------------------------------------------- models


def _empty_is_null(value: Any) -> Any:
    """An empty string clears an optional field, the same as null."""
    return None if isinstance(value, str) and not value.strip() else value


Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_NAME_CHARS)]
Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_TITLE_CHARS)]
OptionalDate = Annotated[date | None, BeforeValidator(_empty_is_null)]


def _clock_time(value: Any) -> Any:
    """Only `HH:MM`: no seconds, no offset (the zone goes in `timezone`)."""
    value = _empty_is_null(value)
    if value is None:
        return None
    if not isinstance(value, str) or not TIME_PATTERN.fullmatch(value):
        raise ValueError("a time is HH:MM, 24-hour")
    return time.fromisoformat(value)


OptionalTime = Annotated[time | None, BeforeValidator(_clock_time)]
TimeOut = Annotated[
    time | None, PlainSerializer(lambda t: None if t is None else t.strftime("%H:%M"), return_type=str | None)
]
ZoneName = Annotated[Annotated[str, StringConstraints(max_length=100)] | None, BeforeValidator(_empty_is_null)]
ProjectDescription = Annotated[
    Annotated[str, StringConstraints(max_length=MAX_PROJECT_DESCRIPTION_CHARS)] | None, BeforeValidator(_empty_is_null)
]
TaskDescription = Annotated[
    Annotated[str, StringConstraints(max_length=MAX_TASK_DESCRIPTION_CHARS)] | None, BeforeValidator(_empty_is_null)
]
Reason = Annotated[
    Annotated[str, StringConstraints(max_length=MAX_REASON_CHARS)] | None, BeforeValidator(_empty_is_null)
]
Reference = Annotated[Annotated[str, StringConstraints(max_length=100)] | None, BeforeValidator(_empty_is_null)]


ProjectStatus = Literal["active", "paused", "done", "cancelled"]


class StrictIn(BaseModel):
    """Base for INPUT models: an unknown field is a 422, never silently ignored."""

    model_config = ConfigDict(extra="forbid")


class StageCreate(StrictIn):
    name: Name = Field(description="Name, unique inside the project.")
    start_date: OptionalDate = Field(default=None, description="Date the stage is planned to start. Not after `target_date`.")
    target_date: OptionalDate = Field(default=None, description="Date the stage should be done by.")

    @model_validator(mode="after")
    def _dates_in_order(self) -> "StageCreate":
        if self.start_date and self.target_date and self.start_date > self.target_date:
            raise ValueError("start_date cannot be after target_date")
        return self


class StageAdd(StageCreate):
    position: int | None = Field(default=None, ge=0, description="Zero-based place among the stages. Last when missing.")


class StageUpdate(StrictIn):
    name: Name | None = Field(default=None, description="New name.")
    start_date: OptionalDate = Field(default=None, description="New start date; null or an empty string clears it.")
    target_date: OptionalDate = Field(default=None, description="New target date; null or an empty string clears it.")
    position: int | None = Field(default=None, ge=0, description="New zero-based place among the stages.")


class ProjectCreate(StrictIn):
    slug: str = Field(
        min_length=1,
        max_length=100,
        pattern=SLUG_PATTERN,
        description="Unique identifier (lowercase letters, numbers and hyphens). It cannot be changed; token and group scopes refer to it.",
    )
    name: Name = Field(description="Display name.")
    description: ProjectDescription = Field(default=None, description="What the project is.")
    target_date: OptionalDate = Field(default=None, description="Date the project should be done by.")
    memory_context: Reference = Field(
        default=None,
        description=(
            "Slug of an existing memory context to link to; it is never archived or deleted with the project. "
            "When missing, the project gets its own."
        ),
    )
    docs_category: Reference = Field(
        default=None,
        description=(
            "Slug of an existing document category to link to; it is never archived or deleted with the project. "
            "When missing, the project gets its own."
        ),
    )
    stages: list[StageCreate] = Field(default_factory=list, max_length=MAX_STAGES, description="Stages to create, in order.")

    @field_validator("stages")
    @classmethod
    def _unique_names(cls, stages: list[StageCreate]) -> list[StageCreate]:
        if len({s.name.lower() for s in stages}) != len(stages):
            raise ValueError("stage names must be different from each other")
        return stages


class ProjectUpdate(StrictIn):
    status: ProjectStatus | None = Field(default=None, description="Where it stands. It hides and locks nothing: archiving does that.")
    name: Name | None = Field(default=None, description="New display name.")
    description: ProjectDescription = Field(default=None, description="New description; null or an empty string clears it.")
    target_date: OptionalDate = Field(default=None, description="New target date; null or an empty string clears it.")
    memory_context: Reference = Field(default=None, description="Slug of a memory context to link to; null or an empty string clears it. A project's own context cannot be replaced.")
    docs_category: Reference = Field(default=None, description="Slug of a document category to link to; null or an empty string clears it. A project's own category cannot be replaced.")


class TaskCreate(StrictIn):
    title: Title = Field(description="What has to be done.")
    description: TaskDescription = Field(default=None, description="Details, in Markdown.")
    stage: str | None = Field(default=None, max_length=MAX_NAME_CHARS, description="Id or name of the stage. The current stage when missing.")
    status: TaskStatus = Field(default="pending", description="Column it starts in.")
    blocked_reason: Reason = Field(default=None, description="Why it is blocked. Only with `status` blocked.")
    start_date: OptionalDate = Field(default=None, description="Date it is planned to start. Not after `due_date`.")
    due_date: OptionalDate = Field(default=None, description="Date it is due.")
    start_time: OptionalTime = Field(default=None, description="Time it is planned to start, `HH:MM`. Needs `start_date` and `timezone`. All day without it.")
    due_time: OptionalTime = Field(default=None, description="Time it is due, `HH:MM`. Needs `due_date` and `timezone`. All day without it.")
    timezone: ZoneName = Field(default=None, description="IANA zone of the times, such as `Europe/Madrid`. Required with a time.")


class TaskUpdate(StrictIn):
    title: Title | None = Field(default=None, description="New title.")
    description: TaskDescription = Field(default=None, description="New details; null or an empty string clears them.")
    stage: str | None = Field(default=None, max_length=MAX_NAME_CHARS, description="Id or name of the stage to move it to.")
    status: TaskStatus | None = Field(default=None, description="New status. The task goes to the end of that column.")
    blocked_reason: Reason = Field(default=None, description="Why it is blocked. Only for a blocked task.")
    start_date: OptionalDate = Field(default=None, description="New start date; null or an empty string clears it.")
    due_date: OptionalDate = Field(default=None, description="New due date; null or an empty string clears it.")
    start_time: OptionalTime = Field(default=None, description="New start time, `HH:MM`; null or an empty string clears it. Send `timezone` with it. Clearing `start_date` clears it.")
    due_time: OptionalTime = Field(default=None, description="New due time, `HH:MM`; null or an empty string clears it. Send `timezone` with it. Clearing `due_date` clears it.")
    timezone: ZoneName = Field(default=None, description="IANA zone of the times. Required when a time is sent; changing it needs every time the task keeps.")


class TaskMove(StrictIn):
    status: TaskStatus | None = Field(default=None, description="Column to drop it in: `before_id` must be in it. The current status when missing, and then `before_id` may have any.")
    before_id: UUID | None = Field(default=None, description="Place it above this task. At the end when missing.")
    blocked_reason: Reason = Field(default=None, description="Why it is blocked. Only when the column is blocked.")


class ProjectRank(StrictIn):
    before_slug: str | None = Field(default=None, description="The project to place it above; null or missing puts it at the end.")


class TaskRank(StrictIn):
    before_id: UUID | None = Field(default=None, description="Place it above this task, of any status. At the end when missing.")


class Progress(BaseModel):
    done: int
    total: int


class StageRef(BaseModel):
    id: UUID
    name: str


class ProjectRef(BaseModel):
    slug: str
    name: str


class CurrentStage(StageRef):
    target_date: date | None
    position: int


class StageOut(BaseModel):
    id: UUID
    name: str
    position: int
    start_date: date | None
    target_date: date | None
    state: StageState
    progress: Progress


class ProjectSummary(BaseModel):
    """Where a project stands: a row of `GET /projects`."""

    slug: str
    name: str
    status: ProjectStatus
    excerpt: str | None
    target_date: date | None
    progress: Progress
    stage_count: int
    current_stage: CurrentStage | None
    blocked: int
    overdue: int
    archived_at: datetime | None


class ProjectOut(ProjectSummary):
    id: UUID
    description: str | None
    memory_context: str | None
    docs_category: str | None
    owns_memory_context: bool
    owns_docs_category: bool
    created_at: datetime
    updated_at: datetime
    stages: list[StageOut]


class ProjectList(BaseModel):
    items: list[ProjectSummary]
    total: int


class ProjectDeleteOut(BaseModel):
    slug: str
    status: str
    tasks_deleted: int
    memories_deleted: int
    documents_deleted: int


class ProjectDeletionPreviewOut(BaseModel):
    """What deleting a project would delete. "By others": created by someone else than the
    caller."""

    slug: str
    memory_context: str | None  # the project's own context; null when it owns none
    docs_category: str | None
    tasks: int
    tasks_by_others: int
    memories: int
    memories_by_others: int
    documents: int
    documents_by_others: int


class StageDeleteOut(BaseModel):
    id: UUID
    status: str
    tasks_deleted: int


class TaskSummary(BaseModel):
    id: UUID
    project: ProjectRef
    stage: StageRef
    title: str
    excerpt: str | None
    status: TaskStatus
    blocked_reason: str | None
    start_date: date | None
    due_date: date | None
    start_time: TimeOut
    due_time: TimeOut
    timezone: str | None
    started_at: datetime | None
    completed_at: datetime | None
    position: int
    owner_user_id: UUID | None
    created_by: str | None
    created_at: datetime
    updated_at: datetime


class TaskOut(TaskSummary):
    description: str | None


class TaskList(BaseModel):
    items: list[TaskSummary]
    total: int


class TaskDeleteOut(BaseModel):
    id: UUID
    status: str


class BoardColumn(BaseModel):
    status: TaskStatus
    total: int
    tasks: list[TaskSummary]


class BoardOut(BaseModel):
    project: ProjectOut
    columns: list[BoardColumn]


class StageWithTasks(StageOut):
    tasks: list[TaskSummary]


class StageViewOut(BaseModel):
    project: ProjectSummary
    stages: list[StageWithTasks]


class TimelineTask(BaseModel):
    id: UUID
    title: str
    status: TaskStatus
    start_date: date | None
    due_date: date | None
    start_time: TimeOut
    due_time: TimeOut
    timezone: str | None
    owner_user_id: UUID | None
    created_by: str | None
    can_edit: bool


class TimelineStage(StageOut):
    tasks: list[TimelineTask]


class TimelineProject(BaseModel):
    slug: str
    name: str
    status: ProjectStatus
    target_date: date | None
    archived_at: datetime | None
    progress: Progress
    can_edit: bool
    stages: list[TimelineStage]


class TimelineOut(BaseModel):
    projects: list[TimelineProject]
    truncated: bool


class StatsOut(BaseModel):
    projects: int
    stages: int
    tasks: int
    tasks_by_status: dict[str, int]
    overdue: int


class ProjectSize(BaseModel):
    project: str
    tasks: int
    chars: int


class PlannerSizeTotals(BaseModel):
    tasks: int
    chars: int


class LargestTask(BaseModel):
    project: str
    id: UUID
    title: str
    size_chars: int


class PlannerSizeOut(BaseModel):
    projects: list[ProjectSize]
    totals: PlannerSizeTotals
    top: list[LargestTask]


# --------------------------------------------------------------------------- derived values


def stage_state(total: int, done: int, started: int) -> str:
    """done: it has tasks and all are done. in_progress: some task is in progress, blocked or
    done. pending: otherwise."""
    if total and done == total:
        return "done"
    return "in_progress" if started else "pending"


def today_or_utc(today: date | None) -> date:
    return today or datetime.now(timezone.utc).date()


def end_of_week(day: date) -> date:
    """The Sunday of `day`'s week (weeks start on Monday)."""
    return day + timedelta(days=6 - day.weekday())


def overdue_condition(day: int) -> str:
    """A task (`t`) that is late. Without a time: its date is before the caller's day (parameter
    `$day`). With one: that moment has passed."""
    return (
        f"(CASE WHEN t.due_time IS NULL THEN t.due_date < ${day} ELSE {DUE_AT} < now() END) "
        "AND t.status <> 'done'"
    )


def read_condition(principal: Principal, params: list[Any]) -> str:
    """Which tasks (`t`, of a project `p`) the caller may read: the ownership gate, widened to the
    projects shared with a `user` by a group."""
    owner = principal.owner_filter
    if owner is None:
        return "true"
    if "user_id" in owner:
        params.append(owner["user_id"])
        condition = f"t.owner_user_id = ${len(params)}"
    else:
        params.append(owner["user_id_in"])
        condition = f"t.owner_user_id = ANY(${len(params)}::uuid[])"
    if principal.shared_projects:
        params.append(sorted(principal.shared_projects))
        condition = f"({condition} OR p.slug = ANY(${len(params)}::text[]))"
    return condition


def listed_condition(principal: Principal, params: list[Any]) -> str | None:
    """Which projects (`p`) a `user` is told about: those they created, hold tasks in, or a group
    grants by name. Using one by its exact slug is not limited by this."""
    if principal.access_level != "user" or principal.user_id is None:
        return None
    params.append(principal.user_id)
    user = len(params)
    params.append(sorted(principal.shared_projects))
    return (
        f"(p.created_by_user_id = ${user} OR p.slug = ANY(${len(params)}::text[]) OR EXISTS "
        f"(SELECT 1 FROM tasks own WHERE own.project_id = p.id AND own.owner_user_id = ${user}))"
    )


def may_write_task(principal: Principal, owner_user_id: UUID | None) -> bool:
    """For a task the caller can read: whether it is theirs to change. Only a `user` with projects
    shared by a group reads tasks they cannot write."""
    return not principal.shared_projects or owner_user_id == principal.user_id


def require_project_allowed(principal: Principal, slug: str) -> None:
    if not principal.project_allowed(slug):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"token '{principal.name}' is not allowed to access project '{slug}'",
        )


def require_may_modify(principal: Principal, project: asyncpg.Record) -> None:
    if not principal.may_modify(project["created_by_user_id"]):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"only the user who created project '{project['slug']}', or an admin, can modify it",
        )


def require_not_archived(project: asyncpg.Record) -> None:
    if project["archived_at"] is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"project '{project['slug']}' is archived - nothing can be created or edited in it until it is "
                "restored (POST /projects/{slug}/unarchive)"
            ),
        )


async def get_project_row(
    db: asyncpg.Pool | asyncpg.Connection, principal: Principal, slug: str, *, lock: str = ""
) -> asyncpg.Record:
    """The project by slug, after the scope gate. `lock` is a `FOR ...` clause."""
    require_project_allowed(principal, slug)
    row = await db.fetchrow(f"SELECT * FROM projects WHERE slug = $1 {lock}", slug)
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"project '{slug}' not found")
    return row


async def stage_rows(
    db: asyncpg.Pool | asyncpg.Connection, principal: Principal, project_ids: list[UUID], today: date
) -> dict[UUID, list[asyncpg.Record]]:
    """The stages of these projects, in order, with the counts of the tasks the caller can see."""
    params: list[Any] = [project_ids, today]
    visible = read_condition(principal, params)
    rows = await db.fetch(
        f"""
        SELECT s.id, s.project_id, s.name, s.position, s.start_date, s.target_date,
               count(t.id)::int AS total,
               count(t.id) FILTER (WHERE t.status = 'done')::int AS done,
               count(t.id) FILTER (WHERE t.status <> 'pending')::int AS started,
               count(t.id) FILTER (WHERE t.status = 'blocked')::int AS blocked,
               count(t.id) FILTER (WHERE {overdue_condition(2)})::int AS overdue
        FROM stages s
        JOIN projects p ON p.id = s.project_id
        LEFT JOIN tasks t ON t.stage_id = s.id AND {visible}
        WHERE s.project_id = ANY($1::uuid[])
        GROUP BY s.id
        ORDER BY s.position, s.created_at
        """,
        *params,
    )
    found: dict[UUID, list[asyncpg.Record]] = {}
    for row in rows:
        found.setdefault(row["project_id"], []).append(row)
    return found


def stage_out(row: asyncpg.Record) -> dict[str, Any]:
    return {
        "id": row["id"],
        "name": row["name"],
        "position": row["position"],
        "start_date": row["start_date"],
        "target_date": row["target_date"],
        "state": stage_state(row["total"], row["done"], row["started"]),
        "progress": {"done": row["done"], "total": row["total"]},
    }


def current_stage(stages: list[asyncpg.Record]) -> asyncpg.Record | None:
    """The first stage, in order, that is not done. None with no stages or all of them done."""
    return next((s for s in stages if stage_state(s["total"], s["done"], s["started"]) != "done"), None)


def project_summary(project: asyncpg.Record, stages: list[asyncpg.Record]) -> dict[str, Any]:
    current = current_stage(stages)
    return {
        "slug": project["slug"],
        "name": project["name"],
        "status": project["status"],
        "excerpt": (project["description"] or "")[:EXCERPT_CHARS] or None,
        "target_date": project["target_date"],
        "progress": {"done": sum(s["done"] for s in stages), "total": sum(s["total"] for s in stages)},
        "stage_count": len(stages),
        "current_stage": None
        if current is None
        else {key: current[key] for key in ("id", "name", "target_date", "position")},
        "blocked": sum(s["blocked"] for s in stages),
        "overdue": sum(s["overdue"] for s in stages),
        "archived_at": project["archived_at"],
    }


async def project_out(
    db: asyncpg.Pool | asyncpg.Connection, principal: Principal, project: asyncpg.Record, today: date
) -> dict[str, Any]:
    stages = (await stage_rows(db, principal, [project["id"]], today)).get(project["id"], [])
    return {
        **project_summary(project, stages),
        "id": project["id"],
        "description": project["description"],
        "memory_context": project["memory_context"],
        "docs_category": project["docs_category"],
        "owns_memory_context": project["owns_memory_context"],
        "owns_docs_category": project["owns_docs_category"],
        "created_at": project["created_at"],
        "updated_at": project["updated_at"],
        "stages": [stage_out(s) for s in stages],
    }


TASK_COLUMNS = f"""
    t.id, t.project_id, t.stage_id, t.title, t.description, t.status, t.blocked_reason, t.start_date, t.due_date,
    t.start_time, t.due_time, t.timezone,
    t.started_at, t.completed_at, t.position,
    t.owner_user_id, t.created_by, t.created_at, t.updated_at,
    left(t.description, {EXCERPT_CHARS}) AS excerpt,
    p.slug AS project_slug, p.name AS project_name, p.archived_at AS project_archived_at, s.name AS stage_name
"""
TASK_FROM = "tasks t JOIN projects p ON p.id = t.project_id JOIN stages s ON s.id = t.stage_id"


def ranker(principal: Principal) -> UUID:
    """Whose personal order applies. Tokens of no user (root, service) share one."""
    return principal.user_id or UUID(int=0)


def task_out(row: asyncpg.Record) -> dict[str, Any]:
    data = dict(row)
    data["project"] = {"slug": data.pop("project_slug"), "name": data.pop("project_name")}
    data["stage"] = {"id": data.pop("stage_id"), "name": data.pop("stage_name")}
    data.pop("project_id")
    data.pop("project_archived_at")
    return data


async def require_task(
    db: asyncpg.Pool | asyncpg.Connection,
    principal: Principal,
    task_id: UUID,
    *,
    write: bool = True,
    lock: str = "",
) -> asyncpg.Record:
    """The task if the caller may act on it. Ownership is part of the lookup, so someone else's
    task is the same 404 as a missing one, and it is checked before the project gate, whose 403
    would reveal that it exists. `write` requires ownership: a task only readable is a 403."""
    params: list[Any] = [task_id]
    visible = read_condition(principal, params)
    row = await db.fetchrow(f"SELECT {TASK_COLUMNS} FROM {TASK_FROM} WHERE t.id = $1 AND {visible} {lock}", *params)
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="task not found")
    require_project_allowed(principal, row["project_slug"])
    if write and not may_write_task(principal, row["owner_user_id"]):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="you can read this task, but only its owner can change it",
        )
    return row


async def find_stage(db: asyncpg.Connection, project: asyncpg.Record, reference: str) -> UUID:
    """The stage of `project` with that id or (case-insensitive) name."""
    stages = await db.fetch("SELECT id, name FROM stages WHERE project_id = $1 ORDER BY position", project["id"])
    wanted = reference.strip().lower()
    for stage in stages:
        if wanted in (str(stage["id"]), stage["name"].lower()):
            return stage["id"]
    names = ", ".join(f"'{s['name']}'" for s in stages) or "none"
    raise HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail=f"project '{project['slug']}' has no stage '{reference}'. Its stages: {names}",
    )


async def check_zone(db: asyncpg.Connection, name: str) -> None:
    """The zone must be known both here and to Postgres, which works out what is overdue."""
    if name in ZONES:
        try:
            ZoneInfo(name)
        except (KeyError, ValueError, OSError):
            pass
        else:
            if await db.fetchval("SELECT EXISTS (SELECT 1 FROM pg_timezone_names WHERE name = $1)", name):
                return
    raise HTTPException(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        detail=f"unknown time zone '{name}' (use an IANA name such as Europe/Madrid)",
    )


def check_times(task: dict[str, Any]) -> None:
    """The rules of the times, on a task as it would be left."""
    problem = None
    for which in ("start", "due"):
        if task[f"{which}_time"] is not None and task[f"{which}_date"] is None:
            problem = f"{which}_time needs {which}_date"
    timed = task["start_time"] is not None or task["due_time"] is not None
    if problem is None and timed and task["timezone"] is None:
        problem = "a time needs `timezone`, an IANA name such as Europe/Madrid"
    if problem is None and task["start_date"] is not None and task["start_date"] == task["due_date"]:
        if None not in (task["start_time"], task["due_time"]) and task["start_time"] > task["due_time"]:
            problem = "start_time cannot be after due_time"
    if problem:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=problem)


def require_zone_with_times(sent: dict[str, Any]) -> None:
    """A time that is sent names its zone: nothing is assumed, neither UTC nor the task's."""
    if (sent.get("start_time") or sent.get("due_time")) and not sent.get("timezone"):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="a time needs `timezone`, an IANA name such as Europe/Madrid",
        )


def apply_times(task: asyncpg.Record, fields: dict[str, Any]) -> None:
    """Completes and checks the dates and times of an edit of `task`, in place in `fields`."""
    require_zone_with_times(fields)
    for which in ("start", "due"):
        if f"{which}_date" in fields and fields[f"{which}_date"] is None:
            fields.setdefault(f"{which}_time", None)
    keys = ("start_date", "due_date", "start_time", "due_time", "timezone")
    left = {key: fields.get(key, task[key]) for key in keys}
    check_times(left)
    if left["start_time"] is None and left["due_time"] is None:
        if "timezone" in fields or task["timezone"] is not None:
            fields["timezone"] = None
        return
    # Another zone would move the moment of a time that stays as it is written.
    if left["timezone"] != task["timezone"]:
        kept = [k for k in ("start_time", "due_time") if k not in fields and task[k] is not None]
        if kept:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"the task's times are in {task['timezone']}: send {' and '.join(kept)} too to change the zone",
            )


async def end_of_project(db: asyncpg.Connection, project_id: UUID) -> int:
    """The position after every task of the project, so also the end of any column."""
    return await db.fetchval("SELECT coalesce(max(position), -1) + 1 FROM tasks WHERE project_id = $1", project_id)


def check_reason(task_status: str, reason: str | None) -> None:
    if reason is not None and task_status != "blocked":
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="blocked_reason only goes with the status 'blocked'",
        )


def refuse_null(fields: dict[str, Any], *names: str) -> None:
    for name in names:
        if name in fields and fields[name] is None:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=f"{name} cannot be null")


def check_dates(start: date | None, end: date | None, end_name: str) -> None:
    if start and end and start > end:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=f"start_date cannot be after {end_name}"
        )


async def record_status(db: asyncpg.Connection, task_id: UUID, old: str | None, new: str, author: str) -> None:
    """Stamps `started_at`/`completed_at` for the new status and adds the change to the history."""
    await db.execute(
        """
        UPDATE tasks SET
            started_at = CASE WHEN $2::text = 'pending' THEN NULL
                              WHEN $2::text IN ('in_progress','blocked') THEN coalesce(started_at, now())
                              ELSE started_at END,
            completed_at = CASE WHEN $2::text = 'done' THEN now() END
        WHERE id = $1
        """,
        task_id,
        new,
    )
    await db.execute(
        "INSERT INTO task_status_history (task_id, from_status, to_status, changed_by) VALUES ($1, $2, $3, $4)",
        task_id,
        old,
        new,
        author,
    )


def duplicate_stage(name: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"the project already has a stage '{name}'")


async def order_stages(db: asyncpg.Connection, project_id: UUID, moved: UUID | None, position: int | None) -> None:
    """Renumbers the stages 0..n-1, putting `moved` at `position` (at the end when None)."""
    ids = [
        r["id"]
        for r in await db.fetch("SELECT id FROM stages WHERE project_id = $1 ORDER BY position, created_at", project_id)
    ]
    if moved is not None:
        ids.remove(moved)
        ids.insert(len(ids) if position is None else position, moved)
    await db.execute(
        "UPDATE stages s SET position = n.ordinality - 1 FROM unnest($1::uuid[]) WITH ORDINALITY AS n(id, ordinality) "
        "WHERE s.id = n.id",
        ids,
    )


# --------------------------------------------------------------------------- app wiring


Today = Annotated[
    date | None,
    Query(description="The caller's current date, which decides what is overdue. Today in UTC when missing."),
]
Slug = Annotated[str, Path(description="Slug of the project.")]
StageId = Annotated[UUID, Path(description="Id of the stage.")]
TaskId = Annotated[UUID, Path(description="Id of the task.")]


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        require_api_token(settings.api_token)
        pool = await create_pool(settings)
        applied = await apply_migrations(pool, settings)
        if applied:
            logger.info("applied migrations: %s", applied)

        app.state.pool = pool
        app.state.settings = settings
        try:
            yield
        finally:
            await pool.close()

    # No Swagger or ReDoc pages: they load scripts from a CDN on the portal's origin. The API reference
    # is /docs/api of the documentation site; /openapi.json stays.
    app = FastAPI(title="cerebro-planner", version="0.1.0", lifespan=lifespan, docs_url=None, redoc_url=None)

    def get_pool(request: Request) -> asyncpg.Pool:
        return request.app.state.pool

    def created_by_name(
        principal: Annotated[Principal, Depends(get_principal)],
        x_agent_name: Annotated[str | None, Header(description=(
            "Name of the calling agent, recorded as the author. Only used with the root token; any "
            "other token is recorded under its own name."
        ))] = None,
    ) -> str:
        if not principal.is_root:
            return principal.name
        return x_agent_name or "unknown"

    Pool = Annotated[asyncpg.Pool, Depends(get_pool)]
    Reader = Annotated[Principal, Depends(require_scope("read"))]
    Writer = Annotated[Principal, Depends(require_scope("write"))]

    # ---------------------------------------------------------------- service and insights

    @app.get(
        "/health",
        tags=["Service"],
        summary="Check that the service is up",
        description="Answers `ok` when the service can reach its database. Needs no token.",
    )
    async def health(request: Request) -> dict[str, Any]:
        if not await check_health(request.app.state.pool):
            raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="database unreachable")
        return {"status": "ok"}

    def scoped_projects(principal: Principal, params: list[Any], include_archived: bool) -> list[str]:
        """Conditions of the projects (`p`) a listing covers: scope and archive."""
        filters = ["true"]
        if not include_archived:
            filters.append("p.archived_at IS NULL")
        if principal.allowed_projects is not None:
            params.append(list(principal.allowed_projects))
            filters.append(f"p.slug = ANY(${len(params)}::text[])")
        return filters

    @app.get(
        "/stats",
        response_model=StatsOut,
        tags=["Insights"],
        summary="Get planner statistics",
        description="Counts of projects, stages and tasks visible to the token.",
    )
    async def get_stats(
        pool: Pool,
        principal: Reader,
        include_archived: Annotated[bool, Query(description="Also count archived projects.")] = False,
        today: Today = None,
    ):
        params: list[Any] = []
        filters = scoped_projects(principal, params, include_archived)
        listed = listed_condition(principal, params)
        if listed:
            filters.append(listed)
        counts = await pool.fetchrow(
            f"""
            SELECT count(*)::int AS projects,
                   coalesce(sum((SELECT count(*) FROM stages s WHERE s.project_id = p.id)), 0)::int AS stages
            FROM projects p WHERE {' AND '.join(filters)}
            """,
            *params,
        )
        task_params: list[Any] = [today_or_utc(today)]
        task_filters = scoped_projects(principal, task_params, include_archived)
        task_filters.append(read_condition(principal, task_params))
        rows = await pool.fetch(
            f"""
            SELECT t.status, count(*)::int AS n,
                   count(*) FILTER (WHERE {overdue_condition(1)})::int AS overdue
            FROM tasks t JOIN projects p ON p.id = t.project_id
            WHERE {' AND '.join(task_filters)} GROUP BY t.status
            """,
            *task_params,
        )
        by_status = {s: 0 for s in STATUSES} | {r["status"]: r["n"] for r in rows}
        return StatsOut(
            projects=counts["projects"],
            stages=counts["stages"],
            tasks=sum(by_status.values()),
            tasks_by_status=by_status,
            overdue=sum(r["overdue"] for r in rows),
        )

    @app.get(
        "/size",
        response_model=PlannerSizeOut,
        tags=["Insights"],
        summary="Get stored size",
        description="Characters stored in tasks per project, largest first, in total, and the largest tasks.",
    )
    async def get_size(
        pool: Pool,
        principal: Reader,
        project: Annotated[str | None, Query(description="Only this project (slug).")] = None,
        top: Annotated[int, Query(ge=1, le=50, description="How many of the largest items to list.")] = 10,
        include_archived: Annotated[bool, Query(description="Also count archived projects.")] = False,
    ):
        params: list[Any] = []
        if project is not None:
            require_project_allowed(principal, project)
            params.append(project)
            filters = ["p.slug = $1"]
        else:
            filters = scoped_projects(principal, params, include_archived)
        filters.append(read_condition(principal, params))
        where = " AND ".join(filters)
        size = (
            "char_length(t.title) + coalesce(char_length(t.description), 0) "
            "+ coalesce(char_length(t.blocked_reason), 0)"
        )
        rows = await pool.fetch(
            f"SELECT p.slug AS project, count(*)::int AS tasks, sum({size})::int AS chars "
            f"FROM tasks t JOIN projects p ON p.id = t.project_id WHERE {where} "
            "GROUP BY p.slug ORDER BY chars DESC, p.slug",
            *params,
        )
        largest = await pool.fetch(
            f"SELECT p.slug AS project, t.id, t.title, {size} AS size_chars "
            f"FROM tasks t JOIN projects p ON p.id = t.project_id WHERE {where} "
            f"ORDER BY size_chars DESC, t.id LIMIT ${len(params) + 1}",
            *params,
            top,
        )
        projects = [ProjectSize(**dict(r)) for r in rows]
        return PlannerSizeOut(
            projects=projects,
            totals=PlannerSizeTotals(tasks=sum(p.tasks for p in projects), chars=sum(p.chars for p in projects)),
            top=[LargestTask(**dict(r)) for r in largest],
        )

    # ---------------------------------------------------------------- projects

    @app.post(
        "/projects",
        status_code=status.HTTP_201_CREATED,
        response_model=ProjectOut,
        tags=["Projects"],
        summary="Create a project",
        description=(
            "Creates a project, optionally with its stages. The slug must be unique. The project gets a memory "
            "context and a document category of its own, named after it, unless `memory_context` or "
            "`docs_category` links it to an existing one."
        ),
    )
    async def create_project(
        body: ProjectCreate,
        pool: Pool,
        principal: Writer,
        author: Annotated[str, Depends(created_by_name)],
    ):
        require_project_allowed(principal, body.slug)
        async with pool.acquire() as conn:
            async with conn.transaction():
                # A slug that a group's access names can only be taken by an admin: every task
                # filed in it becomes readable by the group.
                if principal.access_level != "admin" and await conn.fetchval(
                    "SELECT EXISTS (SELECT 1 FROM cerebro_auth.group_scopes "
                    "WHERE module_scopes -> 'planner' -> 'projects' ? $1)",
                    body.slug,
                ):
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail=f"project slug '{body.slug}' is reserved by a group's access - only an admin can use it",
                    )
                try:
                    project = await conn.fetchrow(
                        """
                        INSERT INTO projects (slug, name, description, target_date, memory_context,
                                              docs_category, created_by_user_id)
                        VALUES ($1, $2, $3, $4, $5, $6, $7) RETURNING *
                        """,
                        body.slug,
                        body.name,
                        body.description,
                        body.target_date,
                        body.memory_context,
                        body.docs_category,
                        principal.user_id,
                    )
                except asyncpg.UniqueViolationError as exc:
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT, detail=f"project slug '{body.slug}' already exists"
                    ) from exc
                for module in spaces.MODULES:
                    linked = getattr(body, module.column)
                    if linked is not None:
                        await spaces.require_visible(conn, principal, module, linked)
                        continue
                    owned = await spaces.create(conn, module, body.slug, body.name, principal.user_id, author)
                    # the column names are those of spaces.MODULES, never anything the caller wrote
                    project = await conn.fetchrow(
                        f"UPDATE projects SET {module.column} = $2, {module.owns} = true WHERE id = $1 RETURNING *",
                        project["id"],
                        owned,
                    )
                await conn.executemany(
                    "INSERT INTO stages (project_id, name, start_date, target_date, position) VALUES ($1, $2, $3, $4, $5)",
                    [(project["id"], s.name, s.start_date, s.target_date, i) for i, s in enumerate(body.stages)],
                )
                return await project_out(conn, principal, project, today_or_utc(None))

    @app.get(
        "/projects",
        response_model=ProjectList,
        tags=["Projects"],
        summary="List projects and where each stands",
        description="The projects the token can see, in the caller's own order (`/projects/{slug}/rank`) and then oldest first, each with its progress, current stage and blocked and overdue tasks.",
    )
    async def list_projects(
        pool: Pool,
        principal: Reader,
        include_archived: Annotated[bool, Query(description="Also list archived projects.")] = False,
        status_: Annotated[ProjectStatus | None, Query(alias="status", description="Only projects with this status.")] = None,
        limit: Annotated[int, Query(ge=1, le=100, description="Page size.")] = 50,
        offset: Annotated[int, Query(ge=0, description="Projects to skip.")] = 0,
        today: Today = None,
    ):
        params: list[Any] = []
        filters = scoped_projects(principal, params, include_archived)
        listed = listed_condition(principal, params)
        if listed:
            filters.append(listed)
        if status_ is not None:
            params.append(status_)
            filters.append(f"p.status = ${len(params)}")
        where = " AND ".join(filters)
        total = await pool.fetchval(f"SELECT count(*) FROM projects p WHERE {where}", *params)
        rows = await pool.fetch(
            f"SELECT p.* FROM projects p LEFT JOIN project_ranks r ON r.project_id = p.id AND r.user_id = ${len(params) + 1} "
            f"WHERE {where} ORDER BY r.position NULLS LAST, p.created_at, p.slug "
            f"LIMIT ${len(params) + 2} OFFSET ${len(params) + 3}",
            *params,
            ranker(principal),
            limit,
            offset,
        )
        stages = await stage_rows(pool, principal, [r["id"] for r in rows], today_or_utc(today))
        return {"items": [project_summary(r, stages.get(r["id"], [])) for r in rows], "total": total}

    @app.get(
        "/projects/{slug}",
        response_model=ProjectOut,
        tags=["Projects"],
        summary="Get a project",
        description="A project with its stages, their state and progress. Archived ones are read the same way.",
    )
    async def get_project(slug: Slug, pool: Pool, principal: Reader, today: Today = None):
        project = await get_project_row(pool, principal, slug)
        return await project_out(pool, principal, project, today_or_utc(today))

    @app.post(
        "/projects/{slug}/rank",
        status_code=status.HTTP_204_NO_CONTENT,
        tags=["Projects"],
        summary="Order a project among your own",
        description=(
            "Places a project above another, or at the end, in the caller's own order of `GET /projects`. A "
            "personal view: the project and what other people see do not change."
        ),
    )
    async def rank_project(slug: Slug, body: ProjectRank, pool: Pool, principal: Writer):
        if body.before_slug == slug:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="a project cannot go above itself")
        user = ranker(principal)
        async with pool.acquire() as conn:
            async with conn.transaction():
                await conn.execute("SELECT pg_advisory_xact_lock(hashtext($1))", f"project_ranks:{user}")
                await get_project_row(conn, principal, slug)
                params: list[Any] = []
                filters = scoped_projects(principal, params, True)
                listed = listed_condition(principal, params)
                if listed:
                    filters.append(listed)
                params.append(user)
                rows = await conn.fetch(
                    f"SELECT p.id, p.slug FROM projects p "
                    f"LEFT JOIN project_ranks r ON r.project_id = p.id AND r.user_id = ${len(params)} "
                    f"WHERE {' AND '.join(filters)} ORDER BY r.position NULLS LAST, p.created_at, p.slug",
                    *params,
                )
                ids = {r["slug"]: r["id"] for r in rows}
                order = [s for s in ids if s != slug]
                if slug not in ids or (body.before_slug is not None and body.before_slug not in ids):
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail="that project is not in your list - read your projects again",
                    )
                order.insert(len(order) if body.before_slug is None else order.index(body.before_slug), slug)
                await conn.execute(
                    "INSERT INTO project_ranks (user_id, project_id, position) "
                    "SELECT $1, n.id, n.ordinality - 1 FROM unnest($2::uuid[]) WITH ORDINALITY AS n(id, ordinality) "
                    "ON CONFLICT (user_id, project_id) DO UPDATE SET position = excluded.position",
                    user,
                    [ids[s] for s in order],
                )

    @app.patch(
        "/projects/{slug}",
        response_model=ProjectOut,
        tags=["Projects"],
        summary="Edit a project",
        description="Changes the fields that are sent. Only its creator or an admin can.",
    )
    async def update_project(slug: Slug, body: ProjectUpdate, pool: Pool, principal: Writer):
        fields = body.model_dump(exclude_unset=True)
        refuse_null(fields, "name", "status")
        async with pool.acquire() as conn:
            async with conn.transaction():
                project = await get_project_row(conn, principal, slug, lock="FOR UPDATE")
                require_may_modify(principal, project)
                for module in spaces.MODULES:
                    if module.column not in fields or fields[module.column] == project[module.column]:
                        continue
                    if project[module.owns]:
                        raise HTTPException(
                            status_code=status.HTTP_409_CONFLICT,
                            detail=(
                                f"project '{slug}' owns its {module.noun} '{project[module.column]}': it cannot "
                                "be replaced or removed"
                            ),
                        )
                    if fields[module.column] is not None:
                        await spaces.require_visible(conn, principal, module, fields[module.column])
                if fields:
                    # the names are those of ProjectUpdate, never anything the caller wrote
                    sets = ", ".join(f"{name} = ${i}" for i, name in enumerate(fields, start=2))
                    project = await conn.fetchrow(
                        f"UPDATE projects SET {sets}, updated_at = now() WHERE id = $1 RETURNING *",
                        project["id"],
                        *fields.values(),
                    )
                return await project_out(conn, principal, project, today_or_utc(None))

    async def set_archived(
        pool: asyncpg.Pool, principal: Principal, slug: str, archived: bool, author: str
    ) -> dict[str, Any]:
        async with pool.acquire() as conn:
            async with conn.transaction():
                project = await get_project_row(conn, principal, slug, lock="FOR UPDATE")
                require_may_modify(principal, project)
                # Archiving twice keeps the first date.
                project = await conn.fetchrow(
                    "UPDATE projects SET archived_at = CASE WHEN $2 THEN coalesce(archived_at, now()) END, "
                    "updated_at = now() WHERE id = $1 RETURNING *",
                    project["id"],
                    archived,
                )
                await spaces.archive(conn, project, archived, author)
                return await project_out(conn, principal, project, today_or_utc(None))

    @app.post(
        "/projects/{slug}/archive",
        response_model=ProjectOut,
        tags=["Projects"],
        summary="Archive a project",
        description=(
            "Takes a project and its tasks out of listings, and refuses new or edited stages and tasks in it. "
            "The context and category it owns are archived with it; linked ones are left as they are. "
            "Nothing is deleted: it is still read by its slug. Only its creator or an admin can."
        ),
    )
    async def archive_project(
        slug: Slug, pool: Pool, principal: Writer, author: Annotated[str, Depends(created_by_name)]
    ):
        return await set_archived(pool, principal, slug, True, author)

    @app.post(
        "/projects/{slug}/unarchive",
        response_model=ProjectOut,
        tags=["Projects"],
        summary="Restore a project",
        description=(
            "Brings an archived project back, with the context and category it owns. Only its creator or an "
            "admin can."
        ),
    )
    async def unarchive_project(
        slug: Slug, pool: Pool, principal: Writer, author: Annotated[str, Depends(created_by_name)]
    ):
        return await set_archived(pool, principal, slug, False, author)

    async def deletion_preview(
        conn: asyncpg.Connection, principal: Principal, project: asyncpg.Record
    ) -> ProjectDeletionPreviewOut:
        tasks = await conn.fetchrow(
            "SELECT count(*)::int AS total, "
            "count(*) FILTER (WHERE owner_user_id IS DISTINCT FROM $2)::int AS by_others "
            "FROM tasks WHERE project_id = $1",
            project["id"],
            principal.user_id,
        )
        memory = await spaces.count(conn, project, spaces.MEMORY, principal.user_id)
        docs = await spaces.count(conn, project, spaces.DOCS, principal.user_id)
        return ProjectDeletionPreviewOut(
            slug=project["slug"],
            memory_context=memory.slug,
            docs_category=docs.slug,
            tasks=tasks["total"],
            tasks_by_others=tasks["by_others"],
            memories=memory.total,
            memories_by_others=memory.by_others,
            documents=docs.total,
            documents_by_others=docs.by_others,
        )

    @app.get(
        "/projects/{slug}/deletion-preview",
        response_model=ProjectDeletionPreviewOut,
        tags=["Projects"],
        summary="See what deleting a project would delete",
        description=(
            "Counts the tasks of a project and the memories and documents of the context and category it owns, "
            "and how many of each someone else than the caller created. Only its creator or an admin can."
        ),
    )
    async def get_deletion_preview(slug: Slug, pool: Pool, principal: Reader):
        async with pool.acquire() as conn:
            async with conn.transaction():
                project = await get_project_row(conn, principal, slug)
                require_may_modify(principal, project)
                return await deletion_preview(conn, principal, project)

    @app.delete(
        "/projects/{slug}",
        response_model=ProjectDeleteOut,
        tags=["Projects"],
        summary="Delete a project",
        description=(
            "Permanently deletes a project and its stages, with the memory context and document category it "
            "owns: all their memories, documents and history, whoever created them. Linked ones are kept. It "
            "fails with 409 while there are tasks, memories or documents, unless `force=true`. Only its "
            "creator or an admin can; a token whose own limits leave out that content cannot delete it."
        ),
    )
    async def delete_project(
        slug: Slug,
        pool: Pool,
        principal: Writer,
        author: Annotated[str, Depends(created_by_name)],
        force: Annotated[bool, Query(description="Also permanently delete its tasks, memories and documents.")] = False,
    ):
        async with pool.acquire() as conn:
            async with conn.transaction():
                project = await get_project_row(conn, principal, slug, lock="FOR UPDATE")
                require_may_modify(principal, project)
                found = await deletion_preview(conn, principal, project)
                for module, owned, total in (
                    (spaces.MEMORY, found.memory_context, found.memories),
                    (spaces.DOCS, found.docs_category, found.documents),
                ):
                    if owned is not None and total and not spaces.token_reaches(principal, module, owned):
                        raise HTTPException(
                            status_code=status.HTTP_403_FORBIDDEN,
                            detail=(
                                f"token '{principal.name}' cannot reach the {module.noun} '{owned}' of project "
                                f"'{slug}', which holds content: it cannot delete it"
                            ),
                        )
                if (found.tasks or found.memories or found.documents) and not force:
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail=(
                            f"project '{slug}' still has {found.tasks} tasks, {found.memories} memories "
                            f"({found.memories_by_others} created by others) and {found.documents} documents "
                            f"({found.documents_by_others} created by others) - archive it instead, or pass "
                            "force=true to delete them with it"
                        ),
                    )
                await spaces.delete(conn, project, author)
                await conn.execute("DELETE FROM projects WHERE id = $1", project["id"])
        return ProjectDeleteOut(
            slug=slug,
            status="deleted",
            tasks_deleted=found.tasks,
            memories_deleted=found.memories,
            documents_deleted=found.documents,
        )

    # ---------------------------------------------------------------- stages

    async def writable_definition(conn: asyncpg.Connection, principal: Principal, slug: str) -> asyncpg.Record:
        """The project, locked, when the caller may change its stages."""
        project = await get_project_row(conn, principal, slug, lock="FOR NO KEY UPDATE")
        require_may_modify(principal, project)
        require_not_archived(project)
        return project

    async def require_stage(conn: asyncpg.Connection, project: asyncpg.Record, stage_id: UUID) -> asyncpg.Record:
        row = await conn.fetchrow(
            "SELECT * FROM stages WHERE id = $1 AND project_id = $2", stage_id, project["id"]
        )
        if row is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="stage not found")
        return row

    @app.post(
        "/projects/{slug}/stages",
        status_code=status.HTTP_201_CREATED,
        response_model=ProjectOut,
        tags=["Stages"],
        summary="Add a stage",
        description="Adds a stage to a project. Only the project's creator or an admin can.",
    )
    async def add_stage(slug: Slug, body: StageAdd, pool: Pool, principal: Writer):
        async with pool.acquire() as conn:
            async with conn.transaction():
                project = await writable_definition(conn, principal, slug)
                count = await conn.fetchval("SELECT count(*) FROM stages WHERE project_id = $1", project["id"])
                if count >= MAX_STAGES:
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT, detail=f"a project has at most {MAX_STAGES} stages"
                    )
                try:
                    stage_id = await conn.fetchval(
                        "INSERT INTO stages (project_id, name, start_date, target_date, position) "
                        "VALUES ($1, $2, $3, $4, $5) RETURNING id",
                        project["id"],
                        body.name,
                        body.start_date,
                        body.target_date,
                        count,
                    )
                except asyncpg.UniqueViolationError as exc:
                    raise duplicate_stage(body.name) from exc
                await order_stages(conn, project["id"], stage_id, body.position)
                return await project_out(conn, principal, project, today_or_utc(None))

    @app.patch(
        "/projects/{slug}/stages/{stage_id}",
        response_model=ProjectOut,
        tags=["Stages"],
        summary="Edit or reorder a stage",
        description="Renames a stage, changes its target date or its place. Only the project's creator or an admin can.",
    )
    async def update_stage(slug: Slug, stage_id: StageId, body: StageUpdate, pool: Pool, principal: Writer):
        fields = body.model_dump(exclude_unset=True)
        refuse_null(fields, "name", "position")
        async with pool.acquire() as conn:
            async with conn.transaction():
                project = await writable_definition(conn, principal, slug)
                stage = await require_stage(conn, project, stage_id)
                check_dates(
                    fields.get("start_date", stage["start_date"]),
                    fields.get("target_date", stage["target_date"]),
                    "target_date",
                )
                position = fields.pop("position", None)
                if fields:
                    sets = ", ".join(f"{name} = ${i}" for i, name in enumerate(fields, start=2))
                    try:
                        await conn.execute(
                            f"UPDATE stages SET {sets}, updated_at = now() WHERE id = $1", stage_id, *fields.values()
                        )
                    except asyncpg.UniqueViolationError as exc:
                        raise duplicate_stage(body.name or "") from exc
                if position is not None:
                    await order_stages(conn, project["id"], stage_id, position)
                return await project_out(conn, principal, project, today_or_utc(None))

    @app.delete(
        "/projects/{slug}/stages/{stage_id}",
        response_model=StageDeleteOut,
        tags=["Stages"],
        summary="Delete a stage",
        description=(
            "Deletes a stage. It fails with 409 while it has tasks, unless `force=true`, which deletes them "
            "too. Only the project's creator or an admin can."
        ),
    )
    async def delete_stage(
        slug: Slug,
        stage_id: StageId,
        pool: Pool,
        principal: Writer,
        force: Annotated[bool, Query(description="Also permanently delete its tasks.")] = False,
    ):
        async with pool.acquire() as conn:
            async with conn.transaction():
                project = await writable_definition(conn, principal, slug)
                await require_stage(conn, project, stage_id)
                tasks = await conn.fetchval("SELECT count(*) FROM tasks WHERE stage_id = $1", stage_id)
                if tasks and not force:
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail=f"the stage still has {tasks} tasks - move them, or pass force=true to delete them",
                    )
                await conn.execute("DELETE FROM stages WHERE id = $1", stage_id)
                await order_stages(conn, project["id"], None, None)
        return StageDeleteOut(id=stage_id, status="deleted", tasks_deleted=tasks)

    # ---------------------------------------------------------------- views of one project

    @app.get(
        "/projects/{slug}/board",
        response_model=BoardOut,
        tags=["Projects"],
        summary="Get the kanban board",
        description="The tasks of a project in four columns, one per status, in their order.",
    )
    async def get_board(
        slug: Slug,
        pool: Pool,
        principal: Reader,
        stage: Annotated[str | None, Query(description="Only the tasks of this stage (id or name).")] = None,
        limit: Annotated[int, Query(ge=1, le=200, description="Most tasks per column. `total` says how many there are.")] = 100,
        today: Today = None,
    ):
        async with pool.acquire() as conn:
            project = await get_project_row(conn, principal, slug)
            params: list[Any] = [project["id"]]
            filters = ["t.project_id = $1"]
            if stage is not None:
                params.append(await find_stage(conn, project, stage))
                filters.append(f"t.stage_id = ${len(params)}")
            filters.append(read_condition(principal, params))
            where = " AND ".join(filters)
            columns = []
            for column in STATUSES:
                values = [*params, column]
                condition = f"{where} AND t.status = ${len(values)}"
                total = await conn.fetchval(f"SELECT count(*) FROM {TASK_FROM} WHERE {condition}", *values)
                rows = await conn.fetch(
                    f"SELECT {TASK_COLUMNS} FROM {TASK_FROM} WHERE {condition} "
                    f"ORDER BY t.position, t.created_at LIMIT ${len(values) + 1}",
                    *values,
                    limit,
                )
                columns.append({"status": column, "total": total, "tasks": [task_out(r) for r in rows]})
            return {"project": await project_out(conn, principal, project, today_or_utc(today)), "columns": columns}

    @app.get(
        "/projects/{slug}/stages",
        response_model=StageViewOut,
        tags=["Stages"],
        summary="Get the stage view",
        description=(
            "The stages in order, each with its target date, progress, state (derived from its tasks) "
            "and tasks."
        ),
    )
    async def get_stage_view(
        slug: Slug,
        pool: Pool,
        principal: Reader,
        limit: Annotated[int, Query(ge=1, le=200, description="Most tasks per stage. `progress.total` says how many there are.")] = 100,
        today: Today = None,
    ):
        async with pool.acquire() as conn:
            project = await get_project_row(conn, principal, slug)
            stages = (await stage_rows(conn, principal, [project["id"]], today_or_utc(today))).get(project["id"], [])
            params: list[Any] = [project["id"], limit]
            visible = read_condition(principal, params)
            rows = await conn.fetch(
                f"""
                SELECT * FROM (
                    SELECT {TASK_COLUMNS},
                           row_number() OVER (PARTITION BY t.stage_id ORDER BY {STATUS_RANK}, t.position, t.created_at) AS n
                    FROM {TASK_FROM} WHERE t.project_id = $1 AND {visible}
                ) ranked WHERE n <= $2 ORDER BY n
                """,
                *params,
            )
        tasks: dict[UUID, list[dict[str, Any]]] = {}
        for row in rows:
            data = dict(row)
            data.pop("n")
            tasks.setdefault(data["stage_id"], []).append(task_out(data))
        return {
            "project": project_summary(project, stages),
            "stages": [{**stage_out(s), "tasks": tasks.get(s["id"], [])} for s in stages],
        }

    # ---------------------------------------------------------------- timeline

    @app.get(
        "/timeline",
        response_model=TimelineOut,
        tags=["Projects"],
        summary="Get the timeline",
        description=(
            "The dates of projects, their stages and their tasks in one read, for a timeline (Gantt) view: the "
            "same projects as `GET /projects` without the archived ones, or the one named, archived or not. "
            "`can_edit` says what the token may change: a project's and its stages' dates (its creator or an "
            f"admin), and each task. At most {TIMELINE_TASKS} tasks; `truncated` says there were more."
        ),
    )
    async def get_timeline(
        pool: Pool,
        principal: Reader,
        project: Annotated[str | None, Query(description="Only this project (slug).")] = None,
        today: Today = None,
    ):
        async with pool.acquire() as conn:
            if project is not None:
                rows = [await get_project_row(conn, principal, project)]
            else:
                params: list[Any] = []
                filters = scoped_projects(principal, params, False)
                listed = listed_condition(principal, params)
                if listed:
                    filters.append(listed)
                params.append(ranker(principal))
                rows = await conn.fetch(
                    f"SELECT p.* FROM projects p LEFT JOIN project_ranks r ON r.project_id = p.id "
                    f"AND r.user_id = ${len(params)} WHERE {' AND '.join(filters)} "
                    f"ORDER BY r.position NULLS LAST, p.created_at, p.slug",
                    *params,
                )
            ids = [r["id"] for r in rows]
            stages = await stage_rows(conn, principal, ids, today_or_utc(today))
            params = [ids, TIMELINE_TASKS + 1]
            visible = read_condition(principal, params)
            tasks = await conn.fetch(
                f"""
                SELECT t.id, t.stage_id, t.title, t.status, t.start_date, t.due_date, t.start_time, t.due_time, t.timezone,
                       t.owner_user_id, t.created_by
                FROM tasks t JOIN projects p ON p.id = t.project_id
                WHERE t.project_id = ANY($1::uuid[]) AND {visible}
                ORDER BY t.position, t.created_at, t.id LIMIT $2
                """,
                *params,
            )

        writes = principal.has_scope("write")
        editable = {r["id"]: writes and r["archived_at"] is None for r in rows}
        stage_project = {s["id"]: project_id for project_id, found in stages.items() for s in found}
        by_stage: dict[UUID, list[dict[str, Any]]] = {}
        for task in tasks[:TIMELINE_TASKS]:
            data = dict(task)
            stage_id = data.pop("stage_id")
            data["can_edit"] = editable[stage_project[stage_id]] and may_write_task(principal, data["owner_user_id"])
            by_stage.setdefault(stage_id, []).append(data)

        items = []
        for row in rows:
            found = stages.get(row["id"], [])
            summary = project_summary(row, found)
            items.append(
                {
                    **{k: summary[k] for k in ("slug", "name", "status", "target_date", "archived_at", "progress")},
                    "can_edit": editable[row["id"]] and principal.may_modify(row["created_by_user_id"]),
                    "stages": [{**stage_out(s), "tasks": by_stage.get(s["id"], [])} for s in found],
                }
            )
        return {"projects": items, "truncated": len(tasks) > TIMELINE_TASKS}

    # ---------------------------------------------------------------- tasks

    @app.post(
        "/projects/{slug}/tasks",
        status_code=status.HTTP_201_CREATED,
        response_model=TaskOut,
        tags=["Tasks"],
        summary="Create a task",
        description="Adds a task at the end of its column.",
    )
    async def create_task(
        slug: Slug,
        body: TaskCreate,
        pool: Pool,
        principal: Writer,
        creator: Annotated[str, Depends(created_by_name)],
    ):
        check_reason(body.status, body.blocked_reason)
        check_dates(body.start_date, body.due_date, "due_date")
        require_zone_with_times(body.model_dump())
        check_times(body.model_dump())
        timed = body.start_time is not None or body.due_time is not None
        async with pool.acquire() as conn:
            async with conn.transaction():
                project = await get_project_row(conn, principal, slug, lock="FOR NO KEY UPDATE")
                require_not_archived(project)
                if body.timezone is not None:
                    await check_zone(conn, body.timezone)
                if body.stage is not None:
                    stage_id = await find_stage(conn, project, body.stage)
                else:
                    stages = (await stage_rows(conn, principal, [project["id"]], today_or_utc(None))).get(project["id"], [])
                    if not stages:
                        raise HTTPException(
                            status_code=status.HTTP_409_CONFLICT,
                            detail=f"project '{slug}' has no stages - add one first",
                        )
                    stage_id = (current_stage(stages) or stages[-1])["id"]
                task_id = await conn.fetchval(
                    """
                    INSERT INTO tasks (project_id, stage_id, title, description, status, blocked_reason,
                                       due_date, position, created_by, owner_user_id, start_date,
                                       start_time, due_time, timezone)
                    VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12, $13, $14) RETURNING id
                    """,
                    project["id"],
                    stage_id,
                    body.title,
                    body.description,
                    body.status,
                    body.blocked_reason,
                    body.due_date,
                    await end_of_project(conn, project["id"]),
                    creator,
                    principal.user_id,
                    body.start_date,
                    body.start_time,
                    body.due_time,
                    body.timezone if timed else None,
                )
                await record_status(conn, task_id, None, body.status, creator)
                return task_out(await require_task(conn, principal, task_id))

    @app.get(
        "/tasks",
        response_model=TaskList,
        tags=["Tasks"],
        summary="List tasks across projects",
        description=(
            "The tasks of every project the token can see, soonest due first, each with its project. "
            "Archived projects are left out unless named."
        ),
    )
    async def list_tasks(
        pool: Pool,
        principal: Reader,
        project: Annotated[str | None, Query(description="Only this project (slug).")] = None,
        stage: Annotated[str | None, Query(description="Only this stage (id or name). Needs `project`.")] = None,
        task_status: Annotated[list[TaskStatus] | None, Query(alias="status", description="Only these statuses; repeat it for several.")] = None,
        due: Annotated[DueFilter | None, Query(description="`overdue` (past and not done), `this_week` (today to Sunday) or `none` (no due date).")] = None,
        limit: Annotated[int, Query(ge=1, le=100, description="Page size.")] = 50,
        offset: Annotated[int, Query(ge=0, description="Tasks to skip.")] = 0,
        order: Annotated[
            Literal["due", "manual", "board"],
            Query(description="`due`: soonest due date first. `manual`: the caller's own order (`/tasks/{task_id}/rank`), the rest after it by due date. `board`: each project's own order."),
        ] = "due",
        today: Today = None,
    ):
        params: list[Any] = []
        if project is not None:
            found = await get_project_row(pool, principal, project)
            params.append(found["id"])
            filters = ["t.project_id = $1"]
            if stage is not None:
                async with pool.acquire() as conn:
                    params.append(await find_stage(conn, found, stage))
                filters.append(f"t.stage_id = ${len(params)}")
        else:
            if stage is not None:
                raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="`stage` needs `project`")
            filters = scoped_projects(principal, params, False)
        filters.append(read_condition(principal, params))
        if task_status:
            params.append(list(task_status))
            filters.append(f"t.status = ANY(${len(params)}::text[])")
        day = today_or_utc(today)
        if due == "none":
            filters.append("t.due_date IS NULL")
        elif due == "overdue":
            params.append(day)
            filters.append(overdue_condition(len(params)))
        elif due == "this_week":
            params.extend([day, end_of_week(day)])
            filters.append(f"t.due_date BETWEEN ${len(params) - 1} AND ${len(params)}")
        where = " AND ".join(filters)
        total = await pool.fetchval(f"SELECT count(*) FROM {TASK_FROM} WHERE {where}", *params)
        source, first = TASK_FROM, ""
        if order == "manual":
            params.append(ranker(principal))
            source += f" LEFT JOIN task_ranks r ON r.task_id = t.id AND r.user_id = ${len(params)}"
            first = "r.position NULLS LAST, "
        elif order == "board":
            first = "p.name, p.id, t.position, t.created_at, "
        rows = await pool.fetch(
            f"SELECT {TASK_COLUMNS} FROM {source} WHERE {where} "
            f"ORDER BY {first}t.due_date NULLS LAST, {DUE_AT} NULLS LAST, p.name, p.id, {STATUS_RANK}, t.position, t.created_at, t.id "
            f"LIMIT ${len(params) + 1} OFFSET ${len(params) + 2}",
            *params,
            limit,
            offset,
        )
        return {"items": [task_out(r) for r in rows], "total": total}

    @app.get(
        "/tasks/{task_id}",
        response_model=TaskOut,
        tags=["Tasks"],
        summary="Get a task",
        description="A task with its whole description.",
    )
    async def get_task(task_id: TaskId, pool: Pool, principal: Reader):
        return task_out(await require_task(pool, principal, task_id, write=False))

    async def locked_task(conn: asyncpg.Connection, principal: Principal, task_id: UUID) -> asyncpg.Record:
        """The task, to be edited: its project is locked (positions of a column are changed by one
        request at a time) and must not be archived."""
        task = await require_task(conn, principal, task_id)
        await conn.execute("SELECT 1 FROM projects WHERE id = $1 FOR NO KEY UPDATE", task["project_id"])
        task = await require_task(conn, principal, task_id, lock="FOR UPDATE OF t")
        require_not_archived(
            {"slug": task["project_slug"], "archived_at": task["project_archived_at"]}  # type: ignore[arg-type]
        )
        return task

    async def write_task(conn: asyncpg.Connection, task_id: UUID, fields: dict[str, Any]) -> None:
        sets = ", ".join(f"{name} = ${i}" for i, name in enumerate(fields, start=2))
        await conn.execute(f"UPDATE tasks SET {sets}, updated_at = now() WHERE id = $1", task_id, *fields.values())

    @app.patch(
        "/tasks/{task_id}",
        response_model=TaskOut,
        tags=["Tasks"],
        summary="Edit a task",
        description="Changes the fields that are sent. To place it inside a column, move it instead.",
    )
    async def update_task(
        task_id: TaskId,
        body: TaskUpdate,
        pool: Pool,
        principal: Writer,
        author: Annotated[str, Depends(created_by_name)],
    ):
        fields = body.model_dump(exclude_unset=True)
        refuse_null(fields, "title", "status", "stage")
        async with pool.acquire() as conn:
            async with conn.transaction():
                task = await locked_task(conn, principal, task_id)
                new_status = fields.get("status", task["status"])
                check_reason(new_status, fields.get("blocked_reason"))
                check_dates(fields.get("start_date", task["start_date"]), fields.get("due_date", task["due_date"]), "due_date")
                if fields.get("timezone") is not None:
                    await check_zone(conn, fields["timezone"])
                apply_times(task, fields)
                if "stage" in fields:
                    project = {"id": task["project_id"], "slug": task["project_slug"]}
                    fields["stage_id"] = await find_stage(conn, project, fields.pop("stage"))  # type: ignore[arg-type]
                if new_status != task["status"]:
                    if new_status != "blocked":
                        fields["blocked_reason"] = None
                if fields:
                    await write_task(conn, task_id, fields)
                if new_status != task["status"]:
                    await record_status(conn, task_id, task["status"], new_status, author)
                return task_out(await require_task(conn, principal, task_id))

    @app.post(
        "/tasks/{task_id}/rank",
        status_code=status.HTTP_204_NO_CONTENT,
        tags=["Tasks"],
        summary="Order a task among your own",
        description=(
            "Places a task above another, or at the end, in the caller's own order "
            "(`GET /tasks?order=manual`). A personal view: the task and its project's board do not change."
        ),
    )
    async def rank_task(task_id: TaskId, body: TaskRank, pool: Pool, principal: Writer):
        if body.before_id == task_id:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="a task cannot go above itself")
        user = ranker(principal)
        async with pool.acquire() as conn:
            async with conn.transaction():
                await conn.execute("SELECT pg_advisory_xact_lock(hashtext($1))", f"task_ranks:{user}")
                await require_task(conn, principal, task_id, write=False)
                params: list[Any] = []
                filters = scoped_projects(principal, params, False)
                filters.append(read_condition(principal, params))
                params.append(user)
                rows = await conn.fetch(
                    f"SELECT t.id FROM {TASK_FROM} "
                    f"LEFT JOIN task_ranks r ON r.task_id = t.id AND r.user_id = ${len(params)} "
                    f"WHERE {' AND '.join(filters)} "
                    f"ORDER BY r.position NULLS LAST, t.due_date NULLS LAST, {DUE_AT} NULLS LAST, p.name, p.id, t.position, t.created_at, t.id",
                    *params,
                )
                ids = [r["id"] for r in rows if r["id"] != task_id]
                if body.before_id is not None and body.before_id not in ids:
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail="the task to place it above is not in that column - read your tasks again",
                    )
                ids.insert(len(ids) if body.before_id is None else ids.index(body.before_id), task_id)
                await conn.execute(
                    "INSERT INTO task_ranks (user_id, task_id, position) "
                    "SELECT $1, n.id, n.ordinality - 1 FROM unnest($2::uuid[]) WITH ORDINALITY AS n(id, ordinality) "
                    "ON CONFLICT (user_id, task_id) DO UPDATE SET position = excluded.position",
                    user,
                    ids,
                )

    @app.post(
        "/tasks/{task_id}/move",
        response_model=TaskOut,
        tags=["Tasks"],
        summary="Move a task on the board",
        description="Places a task above another one or at the end, and changes its status when one is given. A project has one order for its tasks; a column is that order narrowed to a status.",
    )
    async def move_task(
        task_id: TaskId,
        body: TaskMove,
        pool: Pool,
        principal: Writer,
        author: Annotated[str, Depends(created_by_name)],
    ):
        if body.before_id == task_id:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="a task cannot go above itself")
        async with pool.acquire() as conn:
            async with conn.transaction():
                task = await locked_task(conn, principal, task_id)
                new_status = body.status or task["status"]
                check_reason(new_status, body.blocked_reason)
                if body.before_id is None:
                    position = await end_of_project(conn, task["project_id"])
                else:
                    anchor = await require_task(conn, principal, body.before_id, write=False)
                    if anchor["project_id"] != task["project_id"] or (body.status is not None and anchor["status"] != new_status):
                        raise HTTPException(
                            status_code=status.HTTP_409_CONFLICT,
                            detail="the task to place it above is not in that column - read the board again",
                        )
                    position = anchor["position"]
                    await conn.execute(
                        "UPDATE tasks SET position = position + 1 WHERE project_id = $1 AND position >= $2 AND id <> $3",
                        task["project_id"],
                        position,
                        task_id,
                    )
                fields: dict[str, Any] = {"status": new_status, "position": position}
                if new_status != "blocked":
                    fields["blocked_reason"] = None
                elif "blocked_reason" in body.model_fields_set:
                    fields["blocked_reason"] = body.blocked_reason
                await write_task(conn, task_id, fields)
                if new_status != task["status"]:
                    await record_status(conn, task_id, task["status"], new_status, author)
                return task_out(await require_task(conn, principal, task_id))

    @app.delete(
        "/tasks/{task_id}",
        response_model=TaskDeleteOut,
        tags=["Tasks"],
        summary="Delete a task",
        description="Permanently deletes a task.",
    )
    async def delete_task(task_id: TaskId, pool: Pool, principal: Writer):
        async with pool.acquire() as conn:
            async with conn.transaction():
                await require_task(conn, principal, task_id, lock="FOR UPDATE OF t")
                await conn.execute("DELETE FROM tasks WHERE id = $1", task_id)
        return TaskDeleteOut(id=task_id, status="deleted")

    return app


app = create_app()
