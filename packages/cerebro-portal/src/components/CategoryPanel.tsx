import { useState, type FormEvent } from 'react';
import { Download, Trash2 } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { Button } from 'tabdeck-ui';
import { ApiError } from '../lib/api';
import { exportCategory } from '../lib/categoryTransfer';
import { archiveCategory, countCategoryDocuments, createCategory, deleteCategory, updateCategory, type Category } from '../lib/documents';
import { dropDraft } from '../lib/drafts';
import { slugify } from '../lib/memories';
import { useErrorMessage } from './formUi';
import { ArchiveButton } from './archive';
import { Confirm, useDraft } from './parts';
import { PanelFrame } from './SplitView';

export const categoryDraftKey = (slug: string | null) => (slug === null ? 'category-new' : `category-edit:${slug}`);

/** Create a category, or edit and delete one. */
export function CategoryPanel({ category, onClose, onCancel, onSaved, onDeleted, onArchived }: {
  /** `null` to create one. */
  category: Category | null;
  /** Leaving by the close button: the screen asks first if something would be lost. */
  onClose: () => void;
  onCancel: () => void;
  onSaved: (saved: Category) => void;
  onDeleted: () => void;
  onArchived: () => void;
}) {
  const { t } = useTranslation();
  const errMsg = useErrorMessage();
  const draftKey = categoryDraftKey(category?.slug ?? null);
  const initial = {
    name: category?.name ?? '',
    slug: category?.slug ?? '',
    slugTouched: false,
    description: category?.description ?? '',
    hidden: category?.hidden ?? false,
  };
  const [form, update] = useDraft(draftKey, initial);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();
  const [toDelete, setToDelete] = useState<number | null>(null);
  const unchanged = category !== null && form.name === initial.name && form.description === initial.description && form.hidden === initial.hidden;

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
        ? await updateCategory(category.slug, { name, description, hidden: form.hidden })
        : await createCategory({ slug: form.slug, name, description: description || undefined, hidden: form.hidden });
      dropDraft(draftKey);
      onSaved(saved);
    }, category ? t('docs.cat.editDenied') : undefined);
  };
  const askDelete = () => void run(async () => setToDelete(await countCategoryDocuments(category!.slug)));
  const doDelete = () => {
    const force = (toDelete ?? 0) > 0;
    setToDelete(null);
    void run(async () => {
      await deleteCategory(category!.slug, force);
      dropDraft(draftKey);
      onDeleted();
    }, t('docs.cat.deleteDenied'));
  };

  const doArchive = () =>
    void run(async () => {
      await archiveCategory(category!.slug);
      dropDraft(draftKey);
      onArchived();
    }, t('archive.denied'));

  return (
    <PanelFrame
      title={category ? t('docs.cat.editTitle') : t('docs.cat.newTitle')}
      onClose={onClose}
      footer={
        <>
          <Button variant="secondary" disabled={busy} onClick={onCancel}>{t('docs.actions.cancel')}</Button>
          <Button variant="primary" type="submit" form="category-form" disabled={busy || unchanged || !form.name.trim() || !form.slug}>
            {busy ? t('docs.actions.saving') : category ? t('docs.actions.save') : t('docs.actions.create')}
          </Button>
        </>
      }
    >
      <form id="category-form" className="cb-form" onSubmit={submit}>
        <label className="cb-field">
          <span>{t('docs.cat.name')}</span>
          <input
            data-autofocus={category ? undefined : true}
            required
            className="cb-input"
            value={form.name}
            onChange={(e) => update({ name: e.target.value, ...(category || form.slugTouched ? {} : { slug: slugify(e.target.value) }) })}
          />
        </label>
        <label className="cb-field">
          <span>{t('docs.cat.slug')}</span>
          <input
            required
            readOnly={category !== null}
            pattern={category ? undefined : '[a-z0-9]+(-[a-z0-9]+)*'}
            maxLength={100}
            className="cb-input cb-mono"
            value={form.slug}
            onChange={(e) => update({ slug: e.target.value, slugTouched: true })}
          />
          <small>{category ? t('docs.cat.slugFixed') : t('docs.cat.slugHint')}</small>
        </label>
        <label className="cb-field">
          <span>{t('docs.cat.description')}</span>
          <textarea rows={7} className="cb-input" value={form.description} onChange={(e) => update({ description: e.target.value })} />
        </label>
        <div className="cb-field">
          <label className="cb-check">
            <input type="checkbox" checked={form.hidden} disabled={category?.locked} onChange={(e) => update({ hidden: e.target.checked })} />
            {t('docs.cat.hidden')}
          </label>
          <small>{t('docs.cat.hiddenHint')}</small>
        </div>
      </form>
      {error && <p role="alert" className="cb-error">{error}</p>}
      {category && (
        <div className="cb-field">
          <div>
            <button type="button" className="cb-outline" disabled={busy} onClick={() => void run(async () => void (await exportCategory('docs', category.slug)))}>
              <Download size={15} aria-hidden /> {t('transfer.export')}
            </button>
          </div>
          <small>{t('transfer.docs.exportHint')}</small>
        </div>
      )}
      {category && (
        <div className="cb-danger-zone">
          <ArchiveButton
            title={t('docs.cat.archiveTitle', { name: category.name })}
            description={t('docs.cat.archiveDesc')}
            busy={busy}
            onConfirm={doArchive}
          />
          <button type="button" className="cb-outline cb-outline--danger" onClick={() => !busy && askDelete()}>
            <Trash2 size={15} aria-hidden /> {t('docs.cat.deleteOpen')}
          </button>
        </div>
      )}
      <Confirm
        open={toDelete !== null}
        onOpenChange={(o) => !o && setToDelete(null)}
        title={t('docs.cat.deleteTitle', { name: category?.name })}
        description={toDelete ? t('docs.cat.deleteWith', { count: toDelete }) : t('docs.cat.deleteEmpty')}
        confirmLabel={t('docs.actions.delete')}
        cancelLabel={t('docs.actions.cancel')}
        isPending={busy}
        onConfirm={doDelete}
      />
    </PanelFrame>
  );
}
