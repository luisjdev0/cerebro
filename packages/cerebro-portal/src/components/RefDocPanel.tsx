import { useState, type FormEvent } from 'react';
import { EyeOff } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { Button } from 'tabdeck-ui';
import { ApiError } from '../lib/api';
import { createCategory, createDocument, type Doc } from '../lib/documents';
import { dropDraft } from '../lib/drafts';
import { readFiles } from '../lib/importDocs';
import { FileDrop } from './FileDrop';
import { useErrorMessage } from './formUi';
import { MarkdownEditor } from './MarkdownEditor';
import { useDraft } from './parts';
import { PanelFrame } from './SplitView';

export type MissingRef = { category: string; slug: string };

export const refDocDraftKey = (ref: MissingRef) => `ref-doc:${ref.category}/${ref.slug}`;

const humanize = (slug: string) => slug.replace(/[-_]+/g, ' ').replace(/^\w/, (c) => c.toUpperCase());

/**
 * Creates the document a flow points at (`cerebro-docs://category/slug`). Those categories are
 * hidden from the Documents screen on purpose, so this is the place to upload them: the target is
 * fixed by the reference, and a missing category is created hidden on the way. Mount with a key.
 */
export function RefDocPanel({ target, onClose, onCancel, onCreated }: { target: MissingRef; onClose: () => void; onCancel: () => void; onCreated: (d: Doc) => void }) {
  const { t } = useTranslation();
  const errMsg = useErrorMessage();
  const [form, update] = useDraft(refDocDraftKey(target), { title: humanize(target.slug), content: '' });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();

  const take = async (files: File[]) => {
    setError(undefined);
    if (files.length > 1) return setError(t('flows.refDoc.one'));
    const r = await readFiles(files);
    if (r.items.length === 0) return setError(t('docs.import.nothing'));
    update({ title: r.items[0]!.title, content: r.items[0]!.content });
  };

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(undefined);
    const doc = { title: form.title.trim(), content: form.content, category: target.category, slug: target.slug };
    try {
      let d: Doc;
      try {
        d = await createDocument(doc);
      } catch (err) {
        if (!(err instanceof ApiError) || err.status !== 404) throw err;
        await createCategory({ slug: target.category, name: humanize(target.category), hidden: true });
        d = await createDocument(doc);
      }
      dropDraft(refDocDraftKey(target));
      onCreated(d);
    } catch (err) {
      setError(errMsg(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <PanelFrame
      title={t('flows.refDoc.title')}
      onClose={onClose}
      footer={
        <>
          <Button variant="secondary" disabled={busy} onClick={onCancel}>{t('docs.actions.cancel')}</Button>
          <Button variant="primary" type="submit" form="ref-doc-form" disabled={busy || !form.title.trim() || !form.content.trim()}>
            {busy ? t('docs.actions.creating') : t('docs.actions.create')}
          </Button>
        </>
      }
    >
      <p className="cb-muted">{t('flows.refDoc.desc')}</p>
      <p className="cb-note cb-mono">
        <EyeOff size={14} aria-hidden /> {`cerebro-docs://${target.category}/${target.slug}`}
      </p>
      <form id="ref-doc-form" className="cb-form" onSubmit={(e) => void submit(e)}>
        <FileDrop multiple={false} disabled={busy} onFiles={(f) => void take(f)} title={t('flows.refDoc.drop')} hint={t('flows.refDoc.dropHint')} />
        <label className="cb-field">
          <span>{t('docs.form.title')}</span>
          <input data-autofocus required className="cb-input" value={form.title} onChange={(e) => update({ title: e.target.value })} />
        </label>
        <div className="cb-field">
          <span>{t('docs.form.content')}</span>
          <MarkdownEditor value={form.content} onChange={(content) => update({ content })} filename={`${target.slug}.md`} />
        </div>
        {error && <p role="alert" className="cb-error">{error}</p>}
      </form>
    </PanelFrame>
  );
}
