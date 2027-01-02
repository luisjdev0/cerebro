import { useState, type FormEvent } from 'react';
import { useTranslation } from 'react-i18next';
import { Button } from 'tabdeck-ui';
import { createMemory, MEMORY_TYPES, type Context, type Memory, type MemoryType } from '../lib/memories';
import { dropDraft } from '../lib/drafts';
import { newExpiry } from '../lib/expiry';
import { ExpiryField } from './ExpiryField';
import { useErrorMessage } from './formUi';
import { useDraft } from './parts';
import { PanelFrame } from './SplitView';

export const NEW_MEMORY = 'memory-new';
export const emptyMemory = { context: '', type: 'semantic' as MemoryType, title: '', content: '', importance: 0.5, occurredAt: '', expiry: '' };

/** The form to create a memory. */
export function NewMemoryPanel({ contexts, defaultContext, onClose, onCancel, onCreated, onNewContext }: {
  contexts: Context[];
  defaultContext?: string;
  onClose: () => void;
  onCancel: () => void;
  onCreated: (m: Memory) => void;
  onNewContext: () => void;
}) {
  const { t } = useTranslation();
  const errMsg = useErrorMessage();
  const [form, update] = useDraft(NEW_MEMORY, emptyMemory);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();
  const ctx = form.context || defaultContext || '';

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(undefined);
    try {
      const m = await createMemory({
        content: form.content.trim(),
        context: ctx,
        type: form.type,
        title: form.title.trim() || undefined,
        importance: form.importance,
        occurred_at: form.occurredAt ? new Date(form.occurredAt).toISOString() : undefined,
        ...newExpiry(form.expiry),
      });
      dropDraft(NEW_MEMORY);
      onCreated(m);
    } catch (err) {
      setError(errMsg(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <PanelFrame
      title={t('memory.form.newMemoryTitle')}
      onClose={onClose}
      footer={
        <>
          <Button variant="secondary" onClick={onCancel} disabled={busy}>{t('memory.actions.cancel')}</Button>
          <Button variant="primary" type="submit" form="new-memory-form" disabled={busy || !ctx || !form.content.trim()}>
            {busy ? t('memory.actions.creating') : t('memory.actions.create')}
          </Button>
        </>
      }
    >
      <p className="cb-muted">{t('memory.form.newMemoryDesc')}</p>
      <form id="new-memory-form" className="cb-form" onSubmit={(e) => void submit(e)}>
        <label className="cb-field">
          <span>{t('memory.context')}</span>
          <select required className="cb-input" value={ctx} onChange={(e) => update({ context: e.target.value })}>
            <option value="" disabled>{contexts.length ? t('memory.form.chooseContext') : t('memory.form.noContexts')}</option>
            {contexts.map((c) => (
              <option key={c.slug} value={c.slug}>{c.name}</option>
            ))}
          </select>
        </label>
        <button type="button" className="cb-link cb-link--tight" onClick={onNewContext}>+ {t('memory.actions.newContext')}</button>
        <label className="cb-field">
          <span>{t('memory.type')}</span>
          <select className="cb-input" value={form.type} onChange={(e) => update({ type: e.target.value as MemoryType })}>
            {MEMORY_TYPES.map((x) => (
              <option key={x} value={x}>{t(`memory.types.${x}`)}</option>
            ))}
          </select>
        </label>
        <label className="cb-field">
          <span>{t('memory.form.content')}</span>
          <textarea data-autofocus required rows={8} className="cb-input" value={form.content} onChange={(e) => update({ content: e.target.value })} />
        </label>
        <label className="cb-field">
          <span>{t('memory.form.title')}</span>
          <input className="cb-input" value={form.title} onChange={(e) => update({ title: e.target.value })} />
          <small>{t('memory.form.titleHint')}</small>
        </label>
        <ExpiryField value={form.expiry} onChange={(expiry) => update({ expiry })} />
        <label className="cb-field">
          <span>{`${t('memory.form.importance')}: ${form.importance.toFixed(2)}`}</span>
          <input type="range" min={0} max={1} step={0.05} value={form.importance} onChange={(e) => update({ importance: Number(e.target.value) })} />
        </label>
        {(form.type === 'episodic' || form.type === 'decision') && (
          <label className="cb-field">
            <span>{t('memory.form.occurredAt')}</span>
            <input type="date" className="cb-input" value={form.occurredAt} onChange={(e) => update({ occurredAt: e.target.value })} />
            <small>{t('memory.form.occurredAtHint')}</small>
          </label>
        )}
      </form>
      {error && <p role="alert" className="cb-error">{error}</p>}
    </PanelFrame>
  );
}
