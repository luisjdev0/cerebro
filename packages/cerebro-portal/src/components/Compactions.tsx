// The compactions of a context that can still be undone, with what each one did.
import { useCallback, useEffect, useState } from 'react';
import { Undo2 } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { ApiError } from '../lib/api';
import { getCompaction, listCompactions, undoCompaction, type Compaction, type CompactionDetail } from '../lib/memories';
import { useShortDate } from './dates';
import { useErrorMessage } from './formUi';
import { Confirm } from './parts';

function BeforeAfter({ detail }: { detail: CompactionDetail }) {
  const { t } = useTranslation();
  return (
    <div className="cb-compaction__detail">
      {detail.summaries.map((summary) => (
        <div key={summary.id}>
          <h4>{t('memory.compaction.after')}</h4>
          <p className="cb-content">{summary.content}</p>
          <h4>{t('memory.compaction.before')}</h4>
          <ul>
            {summary.replaces.map((m) => (
              <li key={m.id} className="cb-content">{m.content}</li>
            ))}
          </ul>
        </div>
      ))}
    </div>
  );
}

export function Compactions({ slug, onUndone }: { slug: string; onUndone: () => void }) {
  const { t } = useTranslation();
  const date = useShortDate();
  const errMsg = useErrorMessage();
  const [items, setItems] = useState<Compaction[]>([]);
  const [shown, setShown] = useState<string | null>(null);
  const [detail, setDetail] = useState<CompactionDetail | null>(null);
  const [toUndo, setToUndo] = useState<Compaction | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();

  const load = useCallback(
    () => listCompactions(slug).then(setItems, () => setError(t('memory.compaction.loadError'))),
    [slug, t],
  );
  useEffect(() => void load(), [load]);

  const fail = (e: unknown) =>
    setError(e instanceof ApiError && e.status === 409 ? t('memory.compaction.conflict') : errMsg(e));

  const toggle = (id: string) => {
    setError(undefined);
    setDetail(null);
    if (shown === id) return setShown(null);
    setShown(id);
    getCompaction(slug, id).then(setDetail, (e) => {
      setShown(null);
      fail(e);
    });
  };

  const undo = async (id: string) => {
    setBusy(true);
    setError(undefined);
    try {
      await undoCompaction(slug, id);
      setShown(null);
      await load();
      onUndone();
    } catch (e) {
      fail(e);
    } finally {
      setToUndo(null);
      setBusy(false);
    }
  };

  return (
    <section className="cb-compactions">
      <h3>{t('memory.compaction.title')}</h3>
      <p className="cb-muted">{t('memory.compaction.hint')}</p>
      {error && <p role="alert" className="cb-error">{error}</p>}
      {items.length > 0 && (
        <ul>
          {items.map((c) => (
            <li key={c.id} className="cb-compaction">
              <div className="cb-compaction__head">
                <div>
                  <b>{t('memory.compaction.item', { count: c.replaced, summaries: c.summaries })}</b>
                  <small>
                    {date(c.created_at)} ·{' '}
                    <button type="button" className="cb-link" aria-expanded={shown === c.id} onClick={() => toggle(c.id)}>
                      {t(shown === c.id ? 'memory.compaction.hide' : 'memory.compaction.view')}
                    </button>
                  </small>
                </div>
                <button type="button" className="cb-outline" disabled={busy} onClick={() => setToUndo(c)}>
                  {t('memory.compaction.undo')}
                </button>
              </div>
              {shown === c.id && detail?.id === c.id && <BeforeAfter detail={detail} />}
            </li>
          ))}
        </ul>
      )}
      <Confirm
        open={toUndo !== null}
        onOpenChange={(o) => !o && setToUndo(null)}
        title={t('memory.compaction.undoTitle')}
        description={t('memory.compaction.undoDesc')}
        confirmLabel={t('memory.compaction.undo')}
        cancelLabel={t('docs.actions.cancel')}
        icon={Undo2}
        isPending={busy}
        onConfirm={() => toUndo && void undo(toUndo.id)}
      />
    </section>
  );
}
