// The labels of a memory.
import { useTranslation } from 'react-i18next';

export function TypePill({ type }: { type: string }) {
  const { t } = useTranslation();
  return <span className="cb-pill" data-type={type}>{t(`memory.types.${type}`, { defaultValue: type })}</span>;
}

export function StatusPill({ status }: { status: string }) {
  const { t } = useTranslation();
  if (status === 'active') return null;
  return <span className="cb-pill" data-type={status}>{t(`memory.statuses.${status}`, { defaultValue: status })}</span>;
}
