// Small pieces shared by the screens of Memory and Documents.
import { useEffect, useRef, useState, type ReactNode } from 'react';
import { Trash2, Undo2, type LucideIcon } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { ConfirmDialog, type ConfirmDialogProps } from 'tabdeck-ui';
import { dropDraft, hasDraft, getDraft, holdUnsaved, saveDraft } from '../lib/drafts';

export function Bar({ value, className = '' }: { value: number; className?: string }) {
  return (
    <span aria-hidden="true" className={`cb-bar ${className}`}>
      <i style={{ width: `${Math.round(Math.max(0, Math.min(1, value)) * 100)}%` }} />
    </span>
  );
}

export const Badge = ({ children }: { children: ReactNode }) => <span className="cb-badge">{children}</span>;

/** The details of one record, as plain label and value rows. */
export function Facts({ rows }: { rows: [label: string, value: ReactNode][] }) {
  return (
    <dl className="cb-facts">
      {rows.map(([label, value]) => (
        <div key={label}>
          <dt>{label}</dt>
          <dd>{value}</dd>
        </div>
      ))}
    </dl>
  );
}

/** Form values that survive leaving the screen (see lib/drafts). Mount with `key={draftKey}`. */
export function useDraft<T extends object>(draftKey: string, initial: T) {
  const [value, setValue] = useState<T>(() => getDraft<T>(draftKey) ?? initial);
  const update = (patch: Partial<T>) => {
    const next = { ...value, ...patch };
    saveDraft(draftKey, next, initial);
    setValue(next);
  };
  return [value, update] as const;
}

/**
 * Makes the guard ask before leaving while `unsaved`, for what a draft must not keep: the value
 * stays in the component and is lost with it.
 */
export function useUnsaved(key: string, unsaved: boolean) {
  useEffect(() => {
    holdUnsaved(key, unsaved);
    return () => holdUnsaved(key, false);
  }, [key, unsaved]);
}

/**
 * The library's confirmation in the portal's style. It also gives focus back when what had it is gone
 * (it would be left on the page body).
 */
export function Confirm({ icon: Icon = Trash2, ...props }: Omit<ConfirmDialogProps, 'icon' | 'className'> & { icon?: LucideIcon }) {
  const from = useRef<HTMLElement | null>(null);
  if (props.open && !from.current) from.current = document.activeElement as HTMLElement | null;
  useEffect(() => {
    if (props.open || !from.current) return;
    const back = from.current;
    from.current = null;
    // Again after the closing animation, when the dialog lets go of focus.
    for (const delay of [50, 350]) {
      setTimeout(() => {
        const current = document.activeElement;
        if (current && current !== document.body && !current.closest('[role="dialog"]:not(.cb-drawer), [role="alertdialog"]')) return;
        const target = back.isConnected && back !== document.body ? back : document.querySelector<HTMLElement>('.cb-drawer, .td-view:not([hidden])');
        target?.focus();
      }, delay);
    }
  }, [props.open]);
  return <ConfirmDialog {...props} className="cb-confirm" icon={<Icon size={17} strokeWidth={2} />} />;
}

/** Runs an action that would leave a form, asking first when it has unsaved changes. */
/** `texts` says something more precise than "unsaved changes". */
export function useDiscardGuard(texts?: { title?: string; description?: string }) {
  const { t } = useTranslation();
  const [pending, setPending] = useState<{ key: string; action: () => void } | null>(null);
  const guard = (key: string | null, action: () => void) => {
    if (key && hasDraft(key)) setPending({ key, action });
    else action();
  };
  const dialog = (
    <Confirm
      open={pending !== null}
      onOpenChange={(o) => !o && setPending(null)}
      title={texts?.title ?? t('ui.discardTitle')}
      description={texts?.description ?? t('ui.discardDesc')}
      confirmLabel={t('ui.discard')}
      cancelLabel={t('ui.keep')}
      icon={Undo2}
      onConfirm={() => {
        if (!pending) return;
        dropDraft(pending.key);
        setPending(null);
        pending.action();
      }}
    />
  );
  return { guard, dialog };
}
