// The side panel of a schedule: what it ran, with "Run now" and "Edit".
import { useCallback, useEffect, useRef, useState } from 'react';
import { Pencil, Play, Trash2 } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { Button } from 'tabdeck-ui';
import { useLocale } from '../lib/i18n';
import { deleteSchedule, describeSchedule, formatMoment, getRun, listRuns, runSchedule, seconds, type Run, type RunDetail, type ScheduleSummary } from '../lib/schedules';
import { Skeleton } from './listParts';
import { Confirm } from './parts';
import { useScheduleError } from './scheduleParts';
import { PanelFrame } from './SplitView';

const POLL_MS = 2000;

export function ScheduleHistory({ schedule, onClose, onEdit, onRan, onDeleted }: {
  schedule: ScheduleSummary;
  onClose: () => void;
  onEdit: () => void;
  /** A run started or ended: the list says something else now. */
  onRan: () => void;
  onDeleted: () => void;
}) {
  const { t } = useTranslation();
  const { lang } = useLocale();
  const errMsg = useScheduleError();
  const [runs, setRuns] = useState<Run[] | null>(null);
  // `undefined` is the newest one, until another is picked (or it is closed).
  const [picked, setPicked] = useState<string | null>();
  const [detail, setDetail] = useState<RunDetail | null>(null);
  const [starting, setStarting] = useState(false);
  const [error, setError] = useState<string>();
  const running = useRef(false);
  const [asking, setAsking] = useState(false);
  const [deleting, setDeleting] = useState(false);

  const load = useCallback(
    () =>
      listRuns(schedule.id).then(
        (next) => {
          setRuns(next);
          const stillRunning = next.some((r) => r.status === 'running');
          if (running.current && !stillRunning) onRan();
          running.current = stillRunning;
        },
        (e) => setError(errMsg(e)),
      ),
    [schedule.id], // eslint-disable-line react-hooks/exhaustive-deps
  );
  useEffect(() => void load(), [load]);
  const anyRunning = runs?.some((r) => r.status === 'running') ?? false;
  useEffect(() => {
    if (!anyRunning) return;
    const id = setInterval(() => void load(), POLL_MS);
    return () => clearInterval(id);
  }, [anyRunning, load]);

  const openId = picked === undefined ? (runs?.[0]?.id ?? null) : picked;
  const openStatus = runs?.find((r) => r.id === openId)?.status;
  // The output is read for the run on view, and again when it ends.
  useEffect(() => {
    if (!openId) return;
    let cancelled = false;
    getRun(schedule.id, openId).then((d) => !cancelled && setDetail(d), () => undefined);
    return () => {
      cancelled = true;
    };
  }, [schedule.id, openId, openStatus]);

  const runNow = async () => {
    setStarting(true);
    setError(undefined);
    try {
      await runSchedule(schedule.id);
      running.current = true;
      setPicked(undefined);
      await load();
      onRan();
    } catch (e) {
      setError(errMsg(e));
    } finally {
      setStarting(false);
    }
  };

  const remove = async () => {
    setDeleting(true);
    setError(undefined);
    try {
      await deleteSchedule(schedule.id);
      setAsking(false);
      onDeleted();
    } catch (e) {
      setAsking(false);
      setError(errMsg(e));
      setDeleting(false);
    }
  };

  const result = (run: Run) => {
    const took = seconds(run);
    return [
      run.exit_code !== null ? t('schedules.history.exitCode', { code: run.exit_code }) : null,
      run.http_status !== null ? `HTTP ${run.http_status}` : null,
      took === null ? null : t('schedules.history.seconds', { value: took.toLocaleString(lang) }),
      run.attempts > 1 ? t('schedules.history.attempts', { count: run.attempts }) : null,
      run.trigger === 'manual' ? t('schedules.history.manual') : null,
    ]
      .filter(Boolean)
      .join(' · ');
  };

  return (
    <PanelFrame title={schedule.name} onClose={onClose}>
      <p className="cb-muted">
        {[
          t(`schedules.kind.${schedule.kind}`),
          describeSchedule(schedule.cron, t, lang),
          schedule.next_run_at ? t('schedules.history.next', { when: formatMoment(schedule.next_run_at, lang) }) : null,
        ]
          .filter(Boolean)
          .join(' · ')}
      </p>
      <div className="cb-buttons">
        <Button disabled={starting || anyRunning} onClick={() => void runNow()}>
          <Play size={15} aria-hidden /> {t('schedules.history.runNow')}
        </Button>
        <Button onClick={onEdit}>
          <Pencil size={15} aria-hidden /> {t('schedules.history.edit')}
        </Button>
        <button type="button" className="cb-outline cb-outline--danger" onClick={() => setAsking(true)}>
          <Trash2 size={15} aria-hidden /> {t('schedules.history.delete')}
        </button>
      </div>
      {error && <p role="alert" className="cb-error">{error}</p>}
      <h3>{t('schedules.history.title')}</h3>
      {runs === null && !error && <Skeleton rows={4} />}
      {runs?.length === 0 && <p className="cb-muted">{t('schedules.history.none')}</p>}
      {runs && runs.length > 0 && (
        <ul className="cb-runs">
          {runs.map((run) => {
            const open = run.id === openId;
            const shown = open && detail?.id === run.id ? detail : null;
            return (
              <li key={run.id} className="cb-run">
                <button type="button" aria-expanded={open} onClick={() => setPicked(open ? null : run.id)}>
                  <span className="cb-run__status" data-run={run.status}>{t(`schedules.run.${run.status}`)}</span>
                  <span>{formatMoment(run.started_at, lang)}</span>
                  <small>{result(run)}</small>
                </button>
                {open && run.error && <p className="cb-run__error">{run.error}</p>}
                {shown?.output && <pre className="cb-output" tabIndex={0}>{shown.output}</pre>}
              </li>
            );
          })}
        </ul>
      )}
      <Confirm
        open={asking}
        onOpenChange={setAsking}
        title={t('schedules.history.deleteTitle', { name: schedule.name })}
        description={t('schedules.history.deleteDesc')}
        confirmLabel={t('schedules.history.delete')}
        cancelLabel={t('schedules.cancel')}
        isPending={deleting}
        onConfirm={() => void remove()}
      />
    </PanelFrame>
  );
}
