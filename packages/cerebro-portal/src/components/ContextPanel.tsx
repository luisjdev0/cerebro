import { useState, type FormEvent } from 'react';
import { Trash2 } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { Button } from 'tabdeck-ui';
import { ApiError } from '../lib/api';
import { archiveContext, CONTEXT_KINDS, countContextMemories, createContext, deleteContext, slugify, updateContext, type Context } from '../lib/memories';
import { canonicalKind } from '../lib/contexts';
import { dropDraft } from '../lib/drafts';
import { expiryPatch, newExpiry } from '../lib/expiry';
import { ExpiryField } from './ExpiryField';
import { Compactions } from './Compactions';
import { useErrorMessage } from './formUi';
import { ArchiveButton } from './archive';
import { Confirm, useDraft } from './parts';
import { PanelFrame } from './SplitView';

export const contextDraftKey = (slug: string | null) => (slug === null ? 'context-new' : `context-edit:${slug}`);

/** Create a context, or edit and delete one. */
export function ContextPanel({ context, onClose, onCancel, onSaved, onDeleted, onArchived, onUndone }: {
  /** `null` to create one. */
  context: Context | null;
  /** Leaving by the close button: the screen asks first if something would be lost. */
  onClose: () => void;
  onCancel: () => void;
  onSaved: (saved: Context) => void;
  onDeleted: () => void;
  onArchived: () => void;
  /** A compaction was undone: the counts behind the panel changed. */
  onUndone: () => void;
}) {
  const { t } = useTranslation();
  const errMsg = useErrorMessage();
  const draftKey = contextDraftKey(context?.slug ?? null);
  const initial = {
    name: context?.name ?? '',
    slug: context?.slug ?? '',
    slugTouched: false,
    kind: context?.kind ?? 'project',
    description: context?.description ?? '',
    expiry: context?.expires_at ?? '',
  };
  const [form, update] = useDraft(draftKey, initial);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();
  const [toDelete, setToDelete] = useState<number | null>(null);
  const unchanged = context !== null && form.name === initial.name && form.kind === initial.kind && form.description === initial.description && form.expiry === initial.expiry;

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
      const saved = context
        ? await updateContext(context.slug, { name, kind: form.kind, description, ...expiryPatch(form.expiry, initial.expiry) })
        : await createContext({ slug: form.slug, name, kind: form.kind, description: description || undefined, ...newExpiry(form.expiry) });
      dropDraft(draftKey);
      onSaved(saved);
    });
  };
  const askDelete = () => void run(async () => setToDelete(await countContextMemories(context!.slug)));
  const doDelete = () => {
    const force = (toDelete ?? 0) > 0;
    setToDelete(null);
    void run(async () => {
      await deleteContext(context!.slug, force);
      dropDraft(draftKey);
      onDeleted();
    });
  };

  const doArchive = () =>
    void run(async () => {
      await archiveContext(context!.slug);
      dropDraft(draftKey);
      onArchived();
    }, t('archive.denied'));

  return (
    <PanelFrame
      title={context ? t('memory.contexts.editTitle') : t('memory.form.newContextTitle')}
      onClose={onClose}
      footer={
        <>
          <Button variant="secondary" disabled={busy} onClick={onCancel}>{t('memory.actions.cancel')}</Button>
          <Button variant="primary" type="submit" form="context-form" disabled={busy || unchanged || !form.name.trim() || !form.slug}>
            {busy ? t('memory.actions.saving') : context ? t('memory.actions.save') : t('memory.actions.create')}
          </Button>
        </>
      }
    >
      {!context && <p className="cb-muted">{t('memory.form.newContextDesc')}</p>}
      <form id="context-form" className="cb-form" onSubmit={submit}>
        <label className="cb-field">
          <span>{t('memory.form.name')}</span>
          <input
            data-autofocus={context ? undefined : true}
            required
            className="cb-input"
            value={form.name}
            onChange={(e) => update({ name: e.target.value, ...(context || form.slugTouched ? {} : { slug: slugify(e.target.value) }) })}
          />
        </label>
        <label className="cb-field">
          <span>{t('memory.form.slug')}</span>
          <input
            required
            readOnly={context !== null}
            pattern={context ? undefined : '[a-z0-9]+(-[a-z0-9]+)*'}
            maxLength={100}
            className="cb-input cb-mono"
            value={form.slug}
            onChange={(e) => update({ slug: e.target.value, slugTouched: true })}
          />
          <small>{context ? t('memory.contexts.slugFixed') : t('memory.form.slugHint')}</small>
        </label>
        <label className="cb-field">
          <span>{t('memory.form.kind')}</span>
          <select className="cb-input" value={form.kind} onChange={(e) => update({ kind: e.target.value })}>
            {/* The stored spelling takes the place of its standard one, so no type is listed twice. */}
            {[...new Set([...CONTEXT_KINDS.map((k) => (canonicalKind(form.kind) === k ? form.kind : k)), form.kind])].map((k) => (
              <option key={k} value={k}>{t(`memory.form.kinds.${canonicalKind(k)}`, { defaultValue: k })}</option>
            ))}
          </select>
        </label>
        <label className="cb-field">
          <span>{t('memory.form.description')}</span>
          <textarea rows={7} className="cb-input" value={form.description} onChange={(e) => update({ description: e.target.value })} />
        </label>
        <ExpiryField value={form.expiry} onChange={(expiry) => update({ expiry })} />
      </form>
      {error && <p role="alert" className="cb-error">{error}</p>}
      {context && (
        <div className="cb-danger-zone">
          <ArchiveButton
            title={t('memory.contexts.archiveTitle', { name: context.name })}
            description={t('memory.contexts.archiveDesc')}
            busy={busy}
            onConfirm={doArchive}
          />
          <button type="button" className="cb-outline cb-outline--danger" onClick={() => !busy && askDelete()}>
            <Trash2 size={15} aria-hidden /> {t('memory.contexts.deleteOpen')}
          </button>
        </div>
      )}
      {context && <Compactions slug={context.slug} onUndone={onUndone} />}
      <Confirm
        open={toDelete !== null}
        onOpenChange={(o) => !o && setToDelete(null)}
        title={t('memory.ctxManage.deleteTitle', { name: context?.name })}
        description={toDelete ? t('memory.ctxManage.deleteWith', { count: toDelete }) : t('memory.ctxManage.deleteEmpty')}
        confirmLabel={t('memory.ctxManage.delete')}
        cancelLabel={t('memory.actions.cancel')}
        isPending={busy}
        onConfirm={doDelete}
      />
    </PanelFrame>
  );
}
