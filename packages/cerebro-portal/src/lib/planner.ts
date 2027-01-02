// The planner's API and the pure side of its screens. Progress, the current stage and a stage's
// state come from the API: nothing of it is worked out here.
import { api } from './api';
import { browserZone } from './calendar';

export const STATUSES = ['pending', 'in_progress', 'blocked', 'done'] as const;
export type Status = (typeof STATUSES)[number];
export type StageState = 'pending' | 'in_progress' | 'done';
export type DueFilter = '' | 'overdue' | 'this_week' | 'none';

export type Progress = { done: number; total: number };
export type StageRef = { id: string; name: string };
export type Stage = StageRef & {
  position: number;
  start_date: string | null;
  target_date: string | null;
  state: StageState;
  progress: Progress;
};
export const PROJECT_STATUSES = ['active', 'paused', 'done', 'cancelled'] as const;
export type ProjectStatus = (typeof PROJECT_STATUSES)[number];
export type ProjectSummary = {
  slug: string;
  name: string;
  status: ProjectStatus;
  excerpt: string | null;
  target_date: string | null;
  progress: Progress;
  stage_count: number;
  current_stage: (StageRef & { target_date: string | null; position: number }) | null;
  blocked: number;
  overdue: number;
  archived_at: string | null;
};
export type Project = ProjectSummary & {
  id: string;
  description: string | null;
  memory_context: string | null;
  docs_category: string | null;
  /** Its own context and category: created, archived and deleted with it. */
  owns_memory_context: boolean;
  owns_docs_category: boolean;
  stages: Stage[];
};
export type TaskSummary = {
  id: string;
  project: { slug: string; name: string };
  stage: StageRef;
  title: string;
  excerpt: string | null;
  status: Status;
  blocked_reason: string | null;
  start_date: string | null;
  due_date: string | null;
  /** `HH:MM` in `timezone`; null or missing = all day. */
  start_time?: string | null;
  due_time?: string | null;
  timezone?: string | null;
  position: number;
};
export type Task = TaskSummary & { description: string | null };
export type Column = { status: Status; total: number; tasks: TaskSummary[] };
export type Board = { project: Project; columns: Column[] };
export type StageWithTasks = Stage & { tasks: TaskSummary[] };
export type PlannerStats = { projects: number; tasks: number; tasks_by_status: Record<Status, number>; overdue: number };

const enc = encodeURIComponent;

/** The caller's date, `YYYY-MM-DD` in local time: what decides overdue. */
export function today(now = new Date()): string {
  const pad = (n: number) => String(n).padStart(2, '0');
  return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`;
}

const query = (params: Record<string, string | number | boolean | undefined>) => {
  const q = new URLSearchParams();
  for (const [name, value] of Object.entries(params)) if (value !== undefined && value !== '' && value !== false) q.set(name, String(value));
  return q.size ? `?${q}` : '';
};
const projectPath = (slug: string) => `/planner/projects/${enc(slug)}`;

export async function listProjects({ includeArchived = false } = {}): Promise<ProjectSummary[]> {
  const all: ProjectSummary[] = [];
  for (;;) {
    const page = await api<{ items: ProjectSummary[]; total: number }>(
      `/planner/projects${query({ include_archived: includeArchived, limit: 100, offset: all.length, today: today() })}`,
    );
    all.push(...page.items);
    if (all.length >= page.total || page.items.length === 0) return all;
  }
}
export const getPlannerStats = () => api<PlannerStats>(`/planner/stats${query({ today: today() })}`);
export const getProject = (slug: string) => api<Project>(`${projectPath(slug)}${query({ today: today() })}`);
export type ProjectInput = {
  name: string;
  description: string | null;
  target_date: string | null;
  memory_context: string | null;
  docs_category: string | null;
};
export const createProject = (body: ProjectInput & { slug: string; stages: { name: string }[] }) =>
  api<Project>('/planner/projects', { method: 'POST', json: body });
export const updateProject = (slug: string, body: Partial<ProjectInput & { status: ProjectStatus }>) =>
  api<Project>(projectPath(slug), { method: 'PATCH', json: body });
/** The place of a project in the caller's own list. */
export const rankProject = (slug: string, beforeSlug: string | null) =>
  api<unknown>(`${projectPath(slug)}/rank`, { method: 'POST', json: { before_slug: beforeSlug } });
export const archiveProject = (slug: string) => api<Project>(`${projectPath(slug)}/archive`, { method: 'POST' });
export const unarchiveProject = (slug: string) => api<Project>(`${projectPath(slug)}/unarchive`, { method: 'POST' });
export type DeletionPreview = {
  memory_context: string | null;
  docs_category: string | null;
  tasks: number;
  tasks_by_others: number;
  memories: number;
  memories_by_others: number;
  documents: number;
  documents_by_others: number;
};
export const previewProjectDeletion = (slug: string) => api<DeletionPreview>(`${projectPath(slug)}/deletion-preview`);
export const deleteProject = (slug: string) => api<unknown>(`${projectPath(slug)}?force=true`, { method: 'DELETE' });

export type StageInput = { name: string; start_date: string | null; target_date: string | null; position?: number };
export const addStage = (slug: string, body: StageInput) => api<Project>(`${projectPath(slug)}/stages`, { method: 'POST', json: body });
export const updateStage = (slug: string, id: string, body: Partial<StageInput>) =>
  api<Project>(`${projectPath(slug)}/stages/${enc(id)}`, { method: 'PATCH', json: body });
export const deleteStage = (slug: string, id: string) => api<unknown>(`${projectPath(slug)}/stages/${enc(id)}?force=true`, { method: 'DELETE' });

/** Most cards a column is asked for; its total says how many there are. */
export const COLUMN_LIMIT = 100;
export const getBoard = (slug: string, stage?: string) =>
  api<Board>(`${projectPath(slug)}/board${query({ stage, limit: COLUMN_LIMIT, today: today() })}`);
export const getStageView = (slug: string) =>
  api<{ project: ProjectSummary; stages: StageWithTasks[] }>(`${projectPath(slug)}/stages${query({ limit: 200, today: today() })}`);

/** The same four columns across every project the session sees: one listing per status. */
export async function getTaskColumns(filters: { project?: string; due?: DueFilter }): Promise<Column[]> {
  return Promise.all(
    STATUSES.map(async (status) => {
      const page = await api<{ items: TaskSummary[]; total: number }>(
        `/planner/tasks${query({ project: filters.project, due: filters.due, status, order: 'manual', limit: COLUMN_LIMIT, today: today() })}`,
      );
      return { status, total: page.total, tasks: page.items };
    }),
  );
}

/** The tasks as one list: a project's in its own order, or "My tasks" in the caller's. */
export async function getTaskList(filters: { project?: string; stage?: string; due?: DueFilter; order: 'board' | 'manual' }) {
  return api<{ items: TaskSummary[]; total: number }>(`/planner/tasks${query({ ...filters, limit: COLUMN_LIMIT, today: today() })}`);
}

/** The row `id` put above `beforeId`, or at the end. */
export function placeBefore<T extends { id: string }>(items: T[], id: string, beforeId: string | null): T[] {
  const moved = items.find((item) => item.id === id);
  if (!moved) return items;
  const rest = items.filter((item) => item !== moved);
  const at = beforeId === null ? -1 : rest.findIndex((item) => item.id === beforeId);
  return at < 0 ? [...rest, moved] : [...rest.slice(0, at), moved, ...rest.slice(at)];
}

/** The place of a task among the caller's own, in "My tasks". */
export const rankTask = (id: string, beforeId: string | null) =>
  api<void>(`/planner/tasks/${enc(id)}/rank`, { method: 'POST', json: beforeId ? { before_id: beforeId } : {} });

export type TaskInput = {
  title: string;
  description: string | null;
  stage: string;
  status: Status;
  blocked_reason: string | null;
  start_date: string | null;
  due_date: string | null;
  start_time: string | null;
  due_time: string | null;
  timezone: string | null;
};
export const getTask = (id: string) => api<Task>(`/planner/tasks/${enc(id)}`);
export const createTask = (slug: string, body: TaskInput) => api<Task>(`${projectPath(slug)}/tasks`, { method: 'POST', json: body });
export const updateTask = (id: string, body: Partial<TaskInput>) => api<Task>(`/planner/tasks/${enc(id)}`, { method: 'PATCH', json: body });
export const moveTask = (id: string, body: { status?: Status; before_id?: string }) =>
  api<Task>(`/planner/tasks/${enc(id)}/move`, { method: 'POST', json: body });
export const deleteTask = (id: string) => api<unknown>(`/planner/tasks/${enc(id)}`, { method: 'DELETE' });

// ------------------------------------------------------------------------------- the screens' side

type Due = Pick<TaskSummary, 'due_date' | 'status' | 'due_time' | 'timezone'>;

/** Without a time, late from the day after; with one, once that moment has passed. */
export const isOverdue = (task: Due, day = today(), now = Date.now()) => {
  if (task.status === 'done' || task.due_date === null) return false;
  if (task.due_time && task.timezone) {
    const moment = zonedInstant(task.due_date, task.due_time, task.timezone);
    if (moment !== null) return moment < now;
  }
  return task.due_date < day;
};

/** What the clock of `zone` reads at an instant, as if it were UTC. */
function wallClock(instant: number, zone: string): number {
  const parts = new Intl.DateTimeFormat('en-US', {
    timeZone: zone,
    hourCycle: 'h23',
    year: 'numeric',
    month: 'numeric',
    day: 'numeric',
    hour: 'numeric',
    minute: 'numeric',
  }).formatToParts(instant);
  const part = (type: Intl.DateTimeFormatPartTypes) => Number(parts.find((p) => p.type === type)!.value);
  return Date.UTC(part('year'), part('month') - 1, part('day'), part('hour'), part('minute'));
}

/** The instant of a date and time of a zone; null for a zone the browser does not know. */
export function zonedInstant(date: string, time: string, zone: string): number | null {
  const wall = Date.parse(`${date}T${time}:00Z`);
  try {
    // twice: the offset of the first guess may be the one from before a clock change
    const guess = wall - (wallClock(wall, zone) - wall);
    return wall - (wallClock(guess, zone) - guess);
  } catch {
    return null;
  }
}

/** A task's start or due as the browser's zone reads it. A date without a time is the same everywhere. */
export function taskWhen(
  task: Pick<TaskSummary, 'start_date' | 'due_date' | 'start_time' | 'due_time' | 'timezone'>,
  which: 'start' | 'due',
  to = browserZone(),
): { date: string; time: string } {
  const date = task[`${which}_date`] ?? '';
  const time = task[`${which}_time`] ?? '';
  const instant = date && time && task.timezone ? zonedInstant(date, time, task.timezone) : null;
  if (instant === null) return { date, time };
  const shown = new Date(wallClock(instant, to)).toISOString();
  return { date: shown.slice(0, 10), time: shown.slice(11, 16) };
}

export const share = (progress: Progress) => (progress.total ? progress.done / progress.total : 0);

const atMidnight = (iso: string) => Date.parse(`${iso}T00:00:00Z`);

/** "yesterday", "today", "tomorrow", or the day and month, with the year when it is another one. */
export function shortDay(iso: string, lang: string, day = today()): string {
  const away = Math.round((atMidnight(iso) - atMidnight(day)) / 86_400_000);
  if (Math.abs(away) <= 1) return new Intl.RelativeTimeFormat(lang, { numeric: 'auto' }).format(away, 'day');
  return new Intl.DateTimeFormat(lang, {
    day: 'numeric',
    month: 'short',
    ...(iso.slice(0, 4) === day.slice(0, 4) ? {} : { year: 'numeric' }),
    timeZone: 'UTC',
  }).format(atMidnight(iso));
}

/** The columns as they will be once the API has moved the task, to show it without waiting. */
export function applyMove(columns: Column[], id: string, status: Status, beforeId: string | null): Column[] {
  const task = columns.flatMap((c) => c.tasks).find((t) => t.id === id);
  if (!task) return columns;
  return columns.map((column) => {
    const tasks = column.tasks.filter((t) => t.id !== id);
    const total = column.total - (column.tasks.length - tasks.length);
    if (column.status !== status) return { ...column, tasks, total };
    const at = beforeId === null ? -1 : tasks.findIndex((t) => t.id === beforeId);
    const moved = { ...task, status, blocked_reason: status === 'blocked' ? task.blocked_reason : null };
    return { ...column, total: total + 1, tasks: at < 0 ? [...tasks, moved] : [...tasks.slice(0, at), moved, ...tasks.slice(at)] };
  });
}

/** Only what differs from how the task was: a PATCH sends nothing else. */
export function taskPatch(before: TaskInput, after: TaskInput): Partial<TaskInput> {
  const clean = (v: TaskInput): TaskInput => ({ ...v, blocked_reason: v.status === 'blocked' ? v.blocked_reason : null });
  const [a, b] = [clean(before), clean(after)];
  const patch: Record<string, unknown> = {};
  for (const key of Object.keys(b) as (keyof TaskInput)[]) if (a[key] !== b[key]) patch[key] = b[key];
  // The two times share one zone: when either end of a timed task changes, all of it is sent.
  const when = ['start_date', 'start_time', 'due_date', 'due_time'] as const;
  const timed = [a, b].some((v) => v.start_time || v.due_time);
  if (timed && when.some((key) => key in patch)) for (const key of [...when, 'timezone'] as const) patch[key] = b[key];
  // Leaving "blocked" clears the reason by itself.
  if (b.status !== 'blocked') delete patch.blocked_reason;
  return patch as Partial<TaskInput>;
}

export const projectUrl = (slug: string) => `/projects?project=${enc(slug)}`;
