import { daysLeft } from '../lib/memories';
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

/** How long until a short-term memory stops showing: "tomorrow", "in 6 days". */
export function useExpiry() {
  const { t } = useTranslation();
  return (expiresAt: string) => {
    const days = daysLeft(expiresAt);
    if (days < 0) return t('memory.expiry.expired');
    if (days === 0) return t('memory.expiry.today');
    return days === 1 ? t('memory.expiry.tomorrow') : t('memory.expiry.days', { count: days });
  };
}
