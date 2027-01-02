// Read-only view of a run: its facts, where it is and its audit trail. Approving, rejecting or
// aborting is the agent's job (MCP/CLI), not the portal's.
import { useEffect, useState } from 'react';
import { ArrowRight } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { getRun, getRunEvents, runDuration, type RunEvent, type RunStep, type RunSummary } from '../lib/flows';
import { useDateTime } from './dates';
import { FlowCode, RunStatus } from './flowParts';
import { Skeleton } from './listParts';
import { Badge, Facts } from './parts';
import { PanelFrame } from './SplitView';

function payloadText(p: unknown): string {
  if (p && typeof p === 'object') {
    const o = p as Record<string, unknown>;
    if (typeof o.reason === 'string') return o.reason;
    if (typeof o.decision === 'string') return o.decision;
    return Object.keys(o).length ? JSON.stringify(o) : '';
  }
  return p == null ? '' : String(p);
}

function Step({ step }: { step: RunStep }) {
  const { t } = useTranslation();
  return (
    <div className="cb-step">
      <div className="cb-tags">
        <code>{step.id}</code>
        <Badge>{step.type}</Badge>
      </div>
      {step.description && <p>{step.description}</p>}
      {step.tools_required && step.tools_required.length > 0 && (
        <p className="cb-muted">{t('flows.run.tools')}: <code>{step.tools_required.join(', ')}</code></p>
      )}
      {step.branches && (
        <p className="cb-muted">{t('flows.run.branches')}: <code>{Object.entries(step.branches).map(([k, v]) => `${k} \u2192 ${v}`).join(' · ')}</code></p>
      )}
    </div>
  );
}

export function RunPanel({ id, run, missing, onClose, onOpenFlow }: {
  id: string;
  /** `null` until it is read, or when `missing`. */
  run: RunSummary | null;
  missing: boolean;
  onClose: () => void;
  onOpenFlow: (run: RunSummary) => void;
}) {
  const { t } = useTranslation();
  const when = useDateTime();
  const [step, setStep] = useState<RunStep | RunStep[] | null>(null);
  const [events, setEvents] = useState<RunEvent[] | null>(null);
  const [error, setError] = useState(false);

  const live = run?.status === 'in_progress' && !run.expired;
  const position = `${run?.status}|${run?.current_step_id}|${run?.awaiting_approval}|${run?.expired}`;
  useEffect(() => {
    if (!run) return undefined;
    let cancelled = false;
    setError(false);
    getRunEvents(id).then((e) => !cancelled && setEvents(e), () => !cancelled && setError(true));
    if (live) getRun(id).then((s) => !cancelled && setStep(s.step), () => !cancelled && setStep(null));
    else setStep(null);
    return () => {
      cancelled = true;
    };
  }, [id, position]); // eslint-disable-line react-hooks/exhaustive-deps
  const steps = Array.isArray(step) ? step : step ? [step] : [];

  if (!run) {
    return (
      <PanelFrame title={t('flows.run.title')} onClose={onClose}>
        {missing ? <p className="cb-muted">{t('flows.run.missing')}</p> : <Skeleton rows={6} />}
      </PanelFrame>
    );
  }

  return (
    <PanelFrame
      heading={
        <span className="cb-tags">
          <FlowCode code={run.flow_code} />
          <RunStatus run={run} />
        </span>
      }
      onClose={onClose}
    >
      <h2 className="cb-title">{run.flow_name}</h2>
      <button type="button" className="cb-link cb-start" onClick={() => onOpenFlow(run)}>
        <ArrowRight size={14} aria-hidden /> {t('flows.run.openFlow')}
      </button>
      <Facts
        rows={[
          [t('flows.runs.started'), when(run.started_at)],
          [t('flows.runs.duration'), runDuration(run)],
          [t('docs.category'), run.category],
          [t('flows.run.version'), `v${run.definition_version}`],
          [t('flows.run.id'), <code>{run.run_id}</code>],
        ]}
      />
      {run.expired && <p className="cb-note">{t('flows.run.expiredNote')}</p>}

      {live && steps.length > 0 && (
        <>
          <h3>{t('flows.run.currentStep')}</h3>
          {steps.map((s) => (
            <Step key={s.id} step={s} />
          ))}
        </>
      )}

      {live && run.awaiting_approval && !Array.isArray(step) && step?.checkpoint && (
        <>
          <h3>{t('flows.run.approval')}</h3>
          <div className="cb-step">
            <p><b>{step.checkpoint.prompt}</b></p>
            <p className="cb-muted">{t('flows.run.approvalNote', { step: step.checkpoint.on_reject })}</p>
          </div>
        </>
      )}

      <h3>{t('flows.run.timeline')}</h3>
      {error ? (
        <p className="cb-muted">{t('flows.run.loadError')}</p>
      ) : events === null ? (
        <Skeleton rows={4} />
      ) : (
        <ol className="cb-timeline">
          {events.map((e, i) => {
            const extra = payloadText(e.payload);
            return (
              <li key={i}>
                <b>{t(`flows.events.${e.event_type}`, { defaultValue: e.event_type })}</b>
                {e.step_id && <code>{e.step_id}</code>}
                {extra && <span className="cb-badge" title={extra}>{extra}</span>}
                <small>{when(e.created_at)}</small>
              </li>
            );
          })}
        </ol>
      )}
    </PanelFrame>
  );
}
