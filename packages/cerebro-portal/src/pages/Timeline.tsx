// The dates of every project, or of one, on one time axis.
import { useCallback, useEffect, useRef, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { FilterBar } from 'tabdeck-ui/data';
import { GanttChart } from '../components/GanttChart';
import { Filter, Skeleton } from '../components/listParts';
import { useDiscardGuard } from '../components/parts';
import { STATUS_COLOR, usePlannerError } from '../components/plannerUi';
import { ProjectPanel, projectDraftKey } from '../components/ProjectPanel';
import { focusHeading, SplitView, type Panel } from '../components/SplitView';
import { StagePanel, stageDraftKey } from '../components/StagePanel';
import { TaskPanel, taskDraftKey } from '../components/TaskPanel';
import { ApiError } from '../lib/api';
import { dropDraft, getOpen, patchDraft, setOpen } from '../lib/drafts';
import { listProjects, STATUSES, today, updateProject, updateStage, updateTask, type ProjectSummary, type Status } from '../lib/planner';
import {
  applyDates,
  assignees,
  buildRows,
  datesOf,
  datesPatch,
  defaultExpanded,
  getTimeline,
  projectLate,
  taskLate,
  ZOOMS,
  type Dates,
  type DateTarget,
  type Timeline as Data,
  type Zoom,
} from '../lib/timeline';

type Kept = { open: DateTarget | null; expanded: Record<string, string[]> };
const FILTERS = ['project', 'status', 'assignee'] as const;

const draftOf = (target: DateTarget | null) =>
  target === null ? null : target.kind === 'task' ? taskDraftKey(target.id) : target.kind === 'stage' ? stageDraftKey(target.project, target.id) : projectDraftKey(target.project);

export function Timeline() {
  const { t } = useTranslation();
  const errMsg = usePlannerError();
  // The filters live in the address: they survive a reload.
  const [params, setParams] = useSearchParams();
  const project = params.get('project') ?? '';
  const wanted = params.get('status') ?? '';
  const status: Status | '' = STATUSES.find((s) => s === wanted) ?? '';
  const assignee = params.get('assignee') ?? '';
  const zoom: Zoom = ZOOMS.find((z) => z === params.get('zoom')) ?? (project ? 'weeks' : 'months');
  const setParam = (changes: Record<string, string>) =>
    setParams(
      (current) => {
        const next = new URLSearchParams(current);
        for (const [name, value] of Object.entries(changes)) {
          if (value) next.set(name, value);
          else next.delete(name);
        }
        return next;
      },
      { replace: true },
    );

  const [kept, setKept] = useState<Kept>(() => getOpen<Kept>('timeline') ?? { open: null, expanded: {} });
  const patch = (next: Partial<Kept>) =>
    setKept((current) => {
      const value = { ...current, ...next };
      setOpen('timeline', value);
      return value;
    });
  const { open } = kept;

  // What was loaded, and for which project filter: another's rows are never shown.
  const [loaded, setLoaded] = useState<{ project: string; data: Data } | null>(null);
  const [projects, setProjects] = useState<ProjectSummary[]>([]);
  const [problem, setProblem] = useState<'missing' | 'load' | null>(null);
  const [error, setError] = useState<string>();
  const [saving, setSaving] = useState<string[]>([]);
  const [goToday, setGoToday] = useState(0);
  // Goes up when a drag changes a record, so that its open panel reads it again.
  const [revision, setRevision] = useState(0);
  const { guard, dialog } = useDiscardGuard();
  // The latest request wins: a slower one for filters left behind is dropped.
  const asked = useRef(0);

  const reload = useCallback(async () => {
    const mine = ++asked.current;
    try {
      const [data, list] = await Promise.all([getTimeline(project || undefined), listProjects({ includeArchived: true })]);
      if (mine !== asked.current) return;
      setLoaded({ project, data });
      setProjects(list);
      setProblem(null);
    } catch (e) {
      if (mine !== asked.current) return;
      setProblem(e instanceof ApiError && (e.status === 404 || e.status === 403) ? 'missing' : 'load');
      listProjects({ includeArchived: true }).then((list) => mine === asked.current && setProjects(list), () => undefined);
    }
  }, [project]);
  useEffect(() => void reload(), [reload]);

  const data = loaded?.project === project ? loaded.data : null;
  const all = data?.projects ?? [];
  const single = !!project;
  const day = today();
  // Expanded rows are remembered apart for each project filter.
  const expanded = kept.expanded[project] ?? defaultExpanded(all, single);
  const filters = { status, assignee };
  const rows = buildRows(all, { single, expanded, filters });
  const owners = assignees(all);
  const active = FILTERS.filter((name) => params.get(name)).length;
  const clear = () => setParam({ project: '', status: '', assignee: '' });

  const draftKey = draftOf(open);
  const show = (next: DateTarget | null) => patch({ open: next });
  const close = () => guard(draftKey, () => show(null));
  /** A second click on what is open closes its panel. */
  const toggle = (next: DateTarget) => (draftOf(next) === draftKey ? close() : guard(draftKey, () => show(next)));
  const cancel = () => {
    if (draftKey) dropDraft(draftKey);
    show(null);
  };
  const saved = () => {
    show(null);
    void reload();
  };
  const removed = () => {
    saved();
    focusHeading();
  };

  const change = async (target: DateTarget, dates: Dates) => {
    const before = datesOf(all, target);
    if (!before) return;
    const body = datesPatch(target.kind, before, dates);
    if (!Object.keys(body).length) return;
    const put = (value: Dates) => setLoaded((current) => current && { ...current, data: { ...current.data, projects: applyDates(current.data.projects, target, value) } });
    const key = `${target.kind}:${target.id}`;
    setError(undefined);
    setSaving((current) => [...current, key]);
    put(dates);
    try {
      if (target.kind === 'task') await updateTask(target.id, body);
      else if (target.kind === 'stage') await updateStage(target.project, target.id, body);
      else await updateProject(target.project, body);
      // A form with unsaved changes keeps them, with the new dates.
      patchDraft(
        draftOf(target)!,
        target.kind === 'task' ? { start: dates.start ?? '', due: dates.end ?? '' } : target.kind === 'stage' ? { start: dates.start ?? '', target: dates.end ?? '' } : { target: dates.end ?? '' },
      );
      setRevision((n) => n + 1);
    } catch (e) {
      put(before);
      setError(errMsg(e));
    }
    setSaving((current) => current.filter((k) => k !== key));
    await reload();
  };

  let panel: Panel | null = null;
  if (open && data) {
    const owner = all.find((p) => p.slug === open.project);
    const base = { key: draftKey!, form: true, onBack: () => show(null) };
    const key = `${draftKey}:${revision}`;
    if (open.kind === 'task') {
      const task = owner?.stages.flatMap((s) => s.tasks).find((x) => x.id === open.id);
      panel = {
        ...base,
        label: t('planner.task.editTitle'),
        content: <TaskPanel key={key} taskId={open.id} project={open.project} readOnly={task && !task.can_edit} boardLink onClose={close} onCancel={cancel} onSaved={saved} onDeleted={removed} />,
      };
    } else if (open.kind === 'stage') {
      const stage = owner?.stages.find((s) => s.id === open.id);
      if (owner && stage) {
        panel = {
          ...base,
          label: t('planner.stage.editTitle'),
          content: <StagePanel key={key} project={open.project} stage={stage} readOnly={!owner.can_edit} onClose={close} onCancel={cancel} onSaved={saved} />,
        };
      }
    } else {
      panel = {
        ...base,
        label: t('planner.project.editTitle'),
        content: (
          <ProjectPanel
            key={key}
            slug={open.project}
            onClose={close}
            onCancel={cancel}
            onSaved={saved}
            onArchived={saved}
            onDeleted={() => {
              show(null);
              if (project === open.project) setParam({ project: '' });
              else void reload();
              focusHeading();
            }}
          />
        ),
      };
    }
  }

  const one = single ? all[0] : undefined;
  const summary = !data
    ? [' ']
    : one
      ? [
          one.name,
          t('planner.timeline.stages', { count: one.stages.length }),
          t('planner.timeline.lateTasks', { count: one.stages.flatMap((s) => s.tasks).filter((task) => taskLate(task, day) > 0).length }),
        ]
      : [
          t('planner.timeline.currentProjects', { count: all.length }),
          t('planner.timeline.lateProjects', { count: all.filter((p) => projectLate(p, day)).length }),
        ];

  return (
    <SplitView panel={panel} onClose={close}>
      <header className="cb-head">
        <div>
          <h1 tabIndex={-1}>{t('nav.timeline')}</h1>
          <p>{summary.join(' · ')}</p>
        </div>
        <div className="cb-head__end cb-gantt__filters">
          <FilterBar active={active} onClear={clear} sheetClassName="cb-phonefilters">
            <Filter label={t('planner.timeline.project')} value={project} onChange={(value) => setParam({ project: value })}>
              <option value="">{t('planner.timeline.all')}</option>
              {project && !projects.some((p) => p.slug === project) && <option value={project}>{project}</option>}
              {projects.map((p) => (
                <option key={p.slug} value={p.slug}>{p.archived_at ? t('planner.timeline.archived', { name: p.name }) : p.name}</option>
              ))}
            </Filter>
            <Filter label={t('planner.timeline.status')} value={status} onChange={(value) => setParam({ status: value })}>
              <option value="">{t('planner.timeline.all')}</option>
              {STATUSES.map((s) => (
                <option key={s} value={s}>{t(`planner.status.${s}`)}</option>
              ))}
            </Filter>
            <Filter label={t('planner.timeline.assignee')} value={assignee} onChange={(value) => setParam({ assignee: value })}>
              <option value="">{t('planner.timeline.all')}</option>
              {assignee && !owners.some((o) => o.key === assignee) && <option value={assignee}>—</option>}
              {owners.map((o) => (
                <option key={o.key} value={o.key}>{o.name}</option>
              ))}
            </Filter>
          </FilterBar>
          {/* Always takes its place, so that using it moves no control. */}
          <button type="button" className="cb-link cb-reset cb-gantt__clear" data-idle={!active || undefined} disabled={!active} onClick={clear}>
            {t('planner.timeline.clear')}
          </button>
        </div>
      </header>

      <div className="cb-gantt__tools">
        <span className="cb-gantt__legend">
          {STATUSES.map((s) => (
            <span key={s}><i style={{ background: STATUS_COLOR[s] }} />{t(`planner.status.${s}`)}</span>
          ))}
          <span><i data-mark />{t('planner.timeline.target')}</span>
        </span>
        <span className="cb-gantt__zoom">
          <button type="button" className="cb-outline" onClick={() => setGoToday((n) => n + 1)}>{t('planner.timeline.today')}</button>
          <div className="cb-seg" role="group" aria-label={t('planner.timeline.zoom')}>
            {ZOOMS.map((value) => (
              <button key={value} type="button" aria-pressed={zoom === value} onClick={() => setParam({ zoom: value })}>
                {t(`planner.timeline.${value}`)}
              </button>
            ))}
          </div>
        </span>
      </div>

      {one?.archived_at && <p className="cb-warn">{t('planner.project.archivedNote')}</p>}
      {data?.truncated && <p className="cb-warn">{t('planner.timeline.truncated')}</p>}
      {problem && <p role="alert" className="cb-error">{t(problem === 'missing' ? 'planner.project.missing' : 'planner.project.loadError')}</p>}
      {error && <p role="alert" className="cb-error">{error}</p>}

      {!data ? (
        !problem && <Skeleton rows={5} />
      ) : all.length === 0 ? (
        <p className="cb-muted">{t('planner.timeline.empty')}</p>
      ) : (
        <>
          {(status || assignee) && !rows.some((row) => row.kind !== 'target') && <p className="cb-muted">{t('planner.timeline.noMatch')}</p>}
          {rows.length > 0 && (
            <GanttChart
              // Another project is another axis: it starts at today again.
              key={project}
              rows={rows}
              projects={all}
              single={single}
              zoom={zoom}
              today={day}
              selected={panel && open ? `${open.kind}:${open.id}` : null}
              saving={saving}
              goToday={goToday}
              onOpen={toggle}
              onToggle={(key) => patch({ expanded: { ...kept.expanded, [project]: expanded.includes(key) ? expanded.filter((k) => k !== key) : [...expanded, key] } })}
              onChange={(target, dates) => void change(target, dates)}
            />
          )}
        </>
      )}
      {dialog}
    </SplitView>
  );
}
