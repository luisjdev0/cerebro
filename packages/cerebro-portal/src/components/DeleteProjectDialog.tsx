// Deleting a project: what goes with it, confirmed by typing its name.
import { useEffect, useState, type FormEvent } from 'react';
import { Dialog } from 'radix-ui';
import { useTranslation } from 'react-i18next';
import { Button } from 'tabdeck-ui';
import { archiveProject, deleteProject, previewProjectDeletion, type DeletionPreview, type Project } from '../lib/planner';
import { Skeleton } from './listParts';
import { usePlannerError } from './plannerUi';

type Props = { project: Project; onClose: () => void; onArchived: () => void; onDeleted: () => void };

export function DeleteProjectDialog({ project, onClose, onArchived, onDeleted }: Props) {
  const { t } = useTranslation();
  const errMsg = usePlannerError();
  const [preview, setPreview] = useState<DeletionPreview>();
  const [typed, setTyped] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();
  useEffect(() => {
    let cancelled = false;
    previewProjectDeletion(project.slug).then((p) => !cancelled && setPreview(p), (e) => !cancelled && setError(errMsg(e)));
    return () => {
      cancelled = true;
    };
  }, [project.slug]);

  const confirmed = preview !== undefined && typed.trim() === project.name.trim();
  const run = async (action: (slug: string) => Promise<unknown>, done: () => void) => {
    setBusy(true);
    setError(undefined);
    try {
      await action(project.slug);
      done();
    } catch (e) {
      setError(errMsg(e));
      setBusy(false);
    }
  };
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (confirmed && !busy) void run(deleteProject, onDeleted);
  };
  const rows = preview
    ? [
        ['tasks', preview.tasks, preview.tasks_by_others] as const,
        ...(preview.memory_context ? [['memories', preview.memories, preview.memories_by_others] as const] : []),
        ...(preview.docs_category ? [['documents', preview.documents, preview.documents_by_others] as const] : []),
      ]
    : [];

  return (
    <Dialog.Root open onOpenChange={(open) => !open && !busy && onClose()}>
      {/* Inside the shell, where the theme's colors and type are defined. */}
      <Dialog.Portal container={document.querySelector<HTMLElement>('.td-shell') ?? undefined}>
        <Dialog.Overlay className="cb-modal-overlay" />
        <Dialog.Content className="cb-modal">
          <Dialog.Title>{t('planner.project.deleteTitle', { name: project.name })}</Dialog.Title>
          <Dialog.Description>{t('planner.project.deleteDesc')}</Dialog.Description>
          {preview ? (
            <dl className="cb-counts">
              {rows.map(([key, total, others]) => (
                <div key={key}>
                  <dt>{t(`planner.project.counts.${key}`)}</dt>
                  <dd>
                    <b>{total}</b>
                    {others > 0 && <span> · {t('planner.project.byOthers', { count: others })}</span>}
                  </dd>
                </div>
              ))}
            </dl>
          ) : (
            !error && <Skeleton rows={3} />
          )}
          <form onSubmit={submit}>
            <label className="cb-field">
              <span>{t('planner.project.typeName', { name: project.name })}</span>
              <input className="cb-input" autoComplete="off" spellCheck={false} value={typed} onChange={(e) => setTyped(e.target.value)} />
            </label>
            {error && <p role="alert" className="cb-error">{error}</p>}
            <div className="cb-modal-actions">
              {!project.archived_at && (
                <Button variant="secondary" disabled={busy} onClick={() => void run(archiveProject, onArchived)}>{t('planner.project.archiveInstead')}</Button>
              )}
              <Button variant="secondary" disabled={busy} onClick={onClose}>{t('memory.actions.cancel')}</Button>
              <button type="submit" className="cb-destroy" disabled={!confirmed || busy}>{t('planner.project.deleteAll')}</button>
            </div>
          </form>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
