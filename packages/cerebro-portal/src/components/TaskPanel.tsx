// The side panel of a task: create one, or see, edit and delete it. The status select is also the
// way to move a task without dragging.
import { useEffect, useId, useRef, useState, type FormEvent } from 'react';
import { useNavigate } from 'react-router-dom';
import { ArrowRight, Trash2, X } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { Button, usePhone } from 'tabdeck-ui';
import { ApiError } from '../lib/api';
import { browserZone } from '../lib/calendar';
import { dropDraft } from '../lib/drafts';
import {
  createTask,
  deleteTask,
  getProject,
  getTask,
  projectUrl,
  STATUSES,
  taskPatch,
  taskWhen,
  updateTask,
  type Project,
  type ProjectSummary,
  type Status,
  type Task,
  type TaskInput,
} from '../lib/planner';
import { DateField } from './DateField';
import { Skeleton } from './listParts';
import { Confirm, useDraft } from './parts';
import { usePlannerError } from './plannerUi';
import { PanelFrame } from './SplitView';

// An optional time of day beside a date; empty means all day.
function TimeField({ label, value, disabled, onChange }: { label: string; value: string; disabled: boolean; onChange: (value: string) => void }) {
  const { t } = useTranslation();
  const id = useId();
  return (
    <div className="cb-field">
      <label htmlFor={id}>{label}</label>
      <span className="cb-date">
        <input id={id} type="time" className="cb-input" disabled={disabled} value={value} onChange={(e) => onChange(e.target.value)} />
        {value && !disabled && (
          <button type="button" className="cb-icon" aria-label={t('planner.clearTime', { name: label })} title={t('planner.clearTime', { name: label })} onClick={() => onChange('')}>
            <X size={14} aria-hidden />
          </button>
        )}
      </span>
    </div>
  );
}

export const taskDraftKey = (id: string | null) => (id === null ? 'task-new' : `task-edit:${id}`);

type Props = {
  /** `null` to create one. */
  taskId: string | null;
  /** The project of a new task; chosen in the form when left out. */
  project?: string;
  /** The projects a new task can go to, when it is not decided. */
  projects?: ProjectSummary[];
  defaults?: { status?: Status; stage?: string };
  /** Offers the way to the task's board (from "My tasks"). */
  boardLink?: boolean;
  /** A task the session may read but not change. */
  readOnly?: boolean;
  onClose: () => void;
  onCancel: () => void;
  onSaved: () => void;
  onDeleted: () => void;
};

export function TaskPanel(props: Props) {
  const { t } = useTranslation();
  const errMsg = usePlannerError();
  const { taskId } = props;
  const [task, setTask] = useState<Task | null>(null);
  const [slug, setSlug] = useState(props.project ?? '');
  const [project, setProject] = useState<Project | null>(null);
  const [problem, setProblem] = useState<string>();
  const title = taskId ? t('planner.task.editTitle') : t('planner.task.newTitle');
  const fail = (e: unknown) => setProblem(e instanceof ApiError && e.status === 404 ? t('planner.task.missing') : errMsg(e));

  useEffect(() => {
    if (!taskId) return;
    let cancelled = false;
    getTask(taskId).then(
      (found) => {
        if (cancelled) return;
        setTask(found);
        setSlug(found.project.slug);
      },
      (e) => !cancelled && fail(e),
    );
    return () => {
      cancelled = true;
    };
  }, [taskId]);
  useEffect(() => {
    if (!slug) return;
    let cancelled = false;
    getProject(slug).then((found) => !cancelled && setProject(found), (e) => !cancelled && fail(e));
    return () => {
      cancelled = true;
    };
  }, [slug]);

  const picker = !taskId && !props.project && (
    <label className="cb-field">
      <span>{t('planner.task.project')}</span>
      <select data-autofocus={slug ? undefined : true} className="cb-input" value={slug} onChange={(e) => { setProject(null); setSlug(e.target.value); }}>
        <option value="">{t('planner.task.chooseProject')}</option>
        {(props.projects ?? []).map((p) => (
          <option key={p.slug} value={p.slug}>{p.name}</option>
        ))}
      </select>
    </label>
  );

  if (problem || (taskId && !task) || !project || project.slug !== slug) {
    return (
      <PanelFrame title={title} onClose={props.onClose}>
        {picker}
        {problem ? <p role="alert" className="cb-error">{problem}</p> : slug || taskId ? <Skeleton rows={5} /> : null}
      </PanelFrame>
    );
  }
  return <TaskForm key={`${taskId ?? 'new'}:${slug}`} {...props} task={task} current={project} title={title} picker={picker} />;
}

function TaskForm({ taskId, task, current, title, picker, defaults, boardLink, onClose, onCancel, onSaved, onDeleted, readOnly: locked }: Props & {
  task: Task | null;
  current: Project;
  title: string;
  picker: React.ReactNode;
}) {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const errMsg = usePlannerError();
  const draftKey = taskDraftKey(taskId);
  const archived = current.archived_at !== null;
  const readOnly = archived || !!locked;
  const stageIds = current.stages.map((s) => s.id);
  const wanted = task?.stage.id ?? defaults?.stage ?? current.current_stage?.id ?? stageIds.at(-1) ?? '';
  // Dates with a time are shown, and saved, in the browser's zone.
  const start = task ? taskWhen(task, 'start') : { date: '', time: '' };
  const due = task ? taskWhen(task, 'due') : { date: '', time: '' };
  const initial = {
    title: task?.title ?? '',
    description: task?.description ?? '',
    stage: wanted,
    status: (task?.status ?? defaults?.status ?? 'pending') as Status,
    reason: task?.blocked_reason ?? '',
    start: start.date,
    startTime: start.time,
    due: due.date,
    dueTime: due.time,
  };
  const [form, update] = useDraft(draftKey, initial);
  // A kept draft of a new task may name a stage of the project chosen before.
  const stage = stageIds.includes(form.stage) ? form.stage : wanted;
  const input = (v: typeof initial): TaskInput => ({
    title: v.title.trim(),
    description: v.description.trim() ? v.description : null,
    stage: v.stage,
    status: v.status,
    blocked_reason: v.status === 'blocked' ? v.reason.trim() || null : null,
    start_date: v.start || null,
    due_date: v.due || null,
    start_time: (v.start && v.startTime) || null,
    due_time: (v.due && v.dueTime) || null,
    timezone: (v.start && v.startTime) || (v.due && v.dueTime) ? browserZone() : null,
  });
  const patch = taskPatch(input(initial), input({ ...form, stage }));
  const backwards =
    !!form.start && !!form.due && (form.start > form.due || (form.start === form.due && !!form.startTime && !!form.dueTime && form.startTime > form.dueTime));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();
  const [deleting, setDeleting] = useState(false);
  // The form arrives after the panel took the focus, so a new one takes it itself (not on a phone,
  // where it would open the keyboard over the panel).
  const titleInput = useRef<HTMLInputElement>(null);
  const phone = usePhone();
  useEffect(() => {
    if (!task && !phone) titleInput.current?.focus();
  }, []);

  const run = async (fn: () => Promise<void>) => {
    setBusy(true);
    setError(undefined);
    try {
      await fn();
    } catch (e) {
      setError(errMsg(e));
    } finally {
      setBusy(false);
    }
  };
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (!canSave) return;
    void run(async () => {
      if (task) await updateTask(task.id, patch);
      else await createTask(current.slug, input({ ...form, stage }));
      dropDraft(draftKey);
      onSaved();
    });
  };
  const noStages = current.stages.length === 0;
  const canSave = !busy && !readOnly && !noStages && !backwards && !!form.title.trim() && (!task || Object.keys(patch).length > 0);

  return (
    <PanelFrame
      title={title}
      onClose={onClose}
      footer={
        readOnly ? undefined : (
          <>
            <Button variant="secondary" disabled={busy} onClick={onCancel}>{t('memory.actions.cancel')}</Button>
            <Button variant="primary" type="submit" form="task-form" disabled={!canSave}>
              {busy ? t('memory.actions.saving') : task ? t('memory.actions.save') : t('memory.actions.create')}
            </Button>
          </>
        )
      }
    >
      {picker}
      {boardLink && task && (
        <button type="button" className="cb-link cb-link--start" onClick={() => navigate(projectUrl(current.slug), { state: { docTitle: current.name } })}>
          {t('planner.task.openBoard', { name: current.name })} <ArrowRight size={14} aria-hidden />
        </button>
      )}
      {archived && <p className="cb-warn">{t('planner.errors.archived')}</p>}
      {noStages && <p className="cb-warn">{t('planner.task.noStages')}</p>}
      <form id="task-form" className="cb-form" onSubmit={submit}>
        <label className="cb-field">
          <span>{t('planner.task.title')}</span>
          <input ref={titleInput} data-autofocus={task ? undefined : true} required maxLength={500} readOnly={readOnly} className="cb-input" value={form.title} onChange={(e) => update({ title: e.target.value })} />
        </label>
        <label className="cb-field">
          <span>{t('planner.task.description')}</span>
          <textarea rows={12} maxLength={20000} readOnly={readOnly} className="cb-input" value={form.description} onChange={(e) => update({ description: e.target.value })} />
        </label>
        <label className="cb-field">
          <span>{t('planner.task.status')}</span>
          <select className="cb-input" data-status={form.status} disabled={readOnly} value={form.status} onChange={(e) => update({ status: e.target.value as Status })}>
            {STATUSES.map((s) => (
              <option key={s} value={s}>{t(`planner.status.${s}`)}</option>
            ))}
          </select>
        </label>
        {form.status === 'blocked' && (
          <label className="cb-field">
            <span>{t('planner.task.reason')}</span>
            <textarea rows={3} maxLength={2000} readOnly={readOnly} className="cb-input" value={form.reason} onChange={(e) => update({ reason: e.target.value })} />
          </label>
        )}
        <label className="cb-field">
          <span>{t('planner.task.stage')}</span>
          <select className="cb-input" disabled={readOnly || noStages} value={stage} onChange={(e) => update({ stage: e.target.value })}>
            {current.stages.map((s) => (
              <option key={s.id} value={s.id}>{`${s.position + 1} · ${s.name}`}</option>
            ))}
          </select>
        </label>
        <div className="cb-taskwhen">
          <DateField label={t('planner.task.start')} value={form.start} disabled={readOnly} onChange={(start) => update(start ? { start } : { start, startTime: '' })} />
          <TimeField label={t('planner.task.startTime')} value={form.startTime} disabled={readOnly || !form.start} onChange={(startTime) => update({ startTime })} />
        </div>
        <div className="cb-taskwhen">
          <DateField label={t('planner.task.due')} value={form.due} disabled={readOnly} onChange={(due) => update(due ? { due } : { due, dueTime: '' })} />
          <TimeField label={t('planner.task.dueTime')} value={form.dueTime} disabled={readOnly || !form.due} onChange={(dueTime) => update({ dueTime })} />
        </div>
        {backwards && <p role="alert" className="cb-error">{t('planner.errors.dates')}</p>}
      </form>
      {error && <p role="alert" className="cb-error">{error}</p>}
      {task && !readOnly && (
        <div className="cb-danger-zone">
          <button type="button" className="cb-outline cb-outline--danger" disabled={busy} onClick={() => setDeleting(true)}>
            <Trash2 size={15} aria-hidden /> {t('planner.task.delete')}…
          </button>
        </div>
      )}
      <Confirm
        open={deleting}
        onOpenChange={setDeleting}
        title={t('planner.task.deleteTitle', { name: task?.title })}
        description={t('planner.task.deleteDesc')}
        confirmLabel={t('planner.task.delete')}
        cancelLabel={t('memory.actions.cancel')}
        isPending={busy}
        onConfirm={() => {
          setDeleting(false);
          void run(async () => {
            await deleteTask(task!.id);
            dropDraft(draftKey);
            onDeleted();
          });
        }}
      />
    </PanelFrame>
  );
}
