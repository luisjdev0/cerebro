import { useState, type FormEvent } from 'react';
import { Download, Trash2 } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { Button } from 'tabdeck-ui';
import { ApiError } from '../lib/api';
import { exportCategory } from '../lib/categoryTransfer';
import { dropDraft } from '../lib/drafts';
import { archiveFlowCategory, countCategoryFlows, createFlowCategory, deleteFlowCategory, updateFlowCategory, type FlowCategory } from '../lib/flows';
import { slugify } from '../lib/memories';
import { useErrorMessage } from './formUi';
import { ArchiveButton } from './archive';
import { Confirm, useDraft } from './parts';
import { PanelFrame } from './SplitView';

export const flowCategoryDraftKey = (slug: string | null) => (slug === null ? 'flow-category-new' : `flow-category-edit:${slug}`);

/** Create a flow category, or edit and delete one. */
export function FlowCategoryPanel({ category, onClose, onCancel, onSaved, onDeleted, onArchived }: {
  /** `null` to create one. */
  category: FlowCategory | null;
  /** Leaving by the close button: the screen asks first if something would be lost. */
  onClose: () => void;
  onCancel: () => void;
  onSaved: (saved: FlowCategory) => void;
  onDeleted: () => void;
  onArchived: () => void;
}) {
  const { t } = useTranslation();
  const errMsg = useErrorMessage();
  const draftKey = flowCategoryDraftKey(category?.slug ?? null);
  const initial = {
    name: category?.name ?? '',
    slug: category?.slug ?? '',
    slugTouched: false,
    code: category?.code ?? '',
    description: category?.description ?? '',
  };
  const [form, update] = useDraft(draftKey, initial);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();
  const [toDelete, setToDelete] = useState<number | null>(null);
  const unchanged = category !== null && form.name === initial.name && form.description === initial.description;

  /** `denied` says what a 403 means here: each action has its own rule. */
  const run = async (fn: () => Promise<void>, denied?: string) => {
    setBusy(true);
    setError(undefined);
    try {
      await fn();
    } catch (e) {
      setError(denied && e instanceof ApiError && e.status === 403 ? denied : errMsg(e));
    } finally {
      setBusy(false);
    }
  };

  const submit = (e: FormEvent) => {
    e.preventDefault();
    const name = form.name.trim();
    const description = form.description.trim();
    void run(async () => {
      const saved = category
        ? await updateFlowCategory(category.slug, { name, description })
        : await createFlowCategory({ slug: form.slug, code: form.code.toUpperCase(), name, description: description || undefined });
      dropDraft(draftKey);
      onSaved(saved);
    }, category ? t('flows.cat.editDenied') : undefined);
  };
  const askDelete = () => void run(async () => setToDelete(await countCategoryFlows(category!.slug)));
  const doDelete = () => {
    const force = (toDelete ?? 0) > 0;
    setToDelete(null);
    void run(async () => {
      await deleteFlowCategory(category!.slug, force);
      dropDraft(draftKey);
      onDeleted();
    }, t('flows.cat.deleteDenied'));
  };

  const doArchive = () =>
    void run(async () => {
      await archiveFlowCategory(category!.slug);
      dropDraft(draftKey);
      onArchived();
    }, t('archive.denied'));

  return (
    <PanelFrame
      title={category ? t('flows.cat.editTitle') : t('flows.cat.newTitle')}
      onClose={onClose}
      footer={
        <>
          <Button variant="secondary" disabled={busy} onClick={onCancel}>{t('docs.actions.cancel')}</Button>
          <Button variant="primary" type="submit" form="flow-category-form" disabled={busy || unchanged || !form.name.trim() || !form.slug || !form.code}>
            {busy ? t('docs.actions.saving') : category ? t('docs.actions.save') : t('docs.actions.create')}
          </Button>
        </>
      }
    >
      <form id="flow-category-form" className="cb-form" onSubmit={submit}>
        <label className="cb-field">
          <span>{t('flows.cat.name')}</span>
          <input
            data-autofocus={category ? undefined : true}
            required
            className="cb-input"
            value={form.name}
            onChange={(e) => update({ name: e.target.value, ...(category || form.slugTouched ? {} : { slug: slugify(e.target.value) }) })}
          />
        </label>
        <label className="cb-field">
          <span>{t('flows.cat.slug')}</span>
          <input
            required
            readOnly={category !== null}
            pattern={category ? undefined : '[a-z0-9]+(-[a-z0-9]+)*'}
            maxLength={100}
            className="cb-input cb-mono"
            value={form.slug}
            onChange={(e) => update({ slug: e.target.value, slugTouched: true })}
          />
          <small>{category ? t('flows.cat.slugFixed') : t('flows.cat.slugHint')}</small>
        </label>
        <label className="cb-field">
          <span>{t('flows.cat.code')}</span>
          <input
            required
            readOnly={category !== null}
            maxLength={10}
            className="cb-input cb-mono"
            value={form.code}
            onChange={(e) => update({ code: e.target.value.replace(/[^a-zA-Z0-9]/g, '').toUpperCase() })}
          />
          <small>{category ? t('flows.cat.codeFixed') : t('flows.cat.codeHint')}</small>
        </label>
        <label className="cb-field">
          <span>{t('flows.cat.description')}</span>
          <textarea rows={7} className="cb-input" value={form.description} onChange={(e) => update({ description: e.target.value })} />
        </label>
      </form>
      {error && <p role="alert" className="cb-error">{error}</p>}
      {category && (
        <div className="cb-field">
          <div>
            <button type="button" className="cb-outline" disabled={busy} onClick={() => void run(async () => void (await exportCategory('flows', category.slug)))}>
              <Download size={15} aria-hidden /> {t('transfer.export')}
            </button>
          </div>
          <small>{t('transfer.flows.exportHint')}</small>
        </div>
      )}
      {category && (
        <div className="cb-danger-zone">
          <ArchiveButton
            title={t('flows.cat.archiveTitle', { name: category.name })}
            description={t('flows.cat.archiveDesc')}
            busy={busy}
            onConfirm={doArchive}
          />
          <button type="button" className="cb-outline cb-outline--danger" onClick={() => !busy && askDelete()}>
            <Trash2 size={15} aria-hidden /> {t('flows.cat.deleteOpen')}
          </button>
        </div>
      )}
      <Confirm
        open={toDelete !== null}
        onOpenChange={(o) => !o && setToDelete(null)}
        title={t('flows.cat.deleteTitle', { name: category?.name })}
        description={toDelete ? t('flows.cat.deleteWith', { count: toDelete }) : t('flows.cat.deleteEmpty')}
        confirmLabel={t('docs.actions.delete')}
        cancelLabel={t('docs.actions.cancel')}
        isPending={busy}
        onConfirm={doDelete}
      />
    </PanelFrame>
  );
}
