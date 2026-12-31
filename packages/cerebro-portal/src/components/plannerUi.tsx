// Small pieces the planner screens share.
import { useTranslation } from 'react-i18next';
import { ApiError } from '../lib/api';
import type { StageState, Status } from '../lib/planner';

export const STATUS_COLOR: Record<Status, string> = { pending: '#94a3b8', in_progress: '#2563eb', blocked: '#d97706', done: '#16a34a' };

export function StatusPill({ status }: { status: Status | StageState }) {
  const { t } = useTranslation();
  return <span className="cb-state" data-state={status}>{t(`planner.status.${status}`)}</span>;
}

/** The planner's refusals said in the reader's words; other messages of the API pass as they are. */
export function usePlannerError() {
  const { t } = useTranslation();
  return (e: unknown): string => {
    if (!(e instanceof ApiError)) return t('memory.errors.generic');
    if (e.status === 403) return t('planner.errors.denied');
    if (/\barchived\b/.test(e.message)) return t('planner.errors.archived');
    if (/already exists|already has a stage|is reserved/.test(e.message)) return t('planner.errors.taken');
    if (/not in that column/.test(e.message)) return t('planner.errors.stale');
    return e.message || t('memory.errors.generic');
  };
}
