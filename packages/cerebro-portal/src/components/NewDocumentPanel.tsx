import { useEffect, useRef, useState, useSyncExternalStore, type FormEvent } from 'react';
import { Maximize2, Plus, X } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { Button } from 'tabdeck-ui';
import { createDocument, type Category, type Doc } from '../lib/documents';
import { dropDraft, getDraft, saveDraft } from '../lib/drafts';
import { importItems, readFiles, type ImportOutcome, type ReadResult } from '../lib/importDocs';
import { slugify } from '../lib/memories';
import { FileDrop } from './FileDrop';
import { useErrorMessage } from './formUi';
import { MarkdownEditor } from './MarkdownEditor';
import { PanelFrame } from './SplitView';

export const NEW_DOC = 'doc-new';

export const emptyDocument = {
  category: '',
  title: '',
  slug: '',
  content: '',
  files: [] as File[],
  batch: null as ReadResult | null,
  ignored: [] as string[],
  existing: 'skip' as 'skip' | 'update',
};

// An import goes on when its tab is left: its progress and result live outside the panel.
type Job = { progress: [number, number] | null; results: ImportOutcome[] | null };
const IDLE: Job = { progress: null, results: null };
let job = IDLE;
const listeners = new Set<() => void>();
const setJob = (next: Job) => {
  job = next;
  listeners.forEach((notify) => notify());
};
const subscribe = (notify: () => void) => (listeners.add(notify), () => void listeners.delete(notify));
/** Forgets the result of a finished import. */
export const clearImport = () => {
  if (!job.progress) setJob(IDLE);
};

/** Side panel to create a document: write it, or drop one or several .md/.txt files to import. */
export function NewDocumentPanel({ categories, defaultCategory, onClose, onCancel, onCreated, onImported, onNewCategory, onExpand, page }: {
  categories: Category[];
  defaultCategory?: string;
  /** Leaving by the close button: the screen asks first if something would be lost. */
  onClose: () => void;
  onCancel: () => void;
  onCreated: (d: Doc) => void;
  onImported: () => void;
  onNewCategory: () => void;
  /** In the side panel: go on writing in a tab of its own. What was typed goes along. */
  onExpand?: () => void;
  /** Drawn as a whole tab instead of a side panel. */
  page?: boolean;
}) {
  const { t } = useTranslation();
  const errMsg = useErrorMessage();
  const [form, setForm] = useState(() => getDraft<typeof emptyDocument>(NEW_DOC) ?? emptyDocument);
  const [creating, setCreating] = useState(false);
  const [error, setError] = useState<string>();
  const { progress, results } = useSyncExternalStore(subscribe, () => job);
  const busy = creating || progress !== null;
  const mounted = useRef(true);
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);
  const { title, slug, content, files, batch, ignored, existing } = form;
  const category = form.category || defaultCategory || '';
  // Hidden categories are not offered, unless one is already chosen.
  const options = categories.filter((c) => !c.hidden || c.slug === category);

  const update = (patch: Partial<typeof emptyDocument>) =>
    setForm((current) => {
      const next = { ...current, ...patch };
      saveDraft(NEW_DOC, next, emptyDocument);
      return next;
    });
  const discardFiles = () => {
    setError(undefined);
    update({ title: '', slug: '', content: '', files: [], batch: null, ignored: [] });
  };

  // Every drop adds to what was already chosen; the form or the batch list is derived from all of it.
  const apply = async (all: File[]) => {
    clearImport();
    setError(undefined);
    if (all.length === 0) return update({ files: [], batch: null, ignored: [] });
    const r = await readFiles(all);
    const read = { files: all, ignored: r.ignored };
    if (r.items.length === 0) {
      update({ ...read, batch: null });
      setError(t('docs.import.nothing'));
    } else if (r.items.length === 1) {
      const [it] = r.items; // a single document: fill the form so it can be reviewed before creating
      update({ ...read, batch: null, title: it!.title, slug: it!.slug, content: it!.content });
    } else {
      update({ ...read, batch: r });
    }
  };
  const addFiles = (added: File[]) => {
    const same = (a: File, b: File) => a.name === b.name && a.size === b.size && a.lastModified === b.lastModified;
    void apply([...files, ...added.filter((n) => !files.some((f) => same(f, n)))]);
  };

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setError(undefined);
    if (batch) {
      setJob({ progress: [0, batch.items.length], results: null });
      const out = await importItems(batch.items, category, existing, errMsg, (d, n) => setJob({ progress: [d, n], results: null }));
      dropDraft(NEW_DOC);
      if (mounted.current) setForm({ ...emptyDocument, category: form.category });
      setJob({ progress: null, results: out });
      if (out.some((o) => o.status === 'created' || o.status === 'updated')) onImported();
      return;
    }
    setCreating(true);
    try {
      const d = await createDocument({ title: title.trim(), content, category, slug: slug.trim() || undefined });
      dropDraft(NEW_DOC);
      if (mounted.current) onCreated(d);
    } catch (err) {
      setError(errMsg(err));
    } finally {
      setCreating(false);
    }
  };

  const count = (st: ImportOutcome['status']) => results?.filter((o) => o.status === st).length ?? 0;
  const failed = results?.filter((o) => o.status === 'failed') ?? [];
  const canSubmit = batch ? batch.items.length > 0 : !!title.trim() && !!content.trim();

  const actions = (
    <>
      <Button variant="secondary" disabled={busy} onClick={onCancel}>{results ? t('docs.import.close') : t('docs.actions.cancel')}</Button>
      {!results && (
        <Button variant="primary" type="submit" form="new-doc-form" disabled={busy || !category || !canSubmit}>
          {busy ? t('docs.actions.creating') : batch ? t('docs.import.importN', { count: batch.items.length }) : t('docs.actions.create')}
        </Button>
      )}
    </>
  );
  const body = (
    <>
      <p className="cb-muted">{t('docs.form.newDesc')}</p>
      <form id="new-doc-form" className="cb-form" onSubmit={(e) => void submit(e)}>
        <FileDrop onFiles={addFiles} disabled={busy} />
        {ignored.length > 0 && (
          <p className="cb-muted">{t('docs.import.ignored', { count: ignored.length })}: {ignored.slice(0, 5).join(', ')}{ignored.length > 5 ? '…' : ''}</p>
        )}
        <label className="cb-field">
          <span>{t('docs.form.category')}</span>
          <select required className="cb-input" value={category} onChange={(e) => update({ category: e.target.value })}>
            <option value="" disabled>{options.length ? t('docs.form.chooseCategory') : t('docs.form.noCategories')}</option>
            {options.map((c) => (
              <option key={c.slug} value={c.slug}>{c.name}</option>
            ))}
          </select>
        </label>
        <button type="button" className="cb-link cb-link--tight" disabled={busy} onClick={onNewCategory}>
          <Plus size={13} aria-hidden /> {t('docs.actions.newCategory')}
        </button>

        {batch ? (
          <section className="cb-form">
            <div className="cb-row">
              <h3>{t('docs.import.toImport', { count: batch.items.length })}</h3>
              <button type="button" disabled={busy} onClick={discardFiles} className="cb-link">{t('docs.import.discard')}</button>
            </div>
            <label className="cb-field">
              <span>{t('docs.import.existing')}</span>
              <select className="cb-input" value={existing} onChange={(e) => update({ existing: e.target.value as 'skip' | 'update' })}>
                <option value="skip">{t('docs.import.skip')}</option>
                <option value="update">{t('docs.import.update')}</option>
              </select>
            </label>
            <ul className="cb-batch">
              {batch.items.map((i) => (
                <li key={i.slug}>
                  <span>{i.title}</span>
                  <code>{i.slug}</code>
                  <button
                    type="button"
                    className="cb-icon"
                    disabled={busy}
                    title={t('docs.import.remove')}
                    aria-label={t('docs.import.remove')}
                    onClick={() => void apply(files.filter((f) => f !== i.source))}
                  >
                    <X size={14} aria-hidden />
                  </button>
                </li>
              ))}
            </ul>
            {progress && <p role="status" className="cb-muted">{t('docs.import.progress', { done: progress[0], total: progress[1] })}</p>}
          </section>
        ) : results ? (
          <section className="cb-note cb-note--stack" role="status">
            <b>{t('docs.import.done')}</b>
            <span>{t('docs.import.summary', { created: count('created'), updated: count('updated'), skipped: count('skipped'), failed: failed.length })}</span>
            {failed.map((o) => (
              <span key={o.item.slug} className="cb-error">{o.item.path}: {o.error}</span>
            ))}
          </section>
        ) : (
          <>
            <label className="cb-field">
              <span>{t('docs.form.title')}</span>
              <input data-autofocus required className="cb-input" value={title} onChange={(e) => update({ title: e.target.value })} />
            </label>
            <label className="cb-field">
              <span>{t('docs.form.slug')}</span>
              <input className="cb-input cb-mono" pattern="[a-z0-9]+(-[a-z0-9]+)*" value={slug} onChange={(e) => update({ slug: e.target.value })} />
              <small>{t('docs.form.slugHint')}</small>
            </label>
            <div className="cb-field">
              <div className="cb-row">
                <span>{t('docs.form.content')}</span>
                {onExpand && (
                  <button
                    type="button"
                    className="cb-link"
                    onClick={() => {
                      // The category on screen goes too, even if it was only the default.
                      update({ category });
                      onExpand();
                    }}
                  >
                    <Maximize2 size={13} aria-hidden /> {t('docs.form.openInTab')}
                  </button>
                )}
              </div>
              <MarkdownEditor value={content} onChange={(value) => update({ content: value })} rows={page ? 28 : 12} filename={`${slug.trim() || slugify(title) || 'documento'}.md`} />
            </div>
          </>
        )}
        {error && <p role="alert" className="cb-error">{error}</p>}
      </form>
    </>
  );

  if (page) {
    return (
      <div className="cb-newdoc">
        <div className="cb-newdoc__page">
          <header className="cb-head">
            <h1 tabIndex={-1}>{t('docs.form.newTitle')}</h1>
            <div className="cb-head__end">{actions}</div>
          </header>
          {body}
        </div>
      </div>
    );
  }
  return (
    <PanelFrame title={t('docs.form.newTitle')} onClose={() => !busy && onClose()} footer={actions}>
      {body}
    </PanelFrame>
  );
}
