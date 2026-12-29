// Small pieces shared by the Contexts and Records screens.
import { useEffect, useId, useRef, useState, type ComponentProps, type ReactNode } from 'react';
import { ConfirmDialog } from '@alquimias/ixchel';
import { Undo2 } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { dropDraft, hasDraft, getDraft, saveDraft } from '../lib/drafts';

export function Bar({ value, className = '' }: { value: number; className?: string }) {
  return (
    <span aria-hidden="true" className={`cb-bar ${className}`}>
      <i style={{ width: `${Math.round(Math.max(0, Math.min(1, value)) * 100)}%` }} />
    </span>
  );
}

export const Badge = ({ children }: { children: ReactNode }) => <span className="cb-badge">{children}</span>;

export function TypePill({ type }: { type: string }) {
  const { t } = useTranslation();
  return <span className="cb-pill" data-type={type}>{t(`memory.types.${type}`, { defaultValue: type })}</span>;
}

export function StatusPill({ status }: { status: string }) {
  const { t } = useTranslation();
  if (status === 'active') return null;
  return <span className="cb-pill" data-type={status}>{t(`memory.statuses.${status}`, { defaultValue: status })}</span>;
}

/** A control whose feature does not exist yet: it can be focused and says so, but does nothing. */
export function ComingSoon({ className = '', label, side = 'above', children }: {
  className?: string;
  label?: string;
  side?: 'above' | 'below' | 'start';
  children: ReactNode;
}) {
  const { t } = useTranslation();
  const id = useId();
  return (
    <span className="cb-soon" data-side={side}>
      <button type="button" className={className} aria-disabled="true" aria-label={label} aria-describedby={id}>
        {children}
      </button>
      <span role="tooltip" id={id} className="cb-tip">{t('memory.contexts.comingSoon')}</span>
    </span>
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

/** The library's confirmation, giving focus back when it closes (it would be left on the page body). */
export function Confirm(props: ComponentProps<typeof ConfirmDialog>) {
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
        if (current && current !== document.body && !current.closest('[role="dialog"]:not(.cb-drawer)')) return;
        const target = back.isConnected && back !== document.body ? back : document.querySelector<HTMLElement>('.cb-drawer');
        target?.focus();
      }, delay);
    }
  }, [props.open]);
  return <ConfirmDialog {...props} />;
}

/** Runs an action that would leave a form, asking first when it has unsaved changes. */
export function useDiscardGuard() {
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
      title={t('memory.panel.discardTitle')}
      description={t('memory.panel.discardDesc')}
      confirmLabel={t('memory.panel.discard')}
      cancelLabel={t('memory.panel.keep')}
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
