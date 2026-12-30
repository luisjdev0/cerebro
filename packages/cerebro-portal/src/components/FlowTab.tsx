// A flow in a tab of its own: what it is and its diagram or YAML in the middle and, at its side, its
// steps, details, related documents and history. It is edited in the same place.
import { useCallback, useEffect, useLayoutEffect, useRef, useState, type FormEvent } from 'react';
import { useNavigate } from 'react-router-dom';
import { Archive, ArchiveRestore, ArrowRight, Code, Pencil, Plus, Trash2, Workflow } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { Button } from 'tabdeck-ui';
import { ApiError } from '../lib/api';
import { docDraftKey, useDocTabs } from '../lib/docTabs';
import { docUrl, getDocument } from '../lib/documents';
import { dropDraft, hasDraft } from '../lib/drafts';
import {
  archiveFlow,
  browseRuns,
  deleteFlow,
  getFlow,
  getFlowReferences,
  getFlowVersion,
  getFlowVersions,
  parseDocRef,
  runsOfFlowUrl,
  unarchiveFlow,
  updateFlow,
  yamlSteps,
  type Flow,
  type FlowReference,
  type FlowVersion,
  type FlowVersionSummary,
  type YamlStep,
} from '../lib/flows';
import { Credits } from './Credits';
import { useDateTime, useShortDate } from './dates';
import { FlowDiagram, type DiagramFocus } from './FlowDiagram';
import { FlowCode } from './flowParts';
import { useErrorMessage } from './formUi';
import { Skeleton } from './listParts';
import { CopyDownload } from './MarkdownView';
import { Badge, Confirm, Facts, useDiscardGuard, useDraft } from './parts';
import { RefDocPanel, refDocDraftKey, type MissingRef } from './RefDocPanel';
import { useSidePanel } from './SplitView';
import { ValidateRow } from './ValidateRow';
import { YamlFileDrop } from './YamlFileDrop';

type Problem = 'missing' | 'forbidden' | 'load';

const problemOf = (e: unknown): Problem =>
  e instanceof ApiError && e.status === 404 ? 'missing' : e instanceof ApiError && e.status === 403 ? 'forbidden' : 'load';

type ResolvedRef = FlowReference & { doc: MissingRef | null; title: string | null; found: boolean };

/** Cerebro documents the flow points at (metadata references and delegate prompts), resolved to their titles. */
function RelatedDocuments({ code, reloadKey, onUpload }: { code: string; reloadKey: string; onUpload: (ref: MissingRef) => void }) {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const [items, setItems] = useState<ResolvedRef[] | null>(null);
  useEffect(() => {
    let cancelled = false;
    getFlowReferences(code)
      .then((refs) =>
        Promise.all(
          refs.map(async (r): Promise<ResolvedRef> => {
            const doc = parseDocRef(r.ref);
            if (!doc) return { ...r, doc: null, title: null, found: false };
            try {
              const d = await getDocument(doc.category, doc.slug);
              return { ...r, doc: { category: d.category, slug: d.slug }, title: d.title, found: true };
            } catch {
              return { ...r, doc, title: null, found: false };
            }
          }),
        ),
      )
      .then((r) => !cancelled && setItems(r), () => !cancelled && setItems([]));
    return () => {
      cancelled = true;
    };
  }, [code, reloadKey]);

  if (items === null) return <Skeleton rows={2} />;
  if (items.length === 0) return <p className="cb-muted">{t('flows.detail.noRelated')}</p>;
  return (
    <ul className="cb-related">
      {items.map((r, i) => (
        <li key={`${r.ref}-${i}`}>
          <button
            type="button"
            disabled={!r.found}
            onClick={() => r.doc && navigate(docUrl(r.doc.category, r.doc.slug), { state: { docTitle: r.title } })}
          >
            <span>{r.title ?? r.ref}</span>
            <small className="cb-mono">{r.doc ? `${r.doc.category}/${r.doc.slug}` : r.ref}</small>
            <small>
              {r.kind === 'prompt' ? t('flows.detail.refPrompt', { step: r.step_id }) : t('flows.detail.refMeta')}
              {!r.found && ` · ${t('flows.detail.refMissing')}`}
            </small>
          </button>
          {!r.found && r.doc && (
            <button type="button" className="cb-link" onClick={() => r.doc && onUpload(r.doc)}>
              <Plus size={14} aria-hidden /> {t('flows.refDoc.upload')}
            </button>
          )}
        </li>
      ))}
    </ul>
  );
}

function EditForm({ formId, draftKey, flow, error, onSubmit, onState }: {
  formId: string;
  draftKey: string;
  flow: Flow;
  error?: string;
  onSubmit: (yaml: string) => void;
  onState: (canSave: boolean) => void;
}) {
  const { t } = useTranslation();
  const [form, update] = useDraft(draftKey, { yaml: flow.yaml_content });
  const canSave = !!form.yaml.trim() && form.yaml !== flow.yaml_content;
  useEffect(() => onState(canSave), [canSave, onState]);

  return (
    <form
      id={formId}
      className="cb-form"
      onSubmit={(e: FormEvent) => {
        e.preventDefault();
        if (canSave) onSubmit(form.yaml);
      }}
    >
      <YamlFileDrop onText={(yaml) => update({ yaml })} />
      <label className="cb-field">
        <span>{t('flows.form.yaml')}</span>
        <textarea rows={28} spellCheck={false} className="cb-input cb-yamlbox" value={form.yaml} onChange={(e) => update({ yaml: e.target.value })} />
        <small>{t('flows.form.editNote')}</small>
      </label>
      <ValidateRow yaml={form.yaml} />
      {error && <p role="alert" className="cb-error">{error}</p>}
    </form>
  );
}

export function FlowTab({ docKey, active, tabId }: { docKey: string; active: boolean; tabId: string }) {
  const { t } = useTranslation();
  const day = useShortDate();
  const when = useDateTime();
  const navigate = useNavigate();
  const errMsg = useErrorMessage();
  const { docs, update, close } = useDocTabs();
  const code = docs[docKey]?.ref;
  const draftKey = docDraftKey(docKey);
  const formId = `${tabId}-edit`;

  const [flow, setFlow] = useState<Flow | null>(null);
  const [problem, setProblem] = useState<Problem | null>(null);
  const [versions, setVersions] = useState<FlowVersionSummary[]>([]);
  const [shown, setShown] = useState<number | null>(null);
  const [opened, setOpened] = useState<FlowVersion | null>(null);
  const [runs, setRuns] = useState<number | null>(null);
  const [mode, setMode] = useState<'diagram' | 'yaml'>('diagram');
  const [editing, setEditing] = useState(() => hasDraft(draftKey));
  const [canSave, setCanSave] = useState(false);
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState<string>();
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [confirmArchive, setConfirmArchive] = useState(false);
  const [upload, setUpload] = useState<MissingRef | null>(null);
  const [refsKey, setRefsKey] = useState(0);
  const [picked, setPicked] = useState<{ step: YamlStep; n: number } | null>(null);
  const { guard, dialog } = useDiscardGuard();
  const scroller = useRef<HTMLDivElement | null>(null);
  const side = useRef<HTMLElement>(null);
  const source = useRef<HTMLPreElement>(null);
  const [root, setRoot] = useState<HTMLDivElement | null>(null);
  const attach = useCallback((node: HTMLDivElement | null) => {
    scroller.current = node;
    setRoot(node);
  }, []);
  const { overlay, width, resizer } = useSidePanel(root);
  const position = useRef(0);

  const load = (address: string) => {
    let cancelled = false;
    getFlow(address).then(
      (f) => {
        if (cancelled) return;
        setFlow(f);
        setProblem(null);
        update(docKey, { ref: f.code, title: f.name });
        // History and the number of runs are nice to have.
        getFlowVersions(f.code).then((v) => !cancelled && setVersions(v), () => undefined);
        browseRuns({ status: 'all', flow: f.code, sort: 'started_at', order: 'desc', limit: 1, offset: 0 }).then(
          (r) => !cancelled && setRuns(r.total),
          () => undefined,
        );
      },
      (e) => {
        if (cancelled) return;
        const next = problemOf(e);
        // A passing failure does not take away what is already on screen.
        if (next === 'load' && flow) return;
        setFlow(null);
        setProblem(next);
        if (!docs[docKey]?.title) update(docKey, { title: address });
      },
    );
    return () => {
      cancelled = true;
    };
  };
  // Read again each time the tab is shown: it may have changed elsewhere. Never under an edit.
  useEffect(() => (active && code && !(editing && flow) ? load(code) : undefined), [code, active]); // eslint-disable-line react-hooks/exhaustive-deps

  // A hidden tab loses its scroll position: put it back when it is shown.
  useLayoutEffect(() => {
    if (active && scroller.current) scroller.current.scrollTop = position.current;
  }, [active]);

  // The YAML of an old version is read when it is picked.
  useEffect(() => {
    if (shown === null || !flow) return;
    let cancelled = false;
    getFlowVersion(flow.code, shown).then(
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
  }, [flow?.code, shown]); // eslint-disable-line react-hooks/exhaustive-deps
  const shownVersion = shown !== null && opened?.version_number === shown ? opened : undefined;
  const yaml = shownVersion?.yaml_content ?? flow?.yaml_content ?? '';
  const steps = yamlSteps(yaml);

  // In the YAML, the picked step is scrolled into sight; the diagram follows `focus` by itself.
  useEffect(() => {
    if (mode === 'yaml' && picked) source.current?.children[picked.step.line]?.scrollIntoView({ block: 'center' });
  }, [picked, mode]);
  const focus: DiagramFocus | null = picked && { step: picked.step.id, n: picked.n };
  const pick = (step: YamlStep) => setPicked((p) => ({ step, n: (p?.n ?? 0) + 1 }));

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
      setConfirmDelete(false);
      setBusy(false);
    }
  };
  const save = (next: string) =>
    void run(async () => {
      const saved = await updateFlow(flow!.code, next);
      dropDraft(draftKey);
      setFlow(saved);
      setEditing(false);
      setPicked(null);
      update(docKey, { ref: saved.code, title: saved.name });
      getFlowVersions(saved.code).then(setVersions, () => undefined);
    });
  const remove = () =>
    void run(async () => {
      await deleteFlow(flow!.code);
      close(docKey);
    });
  const setStatus = (change: typeof archiveFlow) =>
    void run(async () => {
      try {
        const next = await change(flow!.code);
        setFlow((f) => f && { ...f, status: next.status, updated_at: next.updated_at });
      } catch (e) {
        if (!(e instanceof ApiError && e.status === 403)) throw e;
        setActionError(t('archive.denied'));
      } finally {
        setConfirmArchive(false);
      }
    });
  const closeUpload = () => upload && guard(refDocDraftKey(upload), () => setUpload(null));

  if (!flow) {
    return (
      <div className="cb-split cb-reader">
        <div className="cb-reader__notice">
          {problem ? (
            <>
              <h1>{t(`flows.detail.problem.${problem}`)}</h1>
              <p className="cb-muted">{code}</p>
              <div className="cb-reader__actions">
                {problem === 'load' && <Button onClick={() => code && load(code)}>{t('docs.detail.retry')}</Button>}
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

  const archived = flow.status === 'archived';

  return (
    <div ref={attach} className="cb-split cb-reader" data-overlay={overlay || undefined} onScroll={() => active && scroller.current && (position.current = scroller.current.scrollTop)}>
      <div className="cb-reader__body">
        <article className="cb-reader__main" aria-label={flow.name}>
          <div className="cb-readbar" data-editing={editing || undefined}>
            <FlowCode code={flow.code} />
            <Badge>{flow.category}</Badge>
            {archived && <span className="cb-pill" data-type="superseded">{t('docs.statuses.archived')}</span>}
            <span className="cb-muted">{editing ? t('flows.form.editTitle') : `v${flow.current_version} · ${t('docs.detail.updatedOn', { date: day(flow.updated_at) })}`}</span>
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
                    <button type="button" aria-pressed={mode === 'diagram'} onClick={() => setMode('diagram')}><Workflow size={16} className="cb-segicon" aria-hidden /> <span className="cb-btnlabel">{t('flows.detail.diagram')}</span></button>
                    <button type="button" aria-pressed={mode === 'yaml'} onClick={() => setMode('yaml')}><Code size={16} className="cb-segicon" aria-hidden /> <span className="cb-btnlabel">YAML</span></button>
                  </div>
                  {mode === 'yaml' && (
                    <CopyDownload
                      text={yaml}
                      filename={shownVersion ? `${flow.code}-v${shownVersion.version_number}.yaml` : `${flow.code}.yaml`}
                      downloadLabel={t('flows.form.download')}
                      mime="text/yaml;charset=utf-8"
                    />
                  )}
                  {archived ? (
                    <Button disabled={busy} onClick={() => setStatus(unarchiveFlow)}>
                      <ArchiveRestore size={15} aria-hidden /> <span className="cb-btnlabel">{t('docs.actions.unarchive')}</span>
                    </Button>
                  ) : (
                    <>
                      <Button disabled={busy} onClick={() => setConfirmArchive(true)}>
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

          <div className="cb-flowbody">
            {actionError && !editing && <p role="alert" className="cb-error">{actionError}</p>}
            {editing ? (
              <EditForm formId={formId} draftKey={draftKey} flow={flow} error={actionError} onSubmit={save} onState={setCanSave} />
            ) : (
              <>
                {shownVersion && (
                  <p className="cb-note" role="status">
                    <span>{t('docs.detail.viewingVersion', { n: shownVersion.version_number, date: when(shownVersion.created_at) })}</span>
                    <button type="button" className="cb-link" onClick={() => setShown(null)}>{t('docs.detail.backToCurrent')}</button>
                  </p>
                )}
                <div className="cb-flowhead">
                  <h1>{flow.name}</h1>
                  {flow.description && <p>{flow.description}</p>}
                </div>
                {mode === 'yaml' ? (
                  <pre ref={source} className="cb-raw cb-source">
                    {yaml.split('\n').map((line, i) => (
                      <span key={i} data-picked={picked?.step.line === i || undefined}>{`${line}\n`}</span>
                    ))}
                  </pre>
                ) : (
                  // Drawn again when there is a new version of the definition.
                  <FlowDiagram key={shownVersion ? `v${shownVersion.version_number}` : `current-${flow.current_version}`} code={flow.code} version={shownVersion?.version_number} focus={focus} />
                )}
              </>
            )}
          </div>
          <Credits className="cb-credits" />
        </article>

        <aside ref={side} className="cb-docside" aria-label={t('flows.detail.about')} style={overlay ? undefined : { width }} onKeyDown={(e) => e.key === 'Escape' && !e.defaultPrevented && closeUpload()}>
          {resizer}
          {upload ? (
            <RefDocPanel
              key={refDocDraftKey(upload)}
              target={upload}
              onClose={closeUpload}
              onCancel={() => {
                dropDraft(refDocDraftKey(upload));
                setUpload(null);
              }}
              onCreated={(d) => {
                setUpload(null);
                setRefsKey((k) => k + 1);
                navigate(docUrl(d.category, d.slug), { state: { docTitle: d.title } });
              }}
            />
          ) : (
            <div className="cb-docside__scroll">
              {!editing && steps.length > 0 && (
                <section>
                  <h3>{t('flows.detail.steps', { total: steps.length })}</h3>
                  <nav className="cb-toc cb-steps" aria-label={t('flows.detail.steps', { total: steps.length })}>
                    {steps.map((s) => (
                      <button key={s.id} type="button" aria-current={picked?.step.id === s.id ? 'location' : undefined} onClick={() => pick(s)}>
                        <span>{s.id}</span>
                        <small>{s.type}</small>
                      </button>
                    ))}
                  </nav>
                </section>
              )}
              <section>
                <h3>{t('docs.detail.details')}</h3>
                <Facts
                  rows={[
                    [t('docs.createdBy'), flow.created_by ?? '\u2014'],
                    [t('docs.created'), when(flow.created_at)],
                    [t('docs.updated'), when(flow.updated_at)],
                    [
                      t('nav.runs'),
                      runs === null ? (
                        '\u2026'
                      ) : (
                        <button type="button" className="cb-link" onClick={() => navigate(runsOfFlowUrl(flow.code))}>
                          {t('flows.detail.viewRuns', { total: runs })} <ArrowRight size={12} aria-hidden />
                        </button>
                      ),
                    ],
                  ]}
                />
              </section>
              <section>
                <h3>{t('flows.detail.related')}</h3>
                <RelatedDocuments code={flow.code} reloadKey={`${refsKey}:${flow.current_version}:${active}`} onUpload={setUpload} />
              </section>
              {!editing && (
                <>
                  <section>
                    <h3>{t('docs.detail.versions')}</h3>
                    {versions.length === 0 ? (
                      <p className="cb-muted">{t('flows.detail.noVersions')}</p>
                    ) : (
                      <ul className="cb-versions">
                        {versions.map((v) => {
                          const current = v.version_number === flow.current_version;
                          return (
                            <li key={v.version_number}>
                              <button type="button" aria-pressed={shown === v.version_number} onClick={() => { setPicked(null); setShown(shown === v.version_number ? null : v.version_number); }}>
                                <span>{t('docs.detail.version', { n: v.version_number })} · {when(v.created_at)}</span>
                                {current && <small>{t('docs.detail.current')}</small>}
                              </button>
                            </li>
                          );
                        })}
                      </ul>
                    )}
                  </section>
                  <section>
                    <button type="button" className="cb-outline cb-outline--danger" disabled={busy} onClick={() => setConfirmDelete(true)}>
                      <Trash2 size={15} aria-hidden /> {t('docs.actions.delete')}
                    </button>
                  </section>
                </>
              )}
            </div>
          )}
        </aside>
      </div>

      <Confirm
        open={confirmArchive}
        onOpenChange={(o) => !o && setConfirmArchive(false)}
        title={t('flows.archiveTitle', { name: flow.name })}
        description={t('flows.archiveDesc')}
        confirmLabel={t('docs.actions.archive')}
        cancelLabel={t('docs.actions.cancel')}
        icon={Archive}
        isPending={busy}
        onConfirm={() => setStatus(archiveFlow)}
      />
      <Confirm
        open={confirmDelete}
        onOpenChange={(o) => !o && setConfirmDelete(false)}
        title={t('flows.deleteTitle')}
        description={t('flows.deleteDesc')}
        confirmLabel={t('docs.actions.delete')}
        cancelLabel={t('docs.actions.cancel')}
        isPending={busy}
        onConfirm={remove}
      />
      {dialog}
    </div>
  );
}
