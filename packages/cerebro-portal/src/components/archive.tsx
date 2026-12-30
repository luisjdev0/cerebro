// Archiving and restoring: the same pattern for contexts, categories and flows.
import { useState } from 'react';
import { Archive, ArchiveRestore } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { ApiError } from '../lib/api';
import { useErrorMessage } from './formUi';
import { Confirm } from './parts';
import { focusHeading } from './SplitView';

/** Active or archived: what a list shows. */
export function ArchiveSwitch({ archived, onChange, label, activeLabel, archivedLabel }: {
  archived: boolean;
  onChange: (archived: boolean) => void;
  label: string;
  activeLabel: string;
  archivedLabel: string;
}) {
  return (
    <div className="cb-seg" role="group" aria-label={label}>
      <button type="button" aria-pressed={!archived} onClick={() => archived && onChange(false)}>{activeLabel}</button>
      <button type="button" aria-pressed={archived} onClick={() => archived || onChange(true)}>{archivedLabel}</button>
    </div>
  );
}

/** Archive and restore from a list. Only the API knows who created a thing, so its 403 is what says no. */
export function useArchiving(reload: () => unknown, confirm: { title: (name: string) => string; description: string }) {
  const { t } = useTranslation();
  const errMsg = useErrorMessage();
  const [pending, setPending] = useState<{ name: string; action: () => Promise<unknown> } | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();

  const run = async (action: () => Promise<unknown>) => {
    setBusy(true);
    setError(undefined);
    try {
      await action();
      await reload();
      focusHeading(); // the row or card that was used is gone
    } catch (e) {
      setError(e instanceof ApiError && e.status === 403 ? t('archive.denied') : errMsg(e));
    } finally {
      setPending(null);
      setBusy(false);
    }
  };

  return {
    busy,
    error,
    clearError: () => setError(undefined),
    /** Asks first. */
    archive: (name: string, action: () => Promise<unknown>) => setPending({ name, action }),
    restore: (action: () => Promise<unknown>) => void run(action),
    dialog: (
      <Confirm
        open={pending !== null}
        onOpenChange={(o) => !o && setPending(null)}
        title={pending ? confirm.title(pending.name) : ''}
        description={confirm.description}
        confirmLabel={t('docs.actions.archive')}
        cancelLabel={t('docs.actions.cancel')}
        icon={Archive}
        isPending={busy}
        onConfirm={() => pending && void run(pending.action)}
      />
    ),
  };
}

/** The "Archive" button of an edit panel, which asks before doing it. */
export function ArchiveButton({ title, description, busy, onConfirm }: {
  title: string;
  description: string;
  busy: boolean;
  onConfirm: () => void;
}) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  return (
    <>
      <button type="button" className="cb-outline" onClick={() => !busy && setOpen(true)}>
        <Archive size={15} aria-hidden /> {t('docs.actions.archive')}
      </button>
      <Confirm
        open={open}
        onOpenChange={setOpen}
        title={title}
        description={description}
        confirmLabel={t('docs.actions.archive')}
        cancelLabel={t('docs.actions.cancel')}
        icon={Archive}
        isPending={busy}
        onConfirm={() => {
          setOpen(false);
          onConfirm();
        }}
      />
    </>
  );
}

/** "Restore": the button of an archived card, or the icon of an archived row. */
export function RestoreButton({ name, busy, icon = false, onClick }: { name: string; busy: boolean; icon?: boolean; onClick: () => void }) {
  const { t } = useTranslation();
  const label = t('archive.restoreOf', { name });
  return (
    <button type="button" className={icon ? 'cb-icon' : 'cb-outline cb-restore'} disabled={busy} aria-label={label} title={icon ? t('archive.restore') : undefined} onClick={onClick}>
      {icon ? <ArchiveRestore size={16} aria-hidden /> : t('archive.restore')}
    </button>
  );
}
