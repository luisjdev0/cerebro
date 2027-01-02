import { useEffect, useState, useSyncExternalStore, type FormEvent } from 'react';
import { useTranslation } from 'react-i18next';
import { Button } from 'tabdeck-ui';
import { importCategory, importCount, MAX_ZIP_BYTES, type Existing, type ImportItem, type ImportOptions, type ImportReport, type TransferKind } from '../lib/categoryTransfer';
import { dropDraft } from '../lib/drafts';
import { FileDrop } from './FileDrop';
import { useErrorMessage } from './formUi';
import { Badge, useDraft } from './parts';
import { PanelFrame } from './SplitView';

export const importDraftKey = (kind: TransferKind) => `category-import:${kind}`;

// An import goes on when its tab is left: its state and result live outside the panel.
type Job = { busy: boolean; report: ImportReport | null; error?: unknown };
const IDLE: Job = { busy: false, report: null };
const jobs: Record<TransferKind, Job> = { docs: IDLE, flows: IDLE };
const listeners = new Set<() => void>();
const setJob = (kind: TransferKind, job: Job) => {
  jobs[kind] = job;
  listeners.forEach((notify) => notify());
};
const subscribe = (notify: () => void) => (listeners.add(notify), () => void listeners.delete(notify));
/** Forgets the result of a finished import. */
export const clearCategoryImport = (kind: TransferKind) => {
  if (!jobs[kind].busy) setJob(kind, IDLE);
};

const initial = {
  file: null as File | null,
  // `null` while not typed: the file's own is used.
  slug: null as string | null,
  name: null as string | null,
  code: null as string | null,
  existing: 'skip' as Existing,
};

type Preview = { key: string; report: ImportReport | null; error?: unknown };

/** Choose the `.zip` of an export, see what it would do and confirm it. */
export function ImportCategoryPanel({ kind, onClose, onCancel, onImported }: {
  kind: TransferKind;
  /** Leaving by the close button: the screen asks first if something would be lost. */
  onClose: () => void;
  onCancel: () => void;
  onImported: () => void;
}) {
  const { t } = useTranslation();
  const errMsg = useErrorMessage();
  const draftKey = importDraftKey(kind);
  const [form, save] = useDraft(draftKey, initial);
  // What is changed is tried again: the error of the last attempt no longer applies.
  const update = (patch: Partial<typeof initial>) => {
    clearCategoryImport(kind);
    save(patch);
  };
  const job = useSyncExternalStore(subscribe, () => jobs[kind]);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [refused, setRefused] = useState<string>();
  const { file, slug, name, code, existing } = form;

  const options: ImportOptions = { slug, name, code, existing };
  const key = file ? JSON.stringify([file.name, file.size, file.lastModified, slug, name, code, existing]) : '';

  useEffect(() => {
    if (!file) return setPreview(null);
    let stale = false;
    // Typing must not send the file once per letter.
    const timer = setTimeout(() => {
      importCategory(kind, file, options, true).then(
        (report) => !stale && setPreview({ key, report }),
        (error: unknown) => !stale && setPreview((last) => ({ key, report: last?.report ?? null, error })),
      );
    }, 350);
    return () => {
      stale = true;
      clearTimeout(timer);
    };
    // `key` stands for the file and the options.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, kind]);

  const take = (files: File[]) => {
    const chosen = files[0];
    if (!chosen) return;
    if (files.length > 1) return setRefused(t('transfer.one'));
    if (!chosen.name.toLowerCase().endsWith('.zip')) return setRefused(t('transfer.type'));
    if (chosen.size > MAX_ZIP_BYTES) return setRefused(t('transfer.size'));
    setRefused(undefined);
    setPreview(null);
    // Another file: what was typed for the previous one does not apply.
    update({ file: chosen, slug: null, name: null, code: null });
  };

  const report = preview?.report ?? null;
  const fresh = preview?.key === key && !preview.error;
  const target = report?.category;
  const count = report ? importCount(report) : 0;
  const ready = fresh && !!report && !target!.problem && (count > 0 || !target!.exists);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (!file || !ready || jobs[kind].busy) return;
    setJob(kind, { busy: true, report: null });
    try {
      const done = await importCategory(kind, file, options, false);
      dropDraft(draftKey);
      setJob(kind, { busy: false, report: done });
      onImported();
    } catch (error) {
      setJob(kind, { busy: false, report: null, error });
    }
  };

  const result = job.report;
  const error = job.error ?? (preview?.key === key ? preview.error : undefined);

  return (
    <PanelFrame
      title={t('transfer.title')}
      onClose={onClose}
      footer={
        <>
          <Button variant="secondary" disabled={job.busy} onClick={onCancel}>{result ? t('transfer.close') : t('docs.actions.cancel')}</Button>
          {!result && (
            <Button variant="primary" type="submit" form="import-category-form" disabled={job.busy || !ready}>
              {job.busy
                ? t('transfer.importing')
                : report && count === 0 && !target!.exists
                  ? t('transfer.createOnly')
                  : t(`transfer.${kind}.confirm`, { count })}
            </Button>
          )}
        </>
      }
    >
      {result ? (
        <div className="cb-form" role="status">
          <p className="cb-note cb-note--stack">
            <b>{t('transfer.done', { name: result.category.name ?? result.category.slug })}</b>
            <span>{t('transfer.summary', { create: result.create, replace: result.replace, skip: result.skip, reject: result.reject })}</span>
          </p>
          <Items items={result.items.filter((item) => item.action === 'reject')} />
        </div>
      ) : (
        <form id="import-category-form" className="cb-form" onSubmit={(e) => void submit(e)}>
          <FileDrop multiple={false} accept=".zip" disabled={job.busy} onFiles={take} title={t('transfer.drop')} hint={t(`transfer.${kind}.dropHint`)} />
          {refused && <p role="alert" className="cb-error">{refused}</p>}
          {file && <p className="cb-muted">{file.name}</p>}
          {file && !report && !error && <p role="status" className="cb-muted">{t('transfer.reading')}</p>}
          {report && target && (
            <>
              <label className="cb-field">
                <span>{t('docs.cat.slug')}</span>
                <input className="cb-input cb-mono" maxLength={100} disabled={job.busy} value={slug ?? report.source.slug} onChange={(e) => update({ slug: e.target.value })} />
                <small>{t(target.exists ? 'transfer.existsHint' : 'transfer.newHint')}</small>
              </label>
              <label className="cb-field">
                <span>{t('docs.cat.name')}</span>
                <input
                  className="cb-input"
                  maxLength={500}
                  readOnly={target.exists}
                  disabled={job.busy}
                  value={target.exists ? (target.name ?? '') : (name ?? report.source.name)}
                  onChange={(e) => update({ name: e.target.value })}
                />
              </label>
              {kind === 'flows' && (
                <label className="cb-field">
                  <span>{t('flows.cat.code')}</span>
                  <input
                    className="cb-input cb-mono"
                    maxLength={10}
                    readOnly={target.exists}
                    disabled={job.busy}
                    value={target.exists ? (target.code ?? '') : (code ?? report.source.code ?? '')}
                    onChange={(e) => update({ code: e.target.value.replace(/[^a-zA-Z0-9]/g, '').toUpperCase() })}
                  />
                </label>
              )}
              <label className="cb-field">
                <span>{t(`transfer.${kind}.existing`)}</span>
                <select className="cb-input" disabled={job.busy} value={existing} onChange={(e) => update({ existing: e.target.value as Existing })}>
                  <option value="skip">{t('transfer.skip')}</option>
                  <option value="replace">{t(`transfer.${kind}.replace`)}</option>
                </select>
              </label>
              {target.problem && <p role="alert" className="cb-error">{target.problem}</p>}
              <p role="status" className="cb-muted">
                {fresh ? t('transfer.preview', { create: report.create, replace: report.replace, skip: report.skip, reject: report.reject }) : t('transfer.reading')}
              </p>
              <Items items={report.items} />
            </>
          )}
        </form>
      )}
      {!!error && <p role="alert" className="cb-error">{errMsg(error)}</p>}
    </PanelFrame>
  );
}

function Items({ items }: { items: ImportItem[] }) {
  const { t } = useTranslation();
  if (items.length === 0) return null;
  return (
    <ul className="cb-batch">
      {items.map((item, i) => (
        <li key={`${i}:${item.identifier}`}>
          <span title={item.title}>
            {item.title || item.identifier}
            {item.reason && <small className="cb-batch__why">{item.reason}</small>}
          </span>
          <code>{item.code ?? item.identifier}</code>
          <Badge>{t(`transfer.actions.${item.action}`)}</Badge>
        </li>
      ))}
    </ul>
  );
}
