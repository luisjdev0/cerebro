// Small pieces shared by the Schedules and Scripts screens.
import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { ApiError } from '../lib/api';
import { getRunner, type Kind, type Runner, type RunStatus } from '../lib/schedules';
import { useErrorMessage } from './formUi';

export const KindPill = ({ kind }: { kind: Kind }) => {
  const { t } = useTranslation();
  return <span className="cb-pill cb-dotpill" data-kind={kind}>{t(`schedules.kind.${kind}`)}</span>;
};

export const RunPill = ({ status }: { status: RunStatus }) => {
  const { t } = useTranslation();
  return <span className="cb-pill cb-dotpill" data-run={status}>{t(`schedules.run.${status}`)}</span>;
};

/** Says so when commands cannot run: the runner is a separate container, off by default. */
export function RunnerNotice() {
  const { t } = useTranslation();
  const [runner, setRunner] = useState<Runner | null>(null);
  useEffect(() => {
    let cancelled = false;
    getRunner().then((r) => !cancelled && setRunner(r), () => undefined);
    return () => {
      cancelled = true;
    };
  }, []);
  if (!runner || runner.available) return null;
  return (
    <div className="cb-warn" role="status">
      <strong>{t('schedules.runnerOff')}</strong>
      {runner.detail && <div className="cb-mono">{runner.detail}</div>}
    </div>
  );
}

export function useScheduleError() {
  const { t } = useTranslation();
  const base = useErrorMessage();
  return (e: unknown) => {
    if (e instanceof ApiError) {
      if (e.status === 404) return t('schedules.errors.missing');
      if (e.status === 429) return t('schedules.errors.busy');
      if (e.status === 409 && /already running/.test(e.message)) return t('schedules.errors.running');
      if (e.status === 409 && /a script named/.test(e.message)) return t('scripts.errors.nameTaken');
      if (e.status === 409 && /named/.test(e.message)) return t('schedules.errors.nameTaken');
    }
    return base(e);
  };
}
