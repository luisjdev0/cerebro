// A project in a tab of its own: its board and its stages.
import { useCallback, useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { Pencil, Plus } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { Button } from 'tabdeck-ui';
import { ApiError } from '../lib/api';
import { useAuth } from '../lib/auth';
import { useDocTabs } from '../lib/docTabs';
import { dropDraft, getOpen, setOpen } from '../lib/drafts';
import { useLocale } from '../lib/i18n';
import {
  applyMove,
  deleteStage,
  getBoard,
  getStageView,
  getTaskList,
  moveTask,
  placeBefore,
  share,
  unarchiveProject,
  updateStage,
  updateTask,
  type Board,
  type StageWithTasks,
  type Status,
  type TaskSummary,
} from '../lib/planner';
import { Skeleton } from './listParts';
import { Bar, Confirm, useDiscardGuard } from './parts';
import { usePlannerError } from './plannerUi';
import { ProjectPanel, projectDraftKey } from './ProjectPanel';
import { focusHeading, SplitView, type Panel } from './SplitView';
import { StageList } from './StageList';
import { StagePanel, stageDraftKey } from './StagePanel';
import { TaskBoard } from './TaskBoard';
import { TaskPanel, taskDraftKey } from './TaskPanel';
import { TaskTable } from './TaskTable';

type Open = { kind: 'task'; id: string | null; status?: Status } | { kind: 'stage'; id: string | null } | { kind: 'project' };
type State = {
  view: 'board' | 'list' | 'stages';
  /** The stage the board is narrowed to. */
  stage: string | null;
  /** Expanded stages; `null` until one is toggled, when the current one is open. */
  expanded: string[] | null;
  open: Open | null;
};

export function ProjectTab({ docKey }: { docKey: string }) {
  const { docs, update, close: closeTab } = useDocTabs();
  const slug = docs[docKey]?.ref;
  if (!slug) return null;
  return <ProjectView key={slug} slug={slug} onTitle={(title) => update(docKey, { title })} onGone={() => closeTab(docKey)} />;
}

function ProjectView({ slug, onTitle, onGone }: { slug: string; onTitle: (title: string) => void; onGone: () => void }) {
  const { t } = useTranslation();
  const { formatDate } = useLocale();
  const { canSee } = useAuth();
  const errMsg = usePlannerError();
  const screen = `project:${slug}`;
  const [state, setState] = useState<State>(() => getOpen<State>(screen) ?? { view: 'board', stage: null, expanded: null, open: null });
  const { view, stage, open } = state;
  const patch = (next: Partial<State>) =>
    setState((current) => {
      const value = { ...current, ...next };
      setOpen(screen, value);
      return value;
    });
  const [board, setBoard] = useState<Board | null>(null);
  const [stages, setStages] = useState<StageWithTasks[] | null>(null);
  const [list, setList] = useState<{ items: TaskSummary[]; total: number } | null>(null);
  const [problem, setProblem] = useState<'missing' | 'load' | null>(null);
  const [error, setError] = useState<string>();
  const [deleting, setDeleting] = useState<StageWithTasks | null>(null);
  const { guard, dialog } = useDiscardGuard();
  const asked = useRef(0);

  const reload = useCallback(async () => {
    const mine = ++asked.current;
    try {
      const [next, staged, rows] = await Promise.all([
        getBoard(slug, stage ?? undefined),
        view === 'stages' ? getStageView(slug) : null,
        view === 'list' ? getTaskList({ project: slug, stage: stage ?? undefined, order: 'board' }) : null,
      ]);
      if (mine !== asked.current) return;
      setBoard(next);
      if (staged) setStages(staged.stages);
      if (rows) setList(rows);
      setProblem(null);
      onTitle(next.project.name);
    } catch (e) {
      if (mine !== asked.current) return;
      // The stage of the filter was deleted: show them all.
      if (stage && e instanceof ApiError && e.status === 404 && /no stage/.test(e.message)) return patch({ stage: null });
      setProblem(e instanceof ApiError && (e.status === 404 || e.status === 403) ? 'missing' : 'load');
    }
  }, [slug, stage, view]);
  useEffect(() => void reload(), [reload]);

  const project = board?.project;
  const readOnly = !!project?.archived_at;

  const draftOf = (value: Open | null) =>
    value === null ? null : value.kind === 'task' ? taskDraftKey(value.id) : value.kind === 'stage' ? stageDraftKey(slug, value.id) : projectDraftKey(slug);
  const draftKey = draftOf(open);
  const show = (next: Open | null) => patch({ open: next });
  const close = () => guard(draftKey, () => show(null));
  /** A second click on what is open closes its panel. */
  const toggle = (next: Open) => (draftOf(next) === draftKey ? close() : guard(draftKey, () => show(next)));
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

  const attempt = async (action: () => Promise<unknown>) => {
    setError(undefined);
    try {
      await action();
    } catch (e) {
      setError(errMsg(e));
    }
    await reload();
  };
  const move = (id: string, status: Status, before: string | null) => {
    setBoard((current) => current && { ...current, columns: applyMove(current.columns, id, status, before) });
    void attempt(() => moveTask(id, { status, ...(before ? { before_id: before } : {}) }));
  };
  const moveRow = (id: string, before: string | null) => {
    setList((current) => current && { ...current, items: placeBefore(current.items, id, before) });
    void attempt(() => moveTask(id, before ? { before_id: before } : {}));
  };
  const setStatus = (task: TaskSummary, status: Status) => {
    setList((current) => current && { ...current, items: current.items.map((row) => (row.id === task.id ? { ...row, status } : row)) });
    void attempt(() => updateTask(task.id, { status }));
  };
  const reorder = (id: string, position: number) => {
    setStages((current) => {
      const moved = current?.find((s) => s.id === id);
      if (!current || !moved) return current;
      const rest = current.filter((s) => s !== moved);
      return [...rest.slice(0, position), moved, ...rest.slice(position)];
    });
    void attempt(() => updateStage(slug, id, { position }));
  };

  const current = project?.current_stage?.id;
  const expanded = state.expanded ?? (current ? [current] : []);

  let panel: Panel | null = null;
  if (open && project) {
    const base = { key: draftKey!, form: true, onBack: () => show(null) };
    if (open.kind === 'task') {
      panel = {
        ...base,
        label: open.id ? t('planner.task.editTitle') : t('planner.task.newTitle'),
        content: (
          <TaskPanel key={draftKey} taskId={open.id} project={slug} defaults={{ status: open.status, stage: stage ?? undefined }} onClose={close} onCancel={cancel} onSaved={saved} onDeleted={removed} />
        ),
      };
    } else if (open.kind === 'stage') {
      const edited = open.id === null ? null : (project.stages.find((s) => s.id === open.id) ?? undefined);
      if (edited !== undefined) {
        panel = {
          ...base,
          label: edited ? t('planner.stage.editTitle') : t('planner.stage.newTitle'),
          content: <StagePanel key={draftKey} project={slug} stage={edited} onClose={close} onCancel={cancel} onSaved={saved} />,
        };
      }
    } else {
      panel = {
        ...base,
        label: t('planner.project.editTitle'),
        content: <ProjectPanel key={draftKey} slug={slug} onClose={close} onCancel={cancel} onSaved={saved} onArchived={saved} onDeleted={onGone} />,
      };
    }
  }

  if (!board || !project || problem === 'missing') {
    return (
      <SplitView panel={null} onClose={close}>
        {problem ? <p role="alert" className="cb-error">{t(problem === 'missing' ? 'planner.project.missing' : 'planner.project.loadError')}</p> : <Skeleton rows={4} />}
      </SplitView>
    );
  }

  const percent = Math.round(share(project.progress) * 100);
  const facts = [
    project.memory_context && (
      <span key="context">
        {t('planner.project.contextShort')}{' '}
        {canSee('memory') ? <Link to={`/memories?context=${encodeURIComponent(project.memory_context)}`}>{project.memory_context}</Link> : <b>{project.memory_context}</b>}
      </span>
    ),
    project.docs_category && (
      <span key="category">
        {t('planner.project.categoryShort')}{' '}
        {canSee('docs') ? <Link to={`/documents?category=${encodeURIComponent(project.docs_category)}`}>{project.docs_category}</Link> : <b>{project.docs_category}</b>}
      </span>
    ),
    <span key="goal">{project.target_date ? t('planner.project.goalLong', { date: formatDate(project.target_date) }) : t('planner.project.noGoal')}</span>,
  ].filter(Boolean);

  return (
    <SplitView panel={panel} onClose={close}>
      <header className="cb-head">
        <div>
          <span className="cb-head__title">
            <h1 tabIndex={-1}>{project.name}</h1>
            <button type="button" className="cb-icon" aria-label={t('planner.project.editOf', { name: project.name })} title={t('planner.project.editTitle')} onClick={() => toggle({ kind: 'project' })}>
              <Pencil size={15} aria-hidden />
            </button>
          </span>
          <div className="cb-projectfacts">{facts}</div>
        </div>
        <div className="cb-head__end">
          <div className="cb-seg" role="group" aria-label={t('planner.view')}>
            {(['board', 'list', 'stages'] as const).map((value) => (
              <button key={value} type="button" aria-pressed={view === value} onClick={() => value !== view && guard(draftKey, () => patch({ view: value, open: null }))}>
                {t(`planner.${value}`)}
              </button>
            ))}
          </div>
          {!readOnly && (
            <Button variant="primary" onClick={() => toggle(view === 'stages' ? { kind: 'stage', id: null } : { kind: 'task', id: null })}>
              <Plus size={15} aria-hidden /> {t(view === 'stages' ? 'planner.stage.new' : 'planner.task.new')}
            </Button>
          )}
        </div>
      </header>

      {readOnly && (
        <div className="cb-archived">
          <p className="cb-warn">{t('planner.project.archivedNote')}</p>
          <button type="button" className="cb-outline" onClick={() => void attempt(() => unarchiveProject(slug))}>{t('archive.restore')}</button>
        </div>
      )}

      <div className="cb-progress">
        <Bar value={share(project.progress)} />
        <span>{t('planner.project.progress', { done: project.progress.done, count: project.progress.total, percent })}</span>
      </div>

      {problem === 'load' && <p role="alert" className="cb-error">{t('planner.project.loadError')}</p>}
      {error && <p role="alert" className="cb-error">{error}</p>}
      {project.stages.length === 0 && <p className="cb-muted">{t('planner.task.noStages')}</p>}

      {view !== 'stages' ? (
        <>
          {project.stages.length > 0 && (
            <div className="cb-chips" role="group" aria-label={t('planner.stage.filter')}>
              <button type="button" aria-pressed={!stage} onClick={() => patch({ stage: null })}>{t('planner.stage.all')}</button>
              {project.stages.map((s) => (
                <button key={s.id} type="button" aria-pressed={stage === s.id} onClick={() => patch({ stage: s.id })}>{`${s.position + 1} · ${s.name}`}</button>
              ))}
            </div>
          )}
          {view === 'list' ? (
            list ? (
              <TaskTable
                tasks={list.items}
                total={list.total}
                groupLabel={t('planner.task.stage')}
                group={(task) => task.stage.name}
                selected={open?.kind === 'task' ? open.id : null}
                onSelect={(task) => toggle({ kind: 'task', id: task.id })}
                onReorder={readOnly ? undefined : moveRow}
                onStatus={readOnly ? undefined : setStatus}
              />
            ) : (
              <Skeleton rows={4} />
            )
          ) : (
          <TaskBoard
            columns={board.columns}
            tag={(task) => {
              const found = project.stages.find((s) => s.id === task.stage.id);
              return found ? t('planner.stage.tag', { position: found.position + 1 }) : task.stage.name;
            }}
            selected={open?.kind === 'task' ? open.id : null}
            onSelect={(task) => toggle({ kind: 'task', id: task.id })}
            onMove={readOnly ? undefined : (task, status, before) => move(task.id, status, before)}
            onAdd={readOnly ? undefined : (status) => toggle({ kind: 'task', id: null, status })}
          />
          )}
        </>
      ) : stages ? (
        <StageList
          stages={stages}
          expanded={expanded}
          selected={open?.kind === 'task' ? open.id : null}
          readOnly={readOnly}
          onToggle={(id) => patch({ expanded: expanded.includes(id) ? expanded.filter((x) => x !== id) : [...expanded, id] })}
          onTask={(task) => toggle({ kind: 'task', id: task.id })}
          onReorder={reorder}
          onEdit={(s) => toggle({ kind: 'stage', id: s.id })}
          onDelete={setDeleting}
        />
      ) : (
        <Skeleton rows={4} />
      )}

      {dialog}
      <Confirm
        open={deleting !== null}
        onOpenChange={(o) => !o && setDeleting(null)}
        title={t('planner.stage.deleteTitle', { name: deleting?.name })}
        description={t('planner.stage.deleteDesc', { count: deleting?.progress.total ?? 0 })}
        confirmLabel={t('planner.stage.delete')}
        cancelLabel={t('memory.actions.cancel')}
        onConfirm={() => {
          const target = deleting;
          setDeleting(null);
          if (!target) return;
          if (open?.kind === 'stage' && open.id === target.id) show(null);
          void attempt(() => deleteStage(slug, target.id));
        }}
      />
    </SplitView>
  );
}
