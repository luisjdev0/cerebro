import { useCallback, useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { ArrowRight, Plus } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { Button } from 'tabdeck-ui';
import { Card, CardGrid } from 'tabdeck-ui/data';
import { ArchiveSwitch, RestoreButton, useArchiving } from '../components/archive';
import { ProjectPanel, projectDraftKey } from '../components/ProjectPanel';
import { Badge, Bar, useDiscardGuard } from '../components/parts';
import { focusHeading, SplitView } from '../components/SplitView';
import { dropDraft, getOpen, setOpen } from '../lib/drafts';
import { useIntent } from '../lib/intents';
import { useLocale } from '../lib/i18n';
import { getPlannerStats, listProjects, projectUrl, share, shortDay, unarchiveProject, type ProjectSummary } from '../lib/planner';

export function Projects() {
  const { t } = useTranslation();
  const { lang } = useLocale();
  const navigate = useNavigate();
  const [all, setAll] = useState<ProjectSummary[] | null>(null);
  const [open_, setOpenTasks] = useState<number | null>(null);
  const [archived, setArchived] = useState(false);
  const [error, setError] = useState(false);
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

  const shown = (all ?? []).filter((p) => !!p.archived_at === archived);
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
          <Button variant="primary" onClick={() => toggle(null)}>
            <Plus size={15} aria-hidden /> {t('planner.project.new')}
          </Button>
        </div>
      </header>

      {error && <p role="alert" className="cb-error">{t('planner.project.loadError')}</p>}
      {archiving.error && <p role="alert" className="cb-error">{archiving.error}</p>}
      {shown.length === 0 && !error && <p className="cb-muted">{all === null ? '…' : t(archived ? 'planner.project.noArchived' : 'planner.project.empty')}</p>}

      <CardGrid aria-label={t('nav.projects')} minColumnWidth={270}>
        {shown.map((p) => {
          const body = (
            <>
              <h2>{p.name}</h2>
              <p className="cb-card__desc">{p.excerpt || t('planner.project.noDescription')}</p>
              {figure(p)}
              <Bar value={share(p.progress)} />
            </>
          );
          const link = (
            <button type="button" className="cb-link" aria-label={t('planner.project.viewBoardOf', { name: p.name })} onClick={() => board(p)}>
              {t('planner.project.viewBoard')} <ArrowRight size={14} aria-hidden />
            </button>
          );
          return archived ? (
            <Card key={p.slug} className="cb-card" label={t('planner.project.viewBoardOf', { name: p.name })} onSelect={() => board(p)}>
              {body}
              <div className="cb-card__foot">
                <RestoreButton name={p.name} busy={archiving.busy} onClick={() => archiving.restore(() => unarchiveProject(p.slug))} />
                {link}
              </div>
            </Card>
          ) : (
            <Card key={p.slug} className="cb-card" label={t('planner.project.viewBoardOf', { name: p.name })} onSelect={() => board(p)}>
              {body}
              <div className="cb-card__foot">
                <Badge>{stage(p)}</Badge>
                {link}
              </div>
            </Card>
          );
        })}
      </CardGrid>
      {dialog}
      {archiving.dialog}
    </SplitView>
  );
}
