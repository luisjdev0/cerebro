import { useCallback, useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Plus } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { Button, Select } from 'tabdeck-ui';
import { Card, CardGrid, Table, ViewSwitch, type TableColumn, type TableSort } from 'tabdeck-ui/data';
import { ArchiveSwitch, RestoreButton, useArchiving } from '../components/archive';
import { ProjectPanel, projectDraftKey } from '../components/ProjectPanel';
import { useDataView } from '../components/listParts';
import { Badge, Bar, useDiscardGuard } from '../components/parts';
import { useColumnLayout } from '../components/useColumnLayout';
import { focusHeading, SplitView } from '../components/SplitView';
import { dropDraft, getOpen, setOpen } from '../lib/drafts';
import { useIntent } from '../lib/intents';
import { useLocale } from '../lib/i18n';
import { usePlannerError } from '../components/plannerUi';
import { getPlannerStats, listProjects, PROJECT_STATUSES, projectUrl, rankProject, share, shortDay, unarchiveProject, updateProject, type ProjectStatus, type ProjectSummary } from '../lib/planner';

export function Projects() {
  const { t } = useTranslation();
  const { lang } = useLocale();
  const navigate = useNavigate();
  const [all, setAll] = useState<ProjectSummary[] | null>(null);
  const [open_, setOpenTasks] = useState<number | null>(null);
  const [archived, setArchived] = useState(false);
  const [error, setError] = useState(false);
  const [view, setView] = useDataView('cerebro.planner.projectsView');
  // No sort is the caller's own order, the only one rows can be moved in.
  const [sort, setSort] = useState<TableSort | null>(null);
  const [status, setStatus] = useState<ProjectStatus | ''>('');
  const [problem, setProblem] = useState<string>();
  const errMsg = usePlannerError();
  const layout = useColumnLayout('cerebro.planner.projectColumns');
  const [open, setOpenState] = useState(() => getOpen<{ slug: string | null }>('projects'));
  const { guard, dialog } = useDiscardGuard();

  const reload = useCallback(async () => {
    try {
      const [projects, stats] = await Promise.all([listProjects({ includeArchived: true }), getPlannerStats()]);
      setAll(projects);
      setOpenTasks(stats.tasks_by_status.pending + stats.tasks_by_status.in_progress);
      setError(false);
    } catch {
      setError(true);
    }
  }, []);
  useEffect(() => void reload(), [reload]);
  const archiving = useArchiving(reload, { title: (name) => t('planner.project.archiveTitle', { name }), description: t('planner.project.archiveDesc') });

  const show = (next: { slug: string | null } | null) => {
    setOpen('projects', next);
    setOpenState(next);
  };
  const draftKey = open ? projectDraftKey(open.slug) : null;
  const close = () => guard(draftKey, () => show(null));
  // A second click on the card that is open closes its panel.
  const toggle = (slug: string | null) => (open && open.slug === slug ? close() : guard(draftKey, () => show({ slug })));
  useIntent('projects', () => {
    if (!open || open.slug !== null) guard(draftKey, () => show({ slug: null }));
  });
  const board = (p: { slug: string; name: string }) => navigate(projectUrl(p.slug), { state: { docTitle: p.name } });
  const gone = () => {
    show(null);
    void reload();
    focusHeading();
  };

  const inView = (all ?? []).filter((p) => !!p.archived_at === archived);
  const shown = status ? inView.filter((p) => p.status === status) : inView;

  // Shown at once, then read again: what the server keeps is what stays.
  const change = async (next: ProjectSummary[], save: () => Promise<unknown>) => {
    setAll(next);
    setProblem(undefined);
    try {
      await save();
    } catch (e) {
      setProblem(errMsg(e));
    }
    await reload();
  };
  const reorder = (slug: string, before: string | null) => {
    const list = all ?? [];
    const moved = list.find((p) => p.slug === slug)!;
    const rest = list.filter((p) => p !== moved);
    const at = before === null ? rest.length : rest.findIndex((p) => p.slug === before);
    void change([...rest.slice(0, at), moved, ...rest.slice(at)], () => rankProject(slug, before));
  };
  const setProjectStatus = (project: ProjectSummary, next: ProjectStatus) =>
    void change((all ?? []).map((p) => (p === project ? { ...p, status: next } : p)), () => updateProject(project.slug, { status: next }));
  const statusName = (value: ProjectStatus) => t(`planner.project.statuses.${value}`);
  const panel = open
    ? {
        key: draftKey!,
        label: open.slug === null ? t('planner.project.newTitle') : t('planner.project.editTitle'),
        form: true,
        onBack: () => show(null),
        content: (
          <ProjectPanel
            key={draftKey}
            slug={open.slug}
            onClose={close}
            onCancel={() => {
              if (draftKey) dropDraft(draftKey);
              show(null);
            }}
            onSaved={() => {
              const created = open.slug === null;
              show(null);
              if (created) setArchived(false);
              void reload();
            }}
            onArchived={gone}
            onDeleted={gone}
          />
        ),
      }
    : null;

  const figure = (p: ProjectSummary) => (
    <div className="cb-figures">
      <strong>{p.progress.done}</strong>
      <span>
        {t('planner.project.ofTasks', { count: p.progress.total })} · {p.target_date ? t('planner.project.goal', { date: shortDay(p.target_date, lang) }) : t('planner.project.noGoal')}
      </span>
    </div>
  );
  const stage = (p: ProjectSummary) =>
    p.current_stage ? t('planner.project.stageOf', { position: p.current_stage.position + 1, total: p.stage_count }) : t(p.stage_count ? 'planner.project.completed' : 'planner.project.noStages');

  const value: Record<string, (p: ProjectSummary) => string | number> = {
    name: (p) => p.name.toLocaleLowerCase(lang),
    status: (p) => PROJECT_STATUSES.indexOf(p.status),
    stage: (p) => p.current_stage?.position ?? p.stage_count,
    progress: (p) => share(p.progress),
    goal: (p) => p.target_date ?? '9999',
  };
  const sorted = !sort ? shown : [...shown].sort((a, b) => {
    const [x, y] = [value[sort.key]!(a), value[sort.key]!(b)];
    return (x < y ? -1 : x > y ? 1 : 0) * (sort.direction === 'ascending' ? 1 : -1);
  });
  const columns: TableColumn<ProjectSummary>[] = [
    { key: 'name', header: t('planner.project.name'), flexible: true, sortable: true, card: 'title', render: (p) => p.name },
    {
      key: 'status',
      header: t('planner.project.status'),
      sortable: true,
      width: 170,
      render: (p) =>
        archived ? (
          statusName(p.status)
        ) : (
          <Select
            className="cb-rowselect"
            label={t('planner.project.statusOf', { name: p.name })}
            hideLabel
            placeholder={false}
            value={p.status}
            data-status={p.status}
            options={PROJECT_STATUSES.map((value) => ({ value, label: statusName(value) }))}
            onChange={(event) => setProjectStatus(p, event.target.value as ProjectStatus)}
          />
        ),
    },
    { key: 'stage', header: t('planner.project.currentStage'), sortable: true, render: (p) => p.current_stage?.name ?? stage(p) },
    {
      key: 'progress',
      header: t('planner.project.progressColumn'),
      sortable: true,
      width: 200,
      render: (p) => (
        <span className="cb-rowbar">
          <Bar value={share(p.progress)} />
          <span>{`${p.progress.done}/${p.progress.total}`}</span>
        </span>
      ),
    },
    { key: 'goal', header: t('planner.project.goalColumn'), sortable: true, render: (p) => (p.target_date ? shortDay(p.target_date, lang) : '—') },
    ...(archived
      ? [
          {
            key: 'actions',
            header: <span className="td-sr-only">{t('archive.restore')}</span>,
            label: t('archive.restore'),
            card: 'actions' as const,
            render: (p: ProjectSummary) => <RestoreButton name={p.name} busy={archiving.busy} onClick={() => archiving.restore(() => unarchiveProject(p.slug))} />,
          },
        ]
      : []),
  ];

  return (
    <SplitView panel={panel} onClose={close}>
      <header className="cb-head">
        <div>
          <h1 tabIndex={-1}>{t('nav.projects')}</h1>
          <p>
            {!all
              ? '\u00a0'
              : archived
                ? t('planner.project.archivedSummary', { count: shown.length })
                : `${t('planner.project.activeSummary', { count: shown.length })} · ${t('planner.project.openSummary', { count: open_ ?? 0 })}`}
          </p>
        </div>
        <div className="cb-head__end">
          <label className="cb-chip">
            <span>{t('planner.project.status')}</span>
            <select value={status} onChange={(e) => setStatus(e.target.value as ProjectStatus | '')}>
              <option value="">{t('planner.project.allStatuses')}</option>
              {PROJECT_STATUSES.map((value) => (
                <option key={value} value={value}>{statusName(value)}</option>
              ))}
            </select>
          </label>
          <ArchiveSwitch
            archived={archived}
            onChange={(next) =>
              guard(draftKey, () => {
                show(null);
                archiving.clearError();
                setArchived(next);
              })
            }
            label={t('planner.project.show')}
            activeLabel={t('planner.project.showActive')}
            archivedLabel={t('planner.project.showArchived')}
          />
          <ViewSwitch value={view} onChange={setView} />
          <Button variant="primary" onClick={() => toggle(null)}>
            <Plus size={15} aria-hidden /> {t('planner.project.new')}
          </Button>
        </div>
      </header>

      {error && <p role="alert" className="cb-error">{t('planner.project.loadError')}</p>}
      {archiving.error && <p role="alert" className="cb-error">{archiving.error}</p>}
      {problem && <p role="alert" className="cb-error">{problem}</p>}
      {shown.length === 0 && !error && <p className="cb-muted">{all === null ? '…' : t(status && inView.length ? 'planner.project.noneWithStatus' : archived ? 'planner.project.noArchived' : 'planner.project.empty')}</p>}

      {view === 'table' ? (
        shown.length > 0 && (
          <>
            <div className="cb-tablebar">
              {sort && !archived && (
                <button type="button" className="cb-link" onClick={() => setSort(null)}>
                  {t('planner.task.ownOrder')}
                </button>
              )}
              {layout.resetButton}
            </div>
            <Table
              className="cb-table"
              label={t('nav.projects')}
              rows={sorted}
              getRowKey={(p) => p.slug}
              onRowSelect={board}
              sort={sort}
              // A third click on a column goes back to the own order.
              onSortChange={(next) => setSort(sort?.key === next.key && sort.direction === 'descending' ? null : next)}
              rowLabel={(p) => p.name}
              onRowReorder={!archived && !sort ? reorder : undefined}
              columns={columns}
              {...layout.tableProps(columns.map((column) => column.key))}
            />
          </>
        )
      ) : (
      <CardGrid aria-label={t('nav.projects')} minColumnWidth={270}>
        {shown.map((p) => {
          const body = (
            <>
              <div className="cb-card__head">
                <h2>{p.name}</h2>
                <span className="cb-pill" data-status={p.status}>{statusName(p.status)}</span>
              </div>
              <p className="cb-card__desc">{p.excerpt || t('planner.project.noDescription')}</p>
              {figure(p)}
              <Bar value={share(p.progress)} />
            </>
          );
          return archived ? (
            <Card key={p.slug} className="cb-card" label={t('planner.project.viewBoardOf', { name: p.name })} onSelect={() => board(p)}>
              {body}
              <div className="cb-card__foot">
                <RestoreButton name={p.name} busy={archiving.busy} onClick={() => archiving.restore(() => unarchiveProject(p.slug))} />
              </div>
            </Card>
          ) : (
            <Card key={p.slug} className="cb-card" label={t('planner.project.viewBoardOf', { name: p.name })} onSelect={() => board(p)}>
              {body}
              <div className="cb-card__foot">
                <Badge>{stage(p)}</Badge>
              </div>
            </Card>
          );
        })}
      </CardGrid>
      )}
      {dialog}
      {archiving.dialog}
    </SplitView>
  );
}
