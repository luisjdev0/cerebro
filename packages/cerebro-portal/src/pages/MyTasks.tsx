// The board across every project the session sees.
import { useCallback, useEffect, useRef, useState } from 'react';
import { Plus } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { Button } from 'tabdeck-ui';
import { FilterBar } from 'tabdeck-ui/data';
import { Filter } from '../components/listParts';
import { useDiscardGuard } from '../components/parts';
import { usePlannerError } from '../components/plannerUi';
import { focusHeading, SplitView } from '../components/SplitView';
import { TaskBoard } from '../components/TaskBoard';
import { TaskPanel, taskDraftKey } from '../components/TaskPanel';
import { TaskTable } from '../components/TaskTable';
import { dropDraft, getOpen, setOpen } from '../lib/drafts';
import { useIntent } from '../lib/intents';
import { applyMove, getPlannerStats, getTaskColumns, getTaskList, listProjects, placeBefore, moveTask, rankTask, updateTask, type Column, type DueFilter, type PlannerStats, type ProjectSummary, type Status, type TaskSummary } from '../lib/planner';

type Open = { id: string | null; status?: Status };
type State = { project: string; due: DueFilter; open: Open | null; view?: 'board' | 'list' };

export function MyTasks() {
  const { t } = useTranslation();
  const errMsg = usePlannerError();
  const [state, setState] = useState<State>(() => getOpen<State>('myTasks') ?? { project: '', due: '', open: null });
  const { project, due, open, view = 'board' } = state;
  const patch = (next: Partial<State>) =>
    setState((current) => {
      const value = { ...current, ...next };
      setOpen('myTasks', value);
      return value;
    });
  const [columns, setColumns] = useState<Column[] | null>(null);
  const [list, setList] = useState<{ items: TaskSummary[]; total: number } | null>(null);
  const [projects, setProjects] = useState<ProjectSummary[]>([]);
  const [stats, setStats] = useState<PlannerStats | null>(null);
  const [error, setError] = useState<string>();
  const { guard, dialog } = useDiscardGuard();
  // The latest request wins: a slower one for filters left behind is dropped.
  const asked = useRef(0);

  const reload = useCallback(async () => {
    const mine = ++asked.current;
    try {
      const [next, rows, all, figures] = await Promise.all([
        view === 'board' ? getTaskColumns({ project, due }) : null,
        view === 'list' ? getTaskList({ project, due, order: 'manual' }) : null,
        listProjects(),
        getPlannerStats(),
      ]);
      if (mine !== asked.current) return;
      if (next) setColumns(next);
      if (rows) setList(rows);
      setProjects(all);
      setStats(figures);
    } catch (e) {
      if (mine === asked.current) setError(errMsg(e));
    }
  }, [project, due, view]);
  useEffect(() => void reload(), [reload]);

  const show = (next: Open | null) => patch({ open: next });
  const draftKey = open ? taskDraftKey(open.id) : null;
  const close = () => guard(draftKey, () => show(null));
  const toggle = (id: string) => (open?.id === id ? close() : guard(draftKey, () => show({ id })));
  const add = (status?: Status) => guard(draftKey, () => show({ id: null, status }));
  useIntent('myTasks', () => {
    if (!open || open.id !== null) add();
  });
  const saved = () => {
    show(null);
    void reload();
  };

  const move = async (id: string, status: Status, before: string | null) => {
    const from = columns?.find((c) => c.tasks.some((t) => t.id === id))?.status;
    setError(undefined);
    setColumns((current) => current && applyMove(current, id, status, before));
    try {
      // A new column is a change of the task; its place among mine is only mine.
      if (from !== status) await moveTask(id, { status });
      await rankTask(id, before);
    } catch (e) {
      setError(errMsg(e));
    }
    await reload();
  };

  const attempt = async (action: () => Promise<unknown>) => {
    setError(undefined);
    try {
      await action();
    } catch (e) {
      setError(errMsg(e));
    }
    await reload();
  };
  const moveRow = (id: string, before: string | null) => {
    setList((current) => current && { ...current, items: placeBefore(current.items, id, before) });
    void attempt(() => rankTask(id, before));
  };
  const setStatus = (task: TaskSummary, status: Status) => {
    setList((current) => current && { ...current, items: current.items.map((row) => (row.id === task.id ? { ...row, status } : row)) });
    void attempt(() => updateTask(task.id, { status }));
  };

  const panel = open
    ? {
        key: draftKey!,
        label: open.id === null ? t('planner.task.newTitle') : t('planner.task.editTitle'),
        form: true,
        onBack: () => show(null),
        content: (
          <TaskPanel
            key={draftKey}
            taskId={open.id}
            projects={projects}
            defaults={{ status: open.status }}
            boardLink
            onClose={close}
            onCancel={() => {
              if (draftKey) dropDraft(draftKey);
              show(null);
            }}
            onSaved={saved}
            onDeleted={() => {
              saved();
              focusHeading();
            }}
          />
        ),
      }
    : null;

  const count = stats ? stats.tasks - stats.tasks_by_status.done : 0;

  return (
    <SplitView panel={panel} onClose={close}>
      <header className="cb-head">
        <div>
          <h1 tabIndex={-1}>{t('nav.myTasks')}</h1>
          <p>
            {stats
              ? [
                  `${t('planner.mine.open', { count })} ${t('planner.mine.inProjects', { count: stats.projects })}`,
                  t('planner.mine.overdue', { count: stats.overdue }),
                  t('planner.mine.blocked', { count: stats.tasks_by_status.blocked }),
                ].join(' · ')
              : '\u00a0'}
          </p>
        </div>
        <div className="cb-head__end">
          <div className="cb-seg" role="group" aria-label={t('planner.view')}>
            {(['board', 'list'] as const).map((value) => (
              <button key={value} type="button" aria-pressed={view === value} onClick={() => patch({ view: value })}>
                {t(`planner.${value}`)}
              </button>
            ))}
          </div>
          <Button variant="primary" onClick={() => add()}>
            <Plus size={15} aria-hidden /> {t('planner.task.new')}
          </Button>
        </div>
      </header>

      <div className="cb-toolbar">
        <FilterBar active={(project ? 1 : 0) + (due ? 1 : 0)} onClear={() => patch({ project: '', due: '' })} sheetClassName="cb-phonefilters">
          <Filter label={t('planner.mine.project')} value={project} onChange={(value) => patch({ project: value })}>
            <option value="">{t('planner.mine.allProjects')}</option>
            {projects.map((p) => (
              <option key={p.slug} value={p.slug}>{p.name}</option>
            ))}
          </Filter>
          <Filter label={t('planner.mine.date')} value={due} onChange={(value) => patch({ due: value as DueFilter })}>
            <option value="">{t('planner.mine.anyDate')}</option>
            <option value="overdue">{t('planner.mine.due.overdue')}</option>
            <option value="this_week">{t('planner.mine.due.this_week')}</option>
            <option value="none">{t('planner.mine.due.none')}</option>
          </Filter>
        </FilterBar>
      </div>

      {error && <p role="alert" className="cb-error">{error}</p>}
      {view === 'list' ? (
        list ? (
          <TaskTable
            tasks={list.items}
            total={list.total}
            groupLabel={t('planner.mine.project')}
            group={(task) => task.project.name}
            selected={open?.id ?? null}
            onSelect={(task) => toggle(task.id)}
            onReorder={moveRow}
            onStatus={setStatus}
          />
        ) : (
          !error && <p className="cb-muted">…</p>
        )
      ) : columns ? (
        <TaskBoard
          columns={columns}
          tag={(task) => task.project.name}
          selected={open?.id ?? null}
          onSelect={(task) => toggle(task.id)}
          onMove={(task, status, before) => void move(task.id, status, before)}
          onAdd={(status) => add(status)}
        />
      ) : (
        !error && <p className="cb-muted">…</p>
      )}
      {dialog}
    </SplitView>
  );
}
