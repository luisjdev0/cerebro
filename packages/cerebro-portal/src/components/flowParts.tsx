// Small pieces shared by the screens of Flows.
import { useTranslation } from 'react-i18next';
import type { RunSummary } from '../lib/flows';

export const FlowCode = ({ code }: { code: string }) => <span className="cb-flowcode">{code}</span>;

/** Status of a run as one pill: awaiting approval and expired are states of an in-progress run. */
export function RunStatus({ run }: { run: Pick<RunSummary, 'status' | 'awaiting_approval' | 'expired'> }) {
  const { t } = useTranslation();
  const running = run.status === 'in_progress';
  const state = running && run.expired ? 'expired' : running && run.awaiting_approval ? 'awaiting' : run.status;
  return (
    <span className="cb-pill" data-status={state}>
      {t(`flows.runStatus.${state}`, { defaultValue: state })}
    </span>
  );
}
