import { useEffect, useState, type FormEvent } from 'react';
import { Pencil, Trash2 } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { Button } from 'tabdeck-ui';
import { forgetMemory, getMemory, getRelated, MEMORY_TYPES, updateMemory, type Memory, type MemoryPatch, type MemoryType, type Related } from '../lib/memories';
import { dropDraft, hasDraft } from '../lib/drafts';
import { expiryPatch } from '../lib/expiry';
import { ExpiryField } from './ExpiryField';
import { useErrorMessage } from './formUi';
import { StatusPill, TypePill, useExpiry } from './memoryParts';
import { Badge, Bar, Confirm, Facts, useDraft } from './parts';
import { useDateTime, useShortDate } from './dates';
import { PanelFrame } from './SplitView';

export const memoryDraftKey = (id: string) => `memory-edit:${id}`;
const occurredDay = (m: Memory) => (m.occurred_at ? m.occurred_at.slice(0, 10) : '');

const Meter = ({ value }: { value: number }) => (
  <span className="cb-importance">
    <Bar value={value} />
    {value.toFixed(2)}
  </span>
);

function EditForm({ memory, onCancel, onSaved, onBusy }: {
  memory: Memory;
  onCancel: () => void;
  onSaved: (next: Memory) => void;
  onBusy: (busy: boolean) => void;
}) {
  const { t } = useTranslation();
  const errMsg = useErrorMessage();
  const initial = {
    content: memory.content,
    title: memory.title,
    type: memory.type as MemoryType,
    importance: memory.importance,
    occurred: occurredDay(memory),
    expiry: memory.expires_at ?? '',
  };
  const [form, update] = useDraft(memoryDraftKey(memory.id), initial);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();

  const patch: MemoryPatch = expiryPatch(form.expiry, initial.expiry);
  if (form.content.trim() !== memory.content) patch.content = form.content.trim();
  if (form.title.trim() !== memory.title) patch.title = form.title.trim();
  if (form.type !== memory.type) patch.type = form.type;
  if (form.importance !== memory.importance) patch.importance = form.importance;
  if (form.occurred !== initial.occurred) patch.occurred_at = form.occurred ? new Date(form.occurred).toISOString() : null;

  const save = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    onBusy(true);
    setError(undefined);
    try {
      const next = await updateMemory(memory.id, patch);
      dropDraft(memoryDraftKey(memory.id));
      onSaved(next);
    } catch (err) {
      setError(errMsg(err));
    } finally {
      setBusy(false);
      onBusy(false);
    }
  };

  return (
    <form className="cb-form" onSubmit={(e) => void save(e)}>
      <label className="cb-field">
        <span>{t('memory.detail.content')}</span>
        <textarea rows={8} className="cb-input" value={form.content} onChange={(e) => update({ content: e.target.value })} />
        <small>{t('memory.editNote')}</small>
      </label>
      <label className="cb-field">
        <span>{t('memory.form.title')}</span>
        <input className="cb-input" value={form.title} onChange={(e) => update({ title: e.target.value })} />
      </label>
      <label className="cb-field">
        <span>{t('memory.type')}</span>
        <select className="cb-input" value={form.type} onChange={(e) => update({ type: e.target.value as MemoryType })}>
          {MEMORY_TYPES.map((x) => (
            <option key={x} value={x}>{t(`memory.types.${x}`)}</option>
          ))}
        </select>
      </label>
      <ExpiryField value={form.expiry} onChange={(expiry) => update({ expiry })} />
      <label className="cb-field">
        <span>{`${t('memory.form.importance')}: ${form.importance.toFixed(2)}`}</span>
        <input type="range" min={0} max={1} step={0.05} value={form.importance} onChange={(e) => update({ importance: Number(e.target.value) })} />
      </label>
      {(form.type === 'episodic' || form.type === 'decision') && (
        <label className="cb-field">
          <span>{t('memory.form.occurredAt')}</span>
          <input type="date" className="cb-input" value={form.occurred} onChange={(e) => update({ occurred: e.target.value })} />
        </label>
      )}
      {error && <p role="alert" className="cb-error">{error}</p>}
      <div className="cb-form__actions">
        <Button variant="secondary" disabled={busy} onClick={() => { dropDraft(memoryDraftKey(memory.id)); onCancel(); }}>
          {t('memory.actions.cancel')}
        </Button>
        <Button variant="primary" type="submit" disabled={busy || !form.content.trim() || !form.title.trim() || Object.keys(patch).length === 0}>
          {busy ? t('memory.actions.saving') : t('memory.actions.save')}
        </Button>
      </div>
    </form>
  );
}

/** One memory, its metadata and neighbors; editable. Mount with `key={id}`. */
export function MemoryDetail({ id, onOpen, onClose, onChanged, onForgotten }: {
  id: string;
  onOpen: (id: string) => void;
  onClose: () => void;
  /** Called after an edit so the list behind the panel can refresh. */
  onChanged: () => void;
  onForgotten: () => void;
}) {
  const { t } = useTranslation();
  const fmt = useDateTime();
  const day = useShortDate();
  const expiry = useExpiry();
  const errMsg = useErrorMessage();
  const [memory, setMemory] = useState<Memory | null>(null);
  const [related, setRelated] = useState<Related[]>([]);
  const [error, setError] = useState(false);
  const [editing, setEditing] = useState(() => hasDraft(memoryDraftKey(id)));
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState<string>();
  const [confirmForget, setConfirmForget] = useState(false);

  useEffect(() => {
    let cancelled = false;
    getMemory(id).then(
      (m) => !cancelled && setMemory(m),
      () => !cancelled && setError(true),
    );
    getRelated(id).then(
      (r) => !cancelled && setRelated(r),
      () => undefined, // neighbors are a nice-to-have: the memory itself still renders
    );
    return () => {
      cancelled = true;
    };
  }, [id]);

  const forget = async () => {
    if (!memory) return;
    setBusy(true);
    setActionError(undefined);
    try {
      await forgetMemory(memory.id);
      setConfirmForget(false);
      onForgotten();
    } catch (e) {
      setConfirmForget(false);
      setActionError(errMsg(e));
    } finally {
      setBusy(false);
    }
  };

  const makePermanent = async () => {
    if (!memory) return;
    setBusy(true);
    setActionError(undefined);
    try {
      setMemory(await updateMemory(memory.id, { expires_in_days: null }));
      onChanged();
    } catch (e) {
      setActionError(errMsg(e));
    } finally {
      setBusy(false);
    }
  };

  const editable = memory?.status === 'active';
  const form = editing && editable;

  return (
    <PanelFrame
      onClose={onClose}
      heading={
        <div className="cb-tags">
          {memory && (
            <>
              <Badge>{memory.context}</Badge>
              <TypePill type={memory.type} />
              <StatusPill status={memory.status} />
            </>
          )}
        </div>
      }
      footer={
        editable && !editing ? (
          <>
            <button type="button" className="cb-outline cb-outline--danger cb-push" disabled={busy} onClick={() => setConfirmForget(true)}>
              <Trash2 size={15} aria-hidden /> {t('memory.actions.forget')}
            </button>
            {memory.expires_at && (
              <button type="button" className="cb-outline" disabled={busy} onClick={() => void makePermanent()}>
                {t('memory.expiry.keep')}
              </button>
            )}
            <Button variant="primary" onClick={() => { setEditing(true); setActionError(undefined); }}>
              <Pencil size={15} aria-hidden /> {t('memory.actions.edit')}
            </Button>
          </>
        ) : undefined
      }
    >
      <h2 className="cb-title">{form ? t('memory.editTitle') : memory?.title || (error ? t('memory.detail.loadError') : '…')}</h2>
      {memory && form && (
        <EditForm
          memory={memory}
          onBusy={setBusy}
          onCancel={() => setEditing(false)}
          onSaved={(next) => {
            onChanged();
            if (next.id === memory.id) {
              setMemory(next); // metadata-only edits happen in place: same id, refresh what we show
              setEditing(false);
            }
            onOpen(next.id); // the edit is a new version: follow it
          }}
        />
      )}
      {memory && !form && (
        <>
          <h3>{t('memory.detail.content')}</h3>
          <p className="cb-content">{memory.content}</p>
          {actionError && <p role="alert" className="cb-error">{actionError}</p>}

          <h3>{t('memory.detail.details')}</h3>
          <Facts
            rows={[
              [t('memory.importance'), <Meter value={memory.importance} />],
              [t('memory.detail.confidence'), <Meter value={memory.confidence} />],
              [t('memory.created'), fmt(memory.created_at)],
              [t('memory.updated'), fmt(memory.updated_at)],
              ...(memory.occurred_at ? [[t('memory.detail.occurred'), fmt(memory.occurred_at)] as [string, string]] : []),
              ...(memory.source ? [[t('memory.detail.source'), memory.source] as [string, string]] : []),
              ...(memory.expires_at ? [[t('memory.expiry.column'), `${day(memory.expires_at)} · ${expiry(memory.expires_at)}`] as [string, string]] : []),
            ]}
          />
          {memory.superseded_by && (
            <button type="button" className="cb-link" onClick={() => onOpen(memory.superseded_by!)}>
              {t('memory.detail.supersededBy')} →
            </button>
          )}

          <h3>{t('memory.detail.related')}</h3>
          {related.length === 0 ? (
            <p className="cb-muted">{t('memory.detail.noRelated')}</p>
          ) : (
            <ul className="cb-related">
              {related.map((r) => (
                <li key={`${r.relation}-${r.direction}-${r.memory.id}`}>
                  <button type="button" onClick={() => onOpen(r.memory.id)}>
                    <small>{r.relation} · {t(`memory.detail.${r.direction === 'incoming' ? 'incoming' : 'outgoing'}`)}</small>
                    <span>{r.memory.title}</span>
                    {r.note && <small>{r.note}</small>}
                  </button>
                </li>
              ))}
            </ul>
          )}
        </>
      )}
      <Confirm
        open={confirmForget}
        onOpenChange={setConfirmForget}
        title={t('memory.forgetTitle')}
        description={t('memory.forgetDesc')}
        confirmLabel={t('memory.forgetConfirm')}
        cancelLabel={t('memory.actions.cancel')}
        isPending={busy}
        onConfirm={() => void forget()}
      />
    </PanelFrame>
  );
}
