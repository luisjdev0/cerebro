// The side panel of a project: create one, or edit, archive and delete it.
import { useEffect, useState, type FormEvent } from 'react';
import { Trash2 } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { Button } from 'tabdeck-ui';
import { useAuth } from '../lib/auth';
import { listCategories } from '../lib/documents';
import { dropDraft } from '../lib/drafts';
import { listContexts, slugify } from '../lib/memories';
import { archiveProject, createProject, getProject, updateProject, PROJECT_STATUSES, type Project, type ProjectStatus } from '../lib/planner';
import { ArchiveButton } from './archive';
import { DateField } from './DateField';
import { DeleteProjectDialog } from './DeleteProjectDialog';
import { Skeleton } from './listParts';
import { useDraft } from './parts';
import { usePlannerError } from './plannerUi';
import { PanelFrame } from './SplitView';

export const projectDraftKey = (slug: string | null) => (slug === null ? 'project-new' : `project-edit:${slug}`);

type Props = {
  /** `null` to create one. */
  slug: string | null;
  onClose: () => void;
  onCancel: () => void;
  onSaved: (project: Project) => void;
  onArchived: () => void;
  onDeleted: () => void;
};

export function ProjectPanel(props: Props) {
  const { t } = useTranslation();
  const errMsg = usePlannerError();
  const [project, setProject] = useState<Project | null>(null);
  const [problem, setProblem] = useState<string>();
  useEffect(() => {
    if (!props.slug) return;
    let cancelled = false;
    getProject(props.slug).then((p) => !cancelled && setProject(p), (e) => !cancelled && setProblem(errMsg(e)));
    return () => {
      cancelled = true;
    };
  }, [props.slug]);

  if (props.slug && project?.slug !== props.slug) {
    return (
      <PanelFrame title={t('planner.project.editTitle')} onClose={props.onClose}>
        {problem ? <p role="alert" className="cb-error">{problem}</p> : <Skeleton rows={5} />}
      </PanelFrame>
    );
  }
  return <ProjectForm key={props.slug ?? 'new'} {...props} project={props.slug ? project : null} />;
}

type Option = { slug: string; name: string };

/** A reference to something of another module: its list, keeping what is set but not listed. */
function Reference({ label, value, options, empty, owned, onChange }: { label: string; value: string; options: Option[]; empty: string; owned?: boolean; onChange: (value: string) => void }) {
  const { t } = useTranslation();
  return (
    <label className="cb-field">
      <span>{label}</span>
      <select className="cb-input" disabled={owned} value={value} onChange={(e) => onChange(e.target.value)}>
        <option value="">{empty}</option>
        {value && !options.some((o) => o.slug === value) && <option value={value}>{value}</option>}
        {options.map((o) => (
          <option key={o.slug} value={o.slug}>{o.name}</option>
        ))}
      </select>
    </label>
  );
}

function ProjectForm({ project, onClose, onCancel, onSaved, onArchived, onDeleted }: Props & { project: Project | null }) {
  const { t } = useTranslation();
  const { canSee } = useAuth();
  const errMsg = usePlannerError();
  const draftKey = projectDraftKey(project?.slug ?? null);
  const initial = {
    name: project?.name ?? '',
    slug: project?.slug ?? '',
    slugTouched: false,
    description: project?.description ?? '',
    target: project?.target_date ?? '',
    context: project?.memory_context ?? '',
    category: project?.docs_category ?? '',
    stages: '',
    link: false,
    status: project?.status ?? ('active' as ProjectStatus),
  };
  const [form, update] = useDraft(draftKey, initial);
  const [contexts, setContexts] = useState<Option[]>([]);
  const [categories, setCategories] = useState<Option[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();
  const [deleting, setDeleting] = useState(false);
  useEffect(() => {
    if (canSee('memory')) listContexts().then(setContexts, () => undefined);
    if (canSee('docs')) listCategories().then(setCategories, () => undefined);
  }, []);
  const changed = (['name', 'description', 'target', 'context', 'category', 'status'] as const).some((k) => form[k] !== initial[k]);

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
    const body = {
      name: form.name.trim(),
      description: form.description.trim() || null,
      target_date: form.target || null,
      // A new project only links what is chosen under "link existing"; the planner creates the rest.
      memory_context: (project || form.link ? form.context : '') || null,
      docs_category: (project || form.link ? form.category : '') || null,
    };
    void run(async () => {
      const stages = [...new Set(form.stages.split('\n').map((s) => s.trim()).filter(Boolean))];
      const saved = project
        ? await updateProject(project.slug, { ...body, status: form.status })
        : await createProject({ ...body, slug: form.slug, stages: stages.map((name) => ({ name })) });
      dropDraft(draftKey);
      onSaved(saved);
    });
  };

  const references = (
    <>
      <Reference label={t('planner.project.context')} value={form.context} options={contexts} empty={t(project ? 'planner.project.none' : 'planner.project.ownSpace')} owned={project?.owns_memory_context} onChange={(context) => update({ context })} />
      <Reference label={t('planner.project.category')} value={form.category} options={categories} empty={t(project ? 'planner.project.none' : 'planner.project.ownSpace')} owned={project?.owns_docs_category} onChange={(category) => update({ category })} />
    </>
  );

  return (
    <PanelFrame
      title={project ? t('planner.project.editTitle') : t('planner.project.newTitle')}
      onClose={onClose}
      footer={
        <>
          <Button variant="secondary" disabled={busy} onClick={onCancel}>{t('memory.actions.cancel')}</Button>
          <Button variant="primary" type="submit" form="project-form" disabled={busy || !form.name.trim() || !form.slug || (project !== null && !changed)}>
            {busy ? t('memory.actions.saving') : project ? t('memory.actions.save') : t('memory.actions.create')}
          </Button>
        </>
      }
    >
      <form id="project-form" className="cb-form" onSubmit={submit}>
        <label className="cb-field">
          <span>{t('planner.project.name')}</span>
          <input
            data-autofocus={project ? undefined : true}
            required
            maxLength={200}
            className="cb-input"
            value={form.name}
            onChange={(e) => update({ name: e.target.value, ...(project || form.slugTouched ? {} : { slug: slugify(e.target.value) }) })}
          />
        </label>
        <label className="cb-field">
          <span>{t('memory.form.slug')}</span>
          <input
            required
            readOnly={project !== null}
            pattern={project ? undefined : '[a-z0-9]+(-[a-z0-9]+)*'}
            maxLength={100}
            className="cb-input cb-mono"
            value={form.slug}
            onChange={(e) => update({ slug: e.target.value, slugTouched: true })}
          />
          <small>{project ? t('planner.project.slugFixed') : t('memory.form.slugHint')}</small>
        </label>
        {project && (
          <label className="cb-field">
            <span>{t('planner.project.status')}</span>
            <select className="cb-input" value={form.status} onChange={(e) => update({ status: e.target.value as ProjectStatus })}>
              {PROJECT_STATUSES.map((value) => (
                <option key={value} value={value}>{t(`planner.project.statuses.${value}`)}</option>
              ))}
            </select>
          </label>
        )}
        <label className="cb-field">
          <span>{t('planner.project.description')}</span>
          <textarea rows={8} maxLength={4000} className="cb-input" value={form.description} onChange={(e) => update({ description: e.target.value })} />
        </label>
        <DateField label={t('planner.project.target')} value={form.target} onChange={(target) => update({ target })} />
        {project ? (
          references
        ) : (
          <fieldset className="cb-fieldset">
            <legend>{t('planner.project.space')}</legend>
            {([false, true] as const).map((link) => (
              <label key={String(link)} className="cb-choice">
                <input type="radio" name="project-space" checked={form.link === link} onChange={() => update({ link })} />
                <span>
                  <b>{t(link ? 'planner.project.spaceLink' : 'planner.project.spaceOwn')}</b>
                  <small>{link ? t('planner.project.spaceLinkHint') : t('planner.project.spaceOwnHint', { slug: form.slug || '…' })}</small>
                </span>
              </label>
            ))}
            {form.link && references}
          </fieldset>
        )}
        {!project && (
          <label className="cb-field">
            <span>{t('planner.project.stages')}</span>
            <textarea rows={5} className="cb-input" value={form.stages} onChange={(e) => update({ stages: e.target.value })} />
            <small>{t('planner.project.stagesHint')}</small>
          </label>
        )}
      </form>
      {error && <p role="alert" className="cb-error">{error}</p>}
      {project && (
        <div className="cb-danger-zone">
          {!project.archived_at && (
            <ArchiveButton
              title={t('planner.project.archiveTitle', { name: project.name })}
              description={t('planner.project.archiveDesc')}
              busy={busy}
              onConfirm={() =>
                void run(async () => {
                  await archiveProject(project.slug);
                  dropDraft(draftKey);
                  onArchived();
                })
              }
            />
          )}
          <button type="button" className="cb-outline cb-outline--danger" disabled={busy} onClick={() => setDeleting(true)}>
            <Trash2 size={15} aria-hidden /> {t('planner.project.delete')}…
          </button>
        </div>
      )}
      {project && deleting && (
        <DeleteProjectDialog
          project={project}
          onClose={() => setDeleting(false)}
          onArchived={() => {
            dropDraft(draftKey);
            onArchived();
          }}
          onDeleted={() => {
            dropDraft(draftKey);
            onDeleted();
          }}
        />
      )}
    </PanelFrame>
  );
}
