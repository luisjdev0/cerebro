// A document in a tab of its own: what it says in a readable column and, at its side, its table of
// contents, details and history. It is edited in the same place.
import { useCallback, useEffect, useLayoutEffect, useRef, useState, type FormEvent } from 'react';
import { Archive, ArchiveRestore, Code, Eye, Pencil, Trash2 } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { Button } from 'tabdeck-ui';
import { ApiError } from '../lib/api';
import { docDraftKey, useDocTabs } from '../lib/docTabs';
import {
  archiveDocument,
  deleteDocument,
  getDocument,
  getVersion,
  getVersions,
  listCategories,
  parseDocParam,
  replaceDocument,
  unarchiveDocument,
  type Category,
  type Doc,
  type DocVersion,
  type DocVersionSummary,
} from '../lib/documents';
import { dropDraft, hasDraft } from '../lib/drafts';
import { activeHeading, startsWithTitle, tocEntries, type Heading } from '../lib/outline';
import { Credits } from './Credits';
import { useDateTime, useShortDate } from './dates';
import { useErrorMessage } from './formUi';
import { Skeleton } from './listParts';
import { Markdown } from './Markdown';
import { MarkdownEditor } from './MarkdownEditor';
import { CopyDownload } from './MarkdownView';
import { Badge, Confirm, Facts, useDraft } from './parts';
import { useSidePanel } from './SplitView';

type Problem = 'missing' | 'forbidden' | 'load';

const problemOf = (e: unknown): Problem =>
  e instanceof ApiError && e.status === 404 ? 'missing' : e instanceof ApiError && e.status === 403 ? 'forbidden' : 'load';

function EditForm({ formId, draftKey, doc, categories, error, onSubmit, onState }: {
  formId: string;
  draftKey: string;
  doc: Doc;
  categories: Category[];
  error?: string;
  onSubmit: (values: { title: string; content: string; category: string }) => void;
  onState: (canSave: boolean) => void;
}) {
  const { t } = useTranslation();
  const initial = { title: doc.title, content: doc.content, category: doc.category };
  const [form, update] = useDraft(draftKey, initial);
  const unchanged = form.title.trim() === doc.title && form.content === doc.content && form.category === doc.category;
  const canSave = !unchanged && !!form.title.trim() && !!form.content.trim();
  useEffect(() => onState(canSave), [canSave, onState]);

  return (
    <form
      id={formId}
      className="cb-form"
      onSubmit={(e: FormEvent) => {
        e.preventDefault();
        if (canSave) onSubmit({ ...form, title: form.title.trim() });
      }}
    >
      <label className="cb-field">
        <span>{t('docs.form.title')}</span>
        <input required className="cb-input" value={form.title} onChange={(e) => update({ title: e.target.value })} />
      </label>
      <label className="cb-field">
        <span>{t('docs.form.category')}</span>
        <select className="cb-input" value={form.category} onChange={(e) => update({ category: e.target.value })}>
          {[...new Set([doc.category, ...categories.map((c) => c.slug)])].map((slug) => (
            <option key={slug} value={slug}>{categories.find((c) => c.slug === slug)?.name ?? slug}</option>
          ))}
        </select>
      </label>
      <div className="cb-field">
        <span>{t('docs.form.content')}</span>
        <MarkdownEditor value={form.content} onChange={(content) => update({ content })} rows={22} filename={`${doc.slug}.md`} />
      </div>
      <p className="cb-muted">{t('docs.form.editNote')}</p>
      {error && <p role="alert" className="cb-error">{error}</p>}
    </form>
  );
}

export function DocumentTab({ docKey, active, tabId }: { docKey: string; active: boolean; tabId: string }) {
  const { t } = useTranslation();
  const day = useShortDate();
  const when = useDateTime();
  const errMsg = useErrorMessage();
  const { docs, update, close } = useDocTabs();
  const ref = docs[docKey]?.ref;
  const draftKey = docDraftKey(docKey);
  const formId = `${tabId}-edit`;

  const [doc, setDoc] = useState<Doc | null>(null);
  const [problem, setProblem] = useState<Problem | null>(null);
  const [redirected, setRedirected] = useState(false);
  const [versions, setVersions] = useState<DocVersionSummary[]>([]);
  const [shown, setShown] = useState<number | null>(null);
  const [opened, setOpened] = useState<DocVersion | null>(null);
  const [categories, setCategories] = useState<Category[]>([]);
  const [mode, setMode] = useState<'preview' | 'raw'>('preview');
  const [editing, setEditing] = useState(() => hasDraft(draftKey));
  const [canSave, setCanSave] = useState(false);
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState<string>();
  const [confirm, setConfirm] = useState<'archive' | 'delete' | null>(null);
  const [headings, setHeadings] = useState<Heading[]>([]);
  const [current, setCurrent] = useState(0);
  const scroller = useRef<HTMLDivElement>(null);
  const bar = useRef<HTMLDivElement>(null);
  const column = useRef<HTMLDivElement>(null);
  const side = useRef<HTMLElement>(null);
  const contents = useRef<HTMLElement>(null);
  const [root, setRoot] = useState<HTMLDivElement | null>(null);
  const attach = useCallback((node: HTMLDivElement | null) => {
    scroller.current = node;
    setRoot(node);
  }, []);
  const { overlay, width, resizer } = useSidePanel(root);
  const position = useRef(0);
  // A section picked in the table of contents stays marked until the person scrolls again.
  const picked = useRef(false);

  const load = (address: string) => {
    const target = parseDocParam(address);
    if (!target) return () => undefined;
    let cancelled = false;
    getDocument(target.category, target.slug).then(
      (d) => {
        if (cancelled) return;
        setDoc(d);
        setProblem(null);
        if (d.redirected_from) setRedirected(true);
        update(docKey, { ref: `${d.category}/${d.slug}`, title: d.title });
        getVersions(d.id).then((v) => !cancelled && setVersions(v), () => undefined); // history is a nice-to-have
      },
      (e) => {
        if (cancelled) return;
        const next = problemOf(e);
        // A passing failure does not take away what is already on screen.
        if (next === 'load' && doc) return;
        setDoc(null);
        setProblem(next);
        if (!docs[docKey]?.title) update(docKey, { title: target.slug });
      },
    );
    listCategories().then((c) => !cancelled && setCategories(c), () => undefined);
    return () => {
      cancelled = true;
    };
  };
  // Read again each time the tab is shown: it may have changed elsewhere. Never under an edit.
  useEffect(() => (active && ref && !(editing && doc) ? load(ref) : undefined), [ref, active]); // eslint-disable-line react-hooks/exhaustive-deps

  // The content of an old version is read when it is picked.
  useEffect(() => {
    if (shown === null || !doc) return;
    let cancelled = false;
    getVersion(doc.id, shown).then(
      (v) => !cancelled && setOpened(v),
      (e) => {
        if (cancelled) return;
        setShown(null);
        setActionError(errMsg(e));
      },
    );
    return () => {
      cancelled = true;
    };
  }, [doc?.id, shown]); // eslint-disable-line react-hooks/exhaustive-deps
  const shownVersion = shown !== null && opened?.version_number === shown ? opened : undefined;
  const content = shownVersion?.content ?? doc?.content ?? '';
  const toc = mode === 'preview' && !editing ? tocEntries(headings) : [];

  const spy = () => {
    const box = scroller.current;
    if (!box || picked.current) return;
    const line = box.getBoundingClientRect().top + (bar.current?.offsetHeight ?? 0) + 24;
    const tops = toc.map((h) => (column.current?.querySelector(`[id="${CSS.escape(h.id)}"]`)?.getBoundingClientRect().top ?? Infinity) - line);
    setCurrent(activeHeading(tops, box.scrollTop > 0 && box.scrollTop + box.clientHeight >= box.scrollHeight - 2));
  };
  const onScroll = () => {
    if (!active || !scroller.current) return;
    position.current = scroller.current.scrollTop;
    spy();
  };
  // A hidden tab loses its scroll position: put it back when it is shown.
  useLayoutEffect(() => {
    if (active && scroller.current) scroller.current.scrollTop = position.current;
  }, [active]);
  useEffect(spy, [headings, mode, editing]); // eslint-disable-line react-hooks/exhaustive-deps
  // Keeps the marked entry in sight in a long table of contents.
  useEffect(() => {
    const box = contents.current;
    const entry = box?.querySelector<HTMLElement>('[aria-current="location"]');
    if (!box || !entry || box.scrollHeight <= box.clientHeight) return;
    const above = entry.offsetTop - box.scrollTop;
    if (above < 0 || above > box.clientHeight - entry.offsetHeight) box.scrollTop = entry.offsetTop - box.clientHeight / 3;
  }, [current, active, overlay, toc.length]);

  const jump = (index: number) => {
    const target = column.current?.querySelector<HTMLElement>(`[id="${CSS.escape(toc[index]!.id)}"]`);
    if (!target) return;
    picked.current = true;
    setCurrent(index);
    target.style.scrollMarginTop = `${(bar.current?.offsetHeight ?? 0) + 12}px`;
    target.scrollIntoView({ behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth', block: 'start' });
  };
  const release = () => {
    picked.current = false;
  };

  const startEdit = () => {
    setShown(null);
    setActionError(undefined);
    setEditing(true);
    scroller.current?.scrollTo({ top: 0 });
  };
  const stopEdit = () => {
    dropDraft(draftKey);
    setActionError(undefined);
    setEditing(false);
  };

  const run = async (fn: () => Promise<void>) => {
    setBusy(true);
    setActionError(undefined);
    try {
      await fn();
    } catch (e) {
      setActionError(errMsg(e));
    } finally {
      setConfirm(null);
      setBusy(false);
    }
  };
  const save = (values: { title: string; content: string; category: string }) =>
    void run(async () => {
      const next = await replaceDocument(doc!.id, values);
      dropDraft(draftKey);
      setDoc(next);
      setEditing(false);
      setRedirected(false);
      update(docKey, { ref: `${next.category}/${next.slug}`, title: next.title });
      getVersions(next.id).then(setVersions, () => undefined);
    });
  const setStatus = (change: typeof archiveDocument) =>
    void run(async () => {
      const next = await change(doc!.id);
      setDoc((d) => d && { ...d, status: next.status, updated_at: next.updated_at });
    });
  const remove = () =>
    void run(async () => {
      await deleteDocument(doc!.id);
      close(docKey);
    });

  if (!doc) {
    return (
      <div className="cb-split cb-reader">
        <div className="cb-reader__notice">
          {problem ? (
            <>
              <h1>{t(`docs.detail.problem.${problem}`)}</h1>
              <p className="cb-muted">{ref}</p>
              <div className="cb-reader__actions">
                {problem === 'load' && <Button onClick={() => ref && load(ref)}>{t('docs.detail.retry')}</Button>}
                <Button onClick={() => close(docKey)}>{t('docs.detail.closeTab')}</Button>
              </div>
            </>
          ) : (
            <Skeleton rows={6} />
          )}
        </div>
      </div>
    );
  }

  const archived = doc.status === 'archived';
  const categoryName = categories.find((c) => c.slug === doc.category)?.name ?? doc.category;

  return (
    <div
      ref={attach}
      className="cb-split cb-reader"
      data-overlay={overlay || undefined}
      onScroll={onScroll}
      onWheel={release}
      onTouchStart={release}
      onPointerDown={(e) => !side.current?.contains(e.target as Node) && release()}
      onKeyDown={(e) => !side.current?.contains(e.target as Node) && release()}
    >
      <div className="cb-reader__body">
        <article className="cb-reader__main" aria-label={doc.title}>
          <div ref={bar} className="cb-readbar" data-editing={editing || undefined}>
            <Badge>{doc.category}</Badge>
            {archived && <span className="cb-pill" data-type="superseded">{t('docs.statuses.archived')}</span>}
            <span className="cb-muted">{editing ? t('docs.form.editTitle') : t('docs.detail.updatedOn', { date: day(doc.updated_at) })}</span>
            <div className="cb-readbar__end">
              {editing ? (
                <>
                  <Button disabled={busy} onClick={stopEdit}>{t('docs.actions.cancel')}</Button>
                  <Button variant="primary" type="submit" form={formId} disabled={busy || !canSave}>
                    {busy ? t('docs.actions.saving') : t('docs.actions.save')}
                  </Button>
                </>
              ) : (
                <>
                  <div className="cb-seg" role="group" aria-label={t('docs.detail.show')}>
                    {(['preview', 'raw'] as const).map((m) => (
                      <button key={m} type="button" aria-pressed={mode === m} onClick={() => setMode(m)}>
                        {m === 'preview' ? <Eye size={16} className="cb-segicon" aria-hidden /> : <Code size={16} className="cb-segicon" aria-hidden />}
                        <span className="cb-btnlabel">{t(`docs.form.${m}`)}</span>
                      </button>
                    ))}
                  </div>
                  <CopyDownload text={content} filename={shownVersion ? `${doc.slug}-v${shownVersion.version_number}.md` : `${doc.slug}.md`} />
                  {archived ? (
                    <Button disabled={busy} onClick={() => setStatus(unarchiveDocument)}>
                      <ArchiveRestore size={15} aria-hidden /> <span className="cb-btnlabel">{t('docs.actions.unarchive')}</span>
                    </Button>
                  ) : (
                    <>
                      <Button disabled={busy} onClick={() => setConfirm('archive')}>
                        <Archive size={15} aria-hidden /> <span className="cb-btnlabel">{t('docs.actions.archive')}</span>
                      </Button>
                      <Button variant="primary" onClick={startEdit}>
                        <Pencil size={15} aria-hidden /> <span className="cb-btnlabel">{t('docs.actions.edit')}</span>
                      </Button>
                    </>
                  )}
                </>
              )}
            </div>
          </div>

          <div ref={column} className="cb-column">
            {redirected && <p className="cb-note">{t('docs.detail.redirected')}</p>}
            {actionError && !editing && <p role="alert" className="cb-error">{actionError}</p>}
            {editing ? (
              <EditForm formId={formId} draftKey={draftKey} doc={doc} categories={categories} error={actionError} onSubmit={save} onState={setCanSave} />
            ) : (
              <>
                {shownVersion && (
                  <p className="cb-note" role="status">
                    <span>{t('docs.detail.viewingVersion', { n: shownVersion.version_number, date: when(shownVersion.created_at) })}</span>
                    <button type="button" className="cb-link" onClick={() => setShown(null)}>{t('docs.detail.backToCurrent')}</button>
                  </p>
                )}
                {mode === 'raw' ? (
                  <pre className="cb-raw">{content}</pre>
                ) : (
                  <>
                    {!startsWithTitle(content) && <h1 className="cb-doctitle">{shownVersion?.title ?? doc.title}</h1>}
                    <Markdown onHeadings={setHeadings}>{content}</Markdown>
                  </>
                )}
              </>
            )}
          </div>
          <Credits className="cb-credits" />
        </article>

        <aside ref={side} className="cb-docside" aria-label={t('docs.detail.about')} style={overlay ? undefined : { width }}>
          {resizer}
          <div className="cb-docside__scroll">
            {toc.length > 0 && (
              <section>
                <h3>{t('docs.detail.contents')}</h3>
                <nav ref={contents} className="cb-toc" aria-label={t('docs.detail.contents')}>
                  {toc.map((h, i) => (
                    <button
                      key={h.id}
                      type="button"
                      aria-current={i === current ? 'location' : undefined}
                      style={{ paddingInlineStart: 8 + 12 * (h.level - Math.min(...toc.map((x) => x.level))) }}
                      onClick={() => jump(i)}
                    >
                      {h.text}
                    </button>
                  ))}
                </nav>
              </section>
            )}
            <section>
              <h3>{t('docs.detail.details')}</h3>
              <Facts
                rows={[
                  [t('docs.category'), categoryName],
                  [t('docs.detail.slug'), <code>{doc.slug}</code>],
                  [t('docs.createdBy'), doc.created_by ?? '—'],
                  [t('docs.created'), when(doc.created_at)],
                  [t('docs.updated'), when(doc.updated_at)],
                ]}
              />
            </section>
            {!editing && (
              <>
                <section>
                  <h3>{t('docs.detail.versions')}</h3>
                  {versions.length === 0 ? (
                    <p className="cb-muted">{t('docs.detail.noVersions')}</p>
                  ) : (
                    <ul className="cb-versions">
                      {versions.map((v) => (
                        <li key={v.version_number}>
                          <button type="button" aria-pressed={shown === v.version_number} onClick={() => setShown(shown === v.version_number ? null : v.version_number)}>
                            <span>{t('docs.detail.version', { n: v.version_number })} · {when(v.created_at)}</span>
                            <small>{v.title} · {v.category}</small>
                          </button>
                        </li>
                      ))}
                    </ul>
                  )}
                </section>
                <section>
                  <button type="button" className="cb-outline cb-outline--danger" disabled={busy} onClick={() => setConfirm('delete')}>
                    <Trash2 size={15} aria-hidden /> {t('docs.actions.delete')}
                  </button>
                </section>
              </>
            )}
          </div>
        </aside>
      </div>

      <Confirm
        open={confirm !== null}
        onOpenChange={(o) => !o && setConfirm(null)}
        title={confirm === 'delete' ? t('docs.deleteTitle') : t('docs.archiveTitle')}
        description={confirm === 'delete' ? t('docs.deleteDesc') : t('docs.archiveDesc')}
        confirmLabel={confirm === 'delete' ? t('docs.actions.delete') : t('docs.actions.archive')}
        cancelLabel={t('docs.actions.cancel')}
        isPending={busy}
        onConfirm={() => (confirm === 'delete' ? remove() : setStatus(archiveDocument))}
      />
    </div>
  );
}
