// Schedules (the `hooks` module: a webhook or a command, on a schedule): its API and the pure side of
// its screens. The server calls them hooks; the portal says "schedule".
import { api } from './api';

export type Kind = 'webhook' | 'command';
export const METHODS = ['GET', 'POST', 'PUT', 'PATCH', 'DELETE', 'HEAD'] as const;
export type Method = (typeof METHODS)[number];
export type RunStatus = 'running' | 'success' | 'failed';

export type ScheduleSummary = {
  id: string;
  name: string;
  kind: Kind;
  enabled: boolean;
  cron: string | null;
  run_at: string | null;
  timezone: string;
  next_run_at: string | null;
  last_run_status: RunStatus | null;
  last_run_at: string | null;
};
export type HeaderOut = { name: string; value: string | null; secret: boolean };
export type Schedule = ScheduleSummary & {
  timeout_seconds: number;
  method: Method | null;
  url: string | null;
  headers: HeaderOut[];
  body: string | null;
  retries: number;
  command: string | null;
  script: string | null;
  args: string[];
};
export type Run = {
  id: string;
  trigger: 'schedule' | 'manual';
  status: RunStatus;
  started_at: string;
  finished_at: string | null;
  attempts: number;
  http_status: number | null;
  exit_code: number | null;
  error: string | null;
};
export type RunDetail = Run & { output: string | null };
export type TestResult = {
  status: 'success' | 'failed';
  attempts: number;
  http_status: number | null;
  exit_code: number | null;
  output: string | null;
  error: string | null;
  duration_ms: number;
};
export type Stats = { active: number; failures_24h: number };
export type Runner = { available: boolean; detail: string | null };
export type ScriptSummary = { id: string; name: string; size_bytes: number; used_by: string[]; created_at: string; updated_at: string };
export type Script = ScriptSummary & { content: string };

const enc = encodeURIComponent;
const BASE = '/hooks';

export const listSchedules = () => api<{ items: ScheduleSummary[] }>(`${BASE}/hooks`).then((r) => r.items);
export const getSchedule = (id: string) => api<Schedule>(`${BASE}/hooks/${enc(id)}`);
export const createSchedule = (body: Payload) => api<Schedule>(`${BASE}/hooks`, { method: 'POST', json: body });
export const deleteSchedule = (id: string) => api<unknown>(`${BASE}/hooks/${enc(id)}`, { method: 'DELETE' });
export const updateSchedule = (id: string, body: Payload) => api<Schedule>(`${BASE}/hooks/${enc(id)}`, { method: 'PATCH', json: body });
export const testSchedule = (body: Payload) => api<TestResult>(`${BASE}/hooks/test`, { method: 'POST', json: body });
export const runSchedule = (id: string) => api<RunDetail>(`${BASE}/hooks/${enc(id)}/run`, { method: 'POST' });
export const listRuns = (id: string) => api<{ items: Run[]; total: number }>(`${BASE}/hooks/${enc(id)}/runs?limit=50`).then((r) => r.items);
export const getRun = (id: string, run: string) => api<RunDetail>(`${BASE}/hooks/${enc(id)}/runs/${enc(run)}`);
export const getStats = () => api<Stats>(`${BASE}/stats`);
export const getRunner = () => api<Runner>(`${BASE}/runner`);
export const previewSchedule = (body: Payload) => api<{ next: string[] }>(`${BASE}/schedule/preview`, { method: 'POST', json: body });
export const listScripts = () => api<{ items: ScriptSummary[] }>(`${BASE}/scripts`).then((r) => r.items);
export const getScript = (ref: string) => api<Script>(`${BASE}/scripts/${enc(ref)}`);
export const createScript = (name: string, content: string) => api<Script>(`${BASE}/scripts`, { method: 'POST', json: { name, content } });
export const replaceScript = (ref: string, content: string) => api<Script>(`${BASE}/scripts/${enc(ref)}`, { method: 'PUT', json: { content } });
export const deleteScript = (ref: string) => api<unknown>(`${BASE}/scripts/${enc(ref)}`, { method: 'DELETE' });

// --------------------------------------------------------------------------- script files

export const MAX_SCRIPT_BYTES = 64 * 1024;
export const MAX_NAME_CHARS = 100;

/** Why a file cannot be uploaded as a script, if it cannot. */
export function scriptFileProblem(name: string, content: string): 'name' | 'size' | 'empty' | null {
  if (name.length > MAX_NAME_CHARS || !/^[A-Za-z0-9][A-Za-z0-9._-]*\.sh$/.test(name)) return 'name';
  if (!content) return 'empty';
  return new TextEncoder().encode(content.replace(/\r\n/g, '\n')).length > MAX_SCRIPT_BYTES ? 'size' : null;
}

// --------------------------------------------------------------------------- arguments

/** Splits a line into arguments the way a shell reads quotes and backslashes (nothing is expanded). */
export function splitArgs(line: string): string[] {
  const args: string[] = [];
  let current: string | null = null;
  let quote = '';
  for (let i = 0; i < line.length; i++) {
    const c = line[i]!;
    if (quote) {
      if (c === quote) quote = '';
      else if (c === '\\' && quote === '"' && (line[i + 1] === '"' || line[i + 1] === '\\')) current += line[++i]!;
      else current += c;
    } else if (/\s/.test(c)) {
      if (current !== null) args.push(current);
      current = null;
    } else {
      current ??= '';
      if (c === '"' || c === "'") quote = c;
      else if (c === '\\' && i + 1 < line.length) current += line[++i]!;
      else current += c;
    }
  }
  if (current !== null) args.push(current);
  return args;
}

/** The line `splitArgs` reads back as the same arguments. */
export const joinArgs = (args: string[]): string =>
  args.map((a) => (a && !/[\s"'\\]/.test(a) ? a : `"${a.replace(/[\\"]/g, '\\$&')}"`)).join(' ');

// --------------------------------------------------------------------------- repetition

export const REPEATS = ['minutes', 'hours', 'daily', 'weekly', 'monthly', 'cron'] as const;
export type Repeat = (typeof REPEATS)[number];
export const MINUTE_STEPS = [1, 5, 10, 15, 20, 30];
export const HOUR_STEPS = [1, 2, 3, 4, 6, 8, 12];

export type Repetition = {
  repeat: Repeat;
  /** Every how many minutes or hours. */
  every: number;
  /** `HH:MM`, for daily, weekly and monthly. */
  time: string;
  /** 0 is Sunday. */
  weekday: number;
  monthday: number;
  /** The expression itself, when it is none of the above. */
  cron: string;
};

export const DEFAULT_REPETITION: Repetition = { repeat: 'daily', every: 1, time: '09:00', weekday: 1, monthday: 1, cron: '' };

export function buildCron(r: Repetition): string {
  const [hour = 0, minute = 0] = r.time.split(':').map(Number);
  switch (r.repeat) {
    case 'minutes':
      return r.every === 1 ? '* * * * *' : `*/${r.every} * * * *`;
    case 'hours':
      return r.every === 1 ? '0 * * * *' : `0 */${r.every} * * *`;
    case 'daily':
      return `${minute} ${hour} * * *`;
    case 'weekly':
      return `${minute} ${hour} * * ${r.weekday}`;
    case 'monthly':
      return `${minute} ${hour} ${r.monthday} * *`;
    default:
      return r.cron.trim();
  }
}

/** The repetition an expression stands for; anything not offered as a choice stays as `cron`. */
export function parseCron(expression: string): Repetition {
  const other: Repetition = { ...DEFAULT_REPETITION, repeat: 'cron', cron: expression };
  const fields = expression.trim().split(/\s+/);
  if (fields.length !== 5) return other;
  const [minute, hour, day, month, weekday] = fields as [string, string, string, string, string];
  if (month !== '*') return other;
  const number = (s: string, min: number, max: number) => (/^\d{1,2}$/.test(s) && Number(s) >= min && Number(s) <= max ? Number(s) : null);
  const step = (s: string, allowed: number[]) => {
    if (s === '*') return 1;
    const found = /^\*\/(\d{1,2})$/.exec(s);
    return found && allowed.includes(Number(found[1])) ? Number(found[1]) : null;
  };
  const everyDay = day === '*' && weekday === '*';
  if (everyDay && hour === '*') {
    const every = step(minute, MINUTE_STEPS);
    if (every !== null) return { ...DEFAULT_REPETITION, repeat: 'minutes', every };
  }
  const m = number(minute, 0, 59);
  if (m === null) return other;
  if (everyDay && m === 0) {
    const every = step(hour, HOUR_STEPS);
    if (every !== null) return { ...DEFAULT_REPETITION, repeat: 'hours', every };
  }
  const h = number(hour, 0, 23);
  if (h === null) return other;
  const time = `${String(h).padStart(2, '0')}:${String(m).padStart(2, '0')}`;
  if (everyDay) return { ...DEFAULT_REPETITION, repeat: 'daily', time };
  const w = number(weekday, 0, 7);
  if (day === '*' && w !== null) return { ...DEFAULT_REPETITION, repeat: 'weekly', time, weekday: w % 7 };
  const d = number(day, 1, 31);
  if (weekday === '*' && d !== null) return { ...DEFAULT_REPETITION, repeat: 'monthly', time, monthday: d };
  return other;
}

/** The name of a weekday (0 is Sunday) in a language, capitalized. */
export function weekdayName(day: number, lang: string): string {
  // 2023-01-01 was a Sunday.
  const name = new Intl.DateTimeFormat(lang, { weekday: 'long', timeZone: 'UTC' }).format(Date.UTC(2023, 0, 1 + day));
  return name.charAt(0).toLocaleUpperCase(lang) + name.slice(1);
}

type Translate = (key: string, values?: Record<string, unknown>) => string;

/** What a schedule's table cell says: "Once", "Every 6 hours", "Monday 07:00" or the expression. */
export function describeSchedule(cron: string | null, t: Translate, lang: string): string {
  if (!cron) return t('schedules.describe.once');
  const r = parseCron(cron);
  switch (r.repeat) {
    case 'minutes':
      return t('schedules.describe.minutes', { count: r.every });
    case 'hours':
      return t('schedules.describe.hours', { count: r.every });
    case 'daily':
      return t('schedules.describe.daily', { time: r.time });
    case 'weekly':
      return t('schedules.describe.weekly', { day: weekdayName(r.weekday, lang), time: r.time });
    case 'monthly':
      return t('schedules.describe.monthly', { day: r.monthday, time: r.time });
    default:
      return cron;
  }
}

// --------------------------------------------------------------------------- dates and zones

export const browserZone = (): string => Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC';

export function timeZones(current: string): string[] {
  const all = new Set<string>(['UTC', ...(Intl.supportedValuesOf?.('timeZone') ?? [])]);
  all.add(current);
  return [...all].sort();
}

/** The date (`YYYY-MM-DD`) and time (`HH:MM`) a clock in `zone` shows at a moment. */
export function wallClock(moment: Date, zone?: string): { date: string; time: string } {
  const parts = Object.fromEntries(
    new Intl.DateTimeFormat('en-US', { timeZone: zone, year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' })
      .formatToParts(moment)
      .map((p) => [p.type, p.value]),
  );
  return { date: `${parts.year}-${parts.month}-${parts.day}`, time: `${parts.hour}:${parts.minute}` };
}

/**
 * "today, 18:00", "tomorrow, 02:00", "Mon 4 Jan, 07:00". In `zone`, or the browser's when left out.
 * The year is said only for a date far from now.
 */
export function formatMoment(iso: string, lang: string, zone?: string, now = new Date()): string {
  const moment = new Date(iso);
  const dayNumber = (d: Date) => Date.parse(`${wallClock(d, zone).date}T00:00:00Z`) / 86_400_000;
  const days = dayNumber(moment) - dayNumber(now);
  const time = new Intl.DateTimeFormat(lang, { timeZone: zone, hour: '2-digit', minute: '2-digit' }).format(moment);
  const day =
    Math.abs(days) <= 1
      ? new Intl.RelativeTimeFormat(lang, { numeric: 'auto' }).format(days, 'day')
      : new Intl.DateTimeFormat(lang, { timeZone: zone, weekday: 'short', day: 'numeric', month: 'short', ...(Math.abs(days) > 180 ? { year: 'numeric' } : {}) }).format(moment);
  return `${day}, ${time}`;
}

/** How long a run took, in seconds with one decimal; `null` while it runs. */
export function seconds(run: Pick<Run, 'started_at' | 'finished_at'>): number | null {
  return run.finished_at ? Math.round((Date.parse(run.finished_at) - Date.parse(run.started_at)) / 100) / 10 : null;
}

// --------------------------------------------------------------------------- the form

export type FormHeader = {
  name: string;
  value: string;
  secret: boolean;
  /** The name it has as a stored secret: left empty, the server keeps its value. */
  stored?: string;
};

export type ScheduleForm = Repetition & {
  name: string;
  kind: Kind;
  method: Method;
  url: string;
  headers: FormHeader[];
  body: string;
  commandMode: 'line' | 'script';
  command: string;
  script: string;
  args: string;
  when: 'once' | 'repeat';
  /** `YYYY-MM-DD` and `HH:MM` of a single run, on a clock of `timezone`. */
  runDate: string;
  runTime: string;
  timezone: string;
  retries: number;
  /** `null`: the default of its kind. */
  timeout: number | null;
};

export const DEFAULT_TIMEOUT: Record<Kind, number> = { webhook: 30, command: 300 };
export const TIMEOUTS = [10, 30, 60, 120, 300, 600, 1800, 3600];
export const RETRIES = [0, 1, 2, 3];

export const newForm = (zone = browserZone()): ScheduleForm => ({
  ...DEFAULT_REPETITION,
  name: '',
  kind: 'webhook',
  method: 'POST',
  url: '',
  headers: [],
  body: '',
  commandMode: 'line',
  command: '',
  script: '',
  args: '',
  when: 'repeat',
  runDate: '',
  runTime: '',
  timezone: zone,
  retries: 0,
  timeout: null,
});

export function formFrom(s: Schedule): ScheduleForm {
  const once = s.run_at ? wallClock(new Date(s.run_at), s.timezone) : null;
  return {
    ...newForm(s.timezone),
    ...(s.cron ? parseCron(s.cron) : {}),
    name: s.name,
    kind: s.kind,
    method: s.method ?? 'POST',
    url: s.url ?? '',
    headers: s.headers.map((h) => ({ name: h.name, value: h.value ?? '', secret: h.secret, ...(h.secret ? { stored: h.name } : {}) })),
    body: s.body ?? '',
    commandMode: s.script ? 'script' : 'line',
    command: s.command ?? '',
    script: s.script ?? '',
    args: joinArgs(s.args),
    when: once ? 'once' : 'repeat',
    runDate: once?.date ?? '',
    runTime: once?.time ?? '',
    retries: s.retries,
    timeout: s.timeout_seconds,
  };
}

/** The headers with a name or a value: an empty row is not a header. */
export const filledHeaders = (headers: FormHeader[]) => headers.filter((h) => h.name.trim() || h.value);

/** Whether leaving this value empty keeps the stored one. */
export const keepsStored = (h: FormHeader) => h.secret && !h.value && h.stored?.toLowerCase() === h.name.trim().toLowerCase();

const origin = (url: string): string | null => {
  try {
    return new URL(url.trim()).origin;
  } catch {
    return null;
  }
};

/**
 * True when the URL now points at another scheme, host or port and a stored secret would follow it:
 * the server asks for those values again.
 */
export function secretsNeeded(form: ScheduleForm, original: Schedule | null): boolean {
  if (form.kind !== 'webhook' || !original?.url || !filledHeaders(form.headers).some(keepsStored)) return false;
  const next = origin(form.url);
  return next !== null && next !== origin(original.url);
}

export type FormProblem = 'name' | 'url' | 'headers' | 'secrets' | 'command' | 'script' | 'runAt' | 'cron';

/** What keeps the request itself from being sent; `testing` needs neither a name nor a schedule. */
export function formProblem(form: ScheduleForm, original: Schedule | null, testing = false): FormProblem | null {
  if (!testing && !form.name.trim()) return 'name';
  if (form.kind === 'webhook') {
    if (!form.url.trim()) return 'url';
    if (filledHeaders(form.headers).some((h) => !h.name.trim() || (!h.value && !keepsStored(h)))) return 'headers';
    if (secretsNeeded(form, original)) return 'secrets';
  } else if (form.commandMode === 'line') {
    if (!form.command.trim()) return 'command';
  } else if (!form.script) return 'script';
  if (testing) return null;
  if (form.when === 'once') return form.runDate && form.runTime ? null : 'runAt';
  if (form.repeat === 'cron') return form.cron.trim() ? null : 'cron';
  return form.repeat === 'daily' || form.repeat === 'weekly' || form.repeat === 'monthly' ? (form.time ? null : 'runAt') : null;
}

export type Payload = Record<string, unknown>;

/** The schedule's own fields, as the API takes them. */
export const whenPayload = (form: ScheduleForm): Payload => ({
  ...(form.when === 'once' ? { run_at: `${form.runDate}T${form.runTime}:00` } : { cron: buildCron(form) }),
  timezone: form.timezone,
});

const headersPayload = (form: ScheduleForm) =>
  filledHeaders(form.headers).map((h) => ({ name: h.name.trim(), secret: h.secret, ...(keepsStored(h) ? {} : { value: h.value }) }));

/** What a run does, without the kind. */
function definition(form: ScheduleForm): Payload {
  const timeout = { timeout_seconds: form.timeout ?? DEFAULT_TIMEOUT[form.kind] };
  if (form.kind === 'webhook') {
    return { ...timeout, method: form.method, url: form.url.trim(), headers: headersPayload(form), body: form.body || null, retries: form.retries };
  }
  return form.commandMode === 'line' ? { ...timeout, command: form.command } : { ...timeout, script: form.script, args: splitArgs(form.args) };
}

export const createPayload = (form: ScheduleForm): Payload => ({
  name: form.name.trim(),
  kind: form.kind,
  ...definition(form),
  ...whenPayload(form),
});

export const testPayload = (form: ScheduleForm, original: Schedule | null): Payload => ({
  kind: form.kind,
  ...definition(form),
  ...(original && filledHeaders(form.headers).some(keepsStored) ? { secrets_from: original.id } : {}),
});

const same = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b);

/**
 * Only what changed, so that what the form cannot show as it was written (line endings, quoting)
 * is left alone. `headers` and the schedule go whole when any part of them changed.
 */
export function updatePayload(form: ScheduleForm, original: Schedule): Payload {
  const before = formFrom(original);
  const [now, was] = [definition(form), definition(before)];
  const patch: Payload = {};
  if (form.name.trim() !== original.name) patch.name = form.name.trim();
  for (const [key, value] of Object.entries(now)) if (!same(value, was[key])) patch[key] = value;
  // A null body is how it is cleared; a script and its arguments go together.
  if (form.kind === 'command' && form.commandMode === 'script' && ('script' in patch || 'args' in patch)) {
    patch.script = now.script;
    patch.args = now.args;
  }
  if (!same(whenPayload(form), whenPayload(before))) Object.assign(patch, whenPayload(form));
  return patch;
}

/** The list's address. */
export const PANEL_PATH = '/schedules';
/** The address of the tab where a schedule is written: `new`, or the id of a saved one. */
export const scheduleUrl = (ref: string) => `${PANEL_PATH}?edit=${enc(ref)}`;
