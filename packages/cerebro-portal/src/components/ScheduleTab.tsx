// Writing a schedule, new or saved, in a tab of its own: in the middle what it does, in the side
// column when it runs and how.
import { useEffect, useId, useRef, useState, type FormEvent, type ReactNode } from 'react';
import { useNavigate } from 'react-router-dom';
import { Play, Plus, X } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { Button, DateTimePicker, Select } from 'tabdeck-ui';
import { docDraftKey, useDocTabs } from '../lib/docTabs';
import { useLocale } from '../lib/i18n';
import { useFirstWeekday } from '../lib/preferences';
import { today } from '../lib/planner';
import {
  createPayload,
  createSchedule,
  createScript,
  DEFAULT_TIMEOUT,
  filledHeaders,
  formatMoment,
  formFrom,
  formProblem,
  getSchedule,
  getScript,
  HOUR_STEPS,
  keepsStored,
  listScripts,
  METHODS,
  MINUTE_STEPS,
  newForm,
  PANEL_PATH,
  previewSchedule,
  REPEATS,
  RETRIES,
  secretsNeeded,
  testPayload,
  testSchedule,
  TIMEOUTS,
  timeZones,
  updatePayload,
  updateSchedule,
  weekdayName,
  whenPayload,
  type FormHeader,
  type Kind,
  type Method,
  type Repeat,
  type Schedule,
  type ScheduleForm,
  type ScriptSummary,
  type TestResult,
} from '../lib/schedules';
import { Credits } from './Credits';
import { Skeleton, useDebounced } from './listParts';
import { useUnsaved } from './parts';
import { RunnerNotice, RunPill, useScheduleError } from './scheduleParts';
import { ScriptFileButton } from './ScriptFileButton';
import { useSidePanel } from './SplitView';

type Update = (patch: Partial<ScheduleForm>) => void;

/** A segmented choice with its label above it. */
function Choice<T extends string>({ label, value, options, disabled, onChange }: {
  label: string;
  value: T;
  options: [T, string][];
  disabled?: boolean;
  onChange: (value: T) => void;
}) {
  return (
    <div className="cb-seg cb-seg--fill" role="group" aria-label={label}>
      {options.map(([key, text]) => (
        <button key={key} type="button" aria-pressed={value === key} disabled={disabled} onClick={() => onChange(key)}>
          {text}
        </button>
      ))}
    </div>
  );
}

/** The library's drop-down, as wide as its column. */
function Pick({ label, value, options, hideLabel, onChange }: {
  label: string;
  value: string | number;
  options: [string | number, string][];
  hideLabel?: boolean;
  onChange: (value: string) => void;
}) {
  return (
    <Select
      className="cb-pick"
      label={label}
      hideLabel={hideLabel}
      placeholder={false}
      value={String(value)}
      options={options.map(([v, text]) => ({ value: String(v), label: text }))}
      onChange={(e) => onChange(e.target.value)}
    />
  );
}

const Field = ({ label, children }: { label: string; children: ReactNode }) => (
  <label className="cb-field">
    <span>{label}</span>
    {children}
  </label>
);

function Headers({ form, original, update }: { form: ScheduleForm; original: Schedule | null; update: Update }) {
  const { t } = useTranslation();
  const change = (index: number, patch: Partial<FormHeader>) => update({ headers: form.headers.map((h, i) => (i === index ? { ...h, ...patch } : h)) });
  const incomplete = filledHeaders(form.headers).some((h) => !h.name.trim() || (!h.value && !keepsStored(h)));
  return (
    <div className="cb-field" role="group" aria-label={t('schedules.form.headers')}>
      <span>{t('schedules.form.headers')}</span>
      {form.headers.map((header, i) => (
        <div key={i} className="cb-header">
          <input
            className="cb-input cb-mono"
            aria-label={t('schedules.form.headerName')}
            placeholder={t('schedules.form.headerName')}
            autoComplete="off"
            spellCheck={false}
            value={header.name}
            onChange={(e) => change(i, { name: e.target.value })}
          />
          <input
            className="cb-input cb-mono"
            type={header.secret ? 'password' : 'text'}
            aria-label={t('schedules.form.headerValue')}
            placeholder={keepsStored({ ...header, value: '' }) ? t('schedules.form.keepSecret') : t('schedules.form.headerValue')}
            autoComplete="new-password"
            spellCheck={false}
            value={header.value}
            onChange={(e) => change(i, { value: e.target.value })}
          />
          <label className="cb-check">
            <input type="checkbox" checked={header.secret} onChange={(e) => change(i, { secret: e.target.checked })} />
            {t('schedules.form.secret')}
          </label>
          <button
            type="button"
            className="cb-icon"
            aria-label={t('schedules.form.removeHeader', { name: header.name })}
            title={t('schedules.form.removeHeader', { name: header.name })}
            onClick={() => update({ headers: form.headers.filter((_, x) => x !== i) })}
          >
            <X size={14} aria-hidden />
          </button>
        </div>
      ))}
      <button type="button" className="cb-outline cb-link--start" onClick={() => update({ headers: [...form.headers, { name: '', value: '', secret: false }] })}>
        <Plus size={14} aria-hidden /> {t('schedules.form.addHeader')}
      </button>
      {secretsNeeded(form, original) && <p role="alert" className="cb-warn">{t('schedules.form.secretsMoved')}</p>}
      {incomplete && <small>{t('schedules.form.headerIncomplete')}</small>}
    </div>
  );
}

function CommandFields({ form, update }: { form: ScheduleForm; update: Update }) {
  const { t } = useTranslation();
  const errMsg = useScheduleError();
  const [scripts, setScripts] = useState<ScriptSummary[]>([]);
  const [content, setContent] = useState<string>();
  const [problem, setProblem] = useState<string>();
  useEffect(() => void listScripts().then(setScripts, (e) => setProblem(errMsg(e))), []); // eslint-disable-line react-hooks/exhaustive-deps
  const script = form.commandMode === 'script' ? form.script : '';
  useEffect(() => {
    setContent(undefined);
    if (!script) return;
    let cancelled = false;
    getScript(script).then((s) => !cancelled && setContent(s.content), () => undefined);
    return () => {
      cancelled = true;
    };
  }, [script]);

  const upload = async (name: string, text: string) => {
    try {
      const created = await createScript(name, text);
      setScripts((all) => [...all, created].sort((a, b) => a.name.localeCompare(b.name)));
      update({ script: created.name });
    } catch (e) {
      setProblem(`${name}: ${errMsg(e)}`);
    }
  };
  const names = scripts.map((s) => s.name);
  if (form.script && !names.includes(form.script)) names.push(form.script);

  return (
    <>
      <RunnerNotice />
      <div className="cb-narrow">
        <Choice
          label={t('schedules.form.commandMode')}
          value={form.commandMode}
          options={[['line', t('schedules.form.writeCommand')], ['script', t('schedules.form.useScript')]]}
          onChange={(commandMode) => update({ commandMode })}
        />
      </div>
      {form.commandMode === 'line' ? (
        <Field label={t('schedules.form.command')}>
          <textarea className="cb-input cb-mono" rows={8} spellCheck={false} value={form.command} onChange={(e) => update({ command: e.target.value })} />
        </Field>
      ) : (
        <>
          <div className="cb-row cb-row--end">
            <div className="cb-row__grow">
              <Pick
                label={t('schedules.form.script')}
                value={form.script}
                options={[['', t('schedules.form.chooseScript')], ...names.map((n): [string, string] => [n, n])]}
                onChange={(value) => update({ script: value })}
              />
            </div>
            <ScriptFileButton label={t('schedules.form.upload')} onProblem={setProblem} onFile={(name, text) => void upload(name, text)} />
          </div>
          {problem && <p role="alert" className="cb-error">{problem}</p>}
          {form.script && (
            <div className="cb-field">
              <span>{t('schedules.form.scriptContent')}</span>
              {content === undefined ? <Skeleton rows={4} /> : <pre className="cb-output cb-output--script" tabIndex={0}>{content}</pre>}
            </div>
          )}
          <Field label={t('schedules.form.args')}>
            <input className="cb-input cb-mono" autoComplete="off" spellCheck={false} value={form.args} onChange={(e) => update({ args: e.target.value })} />
          </Field>
        </>
      )}
      <p className="cb-muted">{t('schedules.form.runnerNote')}</p>
    </>
  );
}

/** When it runs: once or repeating, the zone and the next runs as the server works them out. */
function When({ form, update }: { form: ScheduleForm; update: Update }) {
  const firstWeekday = useFirstWeekday();
  const { t } = useTranslation();
  const { lang, formatDate } = useLocale();
  const errMsg = useScheduleError();
  const id = useId();
  const anchor = useRef<HTMLButtonElement>(null);
  const [picking, setPicking] = useState(false);
  const [preview, setPreview] = useState<{ next?: string[]; error?: string }>({});

  const ready = form.when === 'once' ? !!(form.runDate && form.runTime) : form.repeat === 'cron' ? !!form.cron.trim() : !!form.time;
  const asked = useDebounced(ready ? JSON.stringify(whenPayload(form)) : '', 300);
  useEffect(() => {
    if (!asked) return setPreview({});
    let cancelled = false;
    previewSchedule(JSON.parse(asked) as Record<string, unknown>).then(
      ({ next }) => !cancelled && setPreview({ next }),
      (e) => {
        if (cancelled) return;
        const message = errMsg(e);
        setPreview({ error: /must be in the future/.test(message) ? t('schedules.form.past') : message });
      },
    );
    return () => {
      cancelled = true;
    };
  }, [asked]); // eslint-disable-line react-hooks/exhaustive-deps

  const [year, month, day] = form.runDate.split('-').map(Number);
  const [hour, minute] = form.runTime.split(':').map(Number);
  const picked = form.runDate ? new Date(year!, month! - 1, day!, hour, minute) : null;
  const steps = form.repeat === 'minutes' ? MINUTE_STEPS : HOUR_STEPS;

  return (
    <>
      <Choice
        label={t('schedules.form.when')}
        value={form.when}
        options={[['once', t('schedules.form.once')], ['repeat', t('schedules.form.repeat')]]}
        onChange={(when) => update({ when })}
      />
      {form.when === 'once' ? (
        <div className="cb-field">
          <span id={id}>{t('schedules.form.dateTime')}</span>
          <button ref={anchor} type="button" className="cb-input cb-date__value" aria-haspopup="dialog" aria-labelledby={`${id} ${id}-value`} onClick={() => setPicking(true)}>
            <span id={`${id}-value`} className={picked ? undefined : 'cb-muted'}>
              {picked ? `${formatDate(form.runDate)}, ${form.runTime}` : t('schedules.form.choose')}
            </span>
          </button>
          <DateTimePicker
            weekStartsOn={firstWeekday}
            open={picking}
            anchorRef={anchor}
            value={picked}
            label={t('schedules.form.dateTime')}
            onAccept={(date) => {
              const pad = (n: number) => String(n).padStart(2, '0');
              update({ runDate: today(date), runTime: `${pad(date.getHours())}:${pad(date.getMinutes())}` });
              setPicking(false);
            }}
            onCancel={() => setPicking(false)}
          />
        </div>
      ) : (
        <>
          <Pick
            label={t('schedules.form.repeats')}
            value={form.repeat}
            options={REPEATS.map((r) => [r, t(`schedules.form.every.${r}`)])}
            onChange={(value) => {
              const repeat = value as Repeat;
              update({ repeat, every: repeat === 'minutes' ? 15 : 1 });
            }}
          />
          {(form.repeat === 'minutes' || form.repeat === 'hours') && (
            <Pick
              label={t('schedules.form.interval')}
              value={form.every}
              options={steps.map((n) => [n, t(`schedules.describe.${form.repeat as 'minutes' | 'hours'}`, { count: n })])}
              onChange={(value) => update({ every: Number(value) })}
            />
          )}
          {(form.repeat === 'daily' || form.repeat === 'weekly' || form.repeat === 'monthly') && (
            <div className="cb-row">
              {form.repeat === 'weekly' && (
                <div className="cb-row__grow">
                  <Pick
                    label={t('schedules.form.weekday')}
                    value={form.weekday}
                    options={(firstWeekday ? [1, 2, 3, 4, 5, 6, 0] : [0, 1, 2, 3, 4, 5, 6]).map((d) => [d, weekdayName(d, lang)])}
                    onChange={(value) => update({ weekday: Number(value) })}
                  />
                </div>
              )}
              {form.repeat === 'monthly' && (
                <div className="cb-row__grow">
                  <Pick
                    label={t('schedules.form.monthday')}
                    value={form.monthday}
                    options={Array.from({ length: 31 }, (_, i) => [i + 1, String(i + 1)])}
                    onChange={(value) => update({ monthday: Number(value) })}
                  />
                </div>
              )}
              <div className="cb-row__grow">
                <Field label={t('schedules.form.time')}>
                  <input type="time" className="cb-input" value={form.time} onChange={(e) => update({ time: e.target.value })} />
                </Field>
              </div>
            </div>
          )}
          {form.repeat === 'cron' && (
            <Field label={t('schedules.form.cron')}>
              <input className="cb-input cb-mono" autoComplete="off" spellCheck={false} placeholder="0 9 * * 1-5" value={form.cron} onChange={(e) => update({ cron: e.target.value })} />
              <small>{t('schedules.form.cronHint')}</small>
            </Field>
          )}
        </>
      )}
      <Pick label={t('schedules.form.timezone')} value={form.timezone} options={timeZones(form.timezone).map((z) => [z, z])} onChange={(timezone) => update({ timezone })} />
      {preview.error && <p role="alert" className="cb-error">{preview.error}</p>}
      {preview.next && (
        <div className="cb-preview">
          <span>{t('schedules.form.nextRuns')}</span>
          {preview.next.map((iso) => (
            <span key={iso}>{formatMoment(iso, lang, form.timezone)}</span>
          ))}
        </div>
      )}
    </>
  );
}

function Outcome({ result }: { result: TestResult }) {
  const { t } = useTranslation();
  const { lang } = useLocale();
  const ref = useRef<HTMLElement>(null);
  // Braces: newer browsers return a promise here, which React would take for a cleanup.
  useEffect(() => {
    ref.current?.scrollIntoView({ block: 'nearest' });
  }, [result]);
  return (
    <section ref={ref} className="cb-run cb-test" role="status" aria-label={t('schedules.form.testResult')}>
      <div className="cb-row">
        <b>{t('schedules.form.testResult')}</b>
        <RunPill status={result.status} />
        <small className="cb-muted">
          {[
            result.exit_code !== null ? t('schedules.history.exitCode', { code: result.exit_code }) : null,
            result.http_status !== null ? `HTTP ${result.http_status}` : null,
            t('schedules.history.seconds', { value: (result.duration_ms / 1000).toLocaleString(lang, { maximumFractionDigits: 1 }) }),
          ]
            .filter(Boolean)
            .join(' · ')}
        </small>
      </div>
      {result.error && <p className="cb-run__error">{result.error}</p>}
      {result.output && <pre className="cb-output" tabIndex={0}>{result.output}</pre>}
    </section>
  );
}

function Editor({ docKey, original }: { docKey: string; original: Schedule | null }) {
  const { t } = useTranslation();
  const { lang } = useLocale();
  const navigate = useNavigate();
  const errMsg = useScheduleError();
  const { close } = useDocTabs();
  const [initial] = useState(() => (original ? formFrom(original) : newForm()));
  const [form, setForm] = useState<ScheduleForm>(initial);
  const [busy, setBusy] = useState<'save' | 'test'>();
  const [error, setError] = useState<string>();
  const [result, setResult] = useState<TestResult>();
  const [root, setRoot] = useState<HTMLDivElement | null>(null);
  const { overlay, width, resizer } = useSidePanel(root);
  const update: Update = (patch) => setForm((f) => ({ ...f, ...patch }));
  useUnsaved(docDraftKey(docKey), JSON.stringify(form) !== JSON.stringify(initial));

  const unchanged = original !== null && Object.keys(updatePayload(form, original)).length === 0;
  const canSave = !unchanged && formProblem(form, original) === null;
  const canTest = formProblem(form, original, true) === null;

  const leave = (to: string) => {
    close(docKey);
    navigate(to);
  };
  const save = async (e: FormEvent) => {
    e.preventDefault();
    if (!canSave || busy) return;
    setBusy('save');
    setError(undefined);
    try {
      const saved = original ? await updateSchedule(original.id, updatePayload(form, original)) : await createSchedule(createPayload(form));
      leave(`${PANEL_PATH}?open=${saved.id}`);
    } catch (err) {
      setError(errMsg(err));
      setBusy(undefined);
    }
  };
  const test = async () => {
    setBusy('test');
    setError(undefined);
    setResult(undefined);
    try {
      setResult(await testSchedule(testPayload(form, original)));
    } catch (err) {
      setError(errMsg(err));
    } finally {
      setBusy(undefined);
    }
  };

  const timeout = form.timeout ?? DEFAULT_TIMEOUT[form.kind];
  const duration = (value: number) => {
    const [amount, unit] = value >= 3600 && value % 3600 === 0 ? [value / 3600, 'hour'] : value >= 60 && value % 60 === 0 ? [value / 60, 'minute'] : [value, 'second'];
    return new Intl.NumberFormat(lang, { style: 'unit', unit, unitDisplay: 'long' }).format(amount);
  };
  const timeouts = TIMEOUTS.includes(timeout) ? TIMEOUTS : [...TIMEOUTS, timeout].sort((a, b) => a - b);

  return (
    <div ref={setRoot} className="cb-split cb-reader" data-overlay={overlay || undefined}>
      <form className="cb-reader__body" onSubmit={save}>
        <article className="cb-reader__main" aria-label={original?.name ?? t('schedules.newTitle')}>
          <div className="cb-readbar" data-editing>
            <span className="cb-muted">{original ? t('schedules.editTitle') : t('schedules.newTitle')}</span>
            <div className="cb-readbar__end">
              <Button disabled={busy === 'save'} onClick={() => leave(PANEL_PATH)}>{t('schedules.cancel')}</Button>
              <Button disabled={!!busy || !canTest} onClick={() => void test()}>
                <Play size={15} aria-hidden /> {busy === 'test' ? t('schedules.testing') : t('schedules.test')}
              </Button>
              <Button variant="primary" type="submit" disabled={!!busy || !canSave}>
                {busy === 'save' ? t('schedules.saving') : original ? t('schedules.save') : t('schedules.create')}
              </Button>
            </div>
          </div>

          <div className="cb-column cb-form">
            {error && <p role="alert" className="cb-error">{error}</p>}
            <Field label={t('schedules.form.name')}>
              <input autoFocus={!original} required maxLength={100} className="cb-input" value={form.name} onChange={(e) => update({ name: e.target.value })} />
            </Field>
            <div className="cb-field">
              <span>{t('schedules.form.what')}</span>
              <div className="cb-narrow">
                {/* What a saved one does cannot change. */}
                <Choice<Kind>
                  label={t('schedules.form.what')}
                  value={form.kind}
                  disabled={original !== null}
                  options={[['webhook', t('schedules.form.webhook')], ['command', t('schedules.form.commandKind')]]}
                  onChange={(kind) => update({ kind, timeout: null })}
                />
              </div>
            </div>
            {form.kind === 'webhook' ? (
              <>
                <div className="cb-row">
                  <div className="cb-method">
                    <Pick label={t('schedules.form.method')} value={form.method} options={METHODS.map((m) => [m, m])} onChange={(m) => update({ method: m as Method })} />
                  </div>
                  <div className="cb-row__grow">
                    <Field label={t('schedules.form.url')}>
                      <input type="url" className="cb-input cb-mono" autoComplete="off" spellCheck={false} placeholder="https://" value={form.url} onChange={(e) => update({ url: e.target.value })} />
                    </Field>
                  </div>
                </div>
                <Headers form={form} original={original} update={update} />
                <Field label={t('schedules.form.body')}>
                  <textarea className="cb-input cb-mono" rows={12} spellCheck={false} value={form.body} onChange={(e) => update({ body: e.target.value })} />
                </Field>
              </>
            ) : (
              <CommandFields form={form} update={update} />
            )}
            {result && <Outcome result={result} />}
          </div>
          <Credits className="cb-credits" />
        </article>

        <aside className="cb-docside" aria-label={t('schedules.form.settings')} style={overlay ? undefined : { width }}>
          {resizer}
          <div className="cb-docside__scroll">
            <section>
              <h3>{t('schedules.form.when')}</h3>
              <When form={form} update={update} />
            </section>
            <section>
              <h3>{t('schedules.form.execution')}</h3>
              {form.kind === 'webhook' && (
                <Pick
                  label={t('schedules.form.retry')}
                  value={form.retries}
                  options={RETRIES.map((n) => [n, n ? t('schedules.form.times', { count: n }) : t('schedules.form.noRetry')])}
                  onChange={(value) => update({ retries: Number(value) })}
                />
              )}
              <Pick label={t('schedules.form.timeout')} value={timeout} options={timeouts.map((s) => [s, duration(s)])} onChange={(value) => update({ timeout: Number(value) })} />
            </section>
          </div>
        </aside>
      </form>
    </div>
  );
}

export function ScheduleTab({ docKey }: { docKey: string }) {
  const { t } = useTranslation();
  const errMsg = useScheduleError();
  const { docs, update, close } = useDocTabs();
  const ref = docs[docKey]?.ref;
  const isNew = ref === 'new';
  const [schedule, setSchedule] = useState<Schedule | null>(null);
  const [problem, setProblem] = useState<string>();

  const load = () => {
    if (!ref || isNew) return () => undefined;
    let cancelled = false;
    setProblem(undefined);
    getSchedule(ref).then(
      (s) => !cancelled && setSchedule(s),
      (e) => !cancelled && setProblem(errMsg(e)),
    );
    return () => {
      cancelled = true;
    };
  };
  useEffect(load, [ref]); // eslint-disable-line react-hooks/exhaustive-deps
  // The tab is named after what it holds, in the language on view.
  const title = isNew ? t('schedules.newTitle') : schedule?.name;
  useEffect(() => {
    if (title) update(docKey, { title });
  }, [title]); // eslint-disable-line react-hooks/exhaustive-deps

  if (isNew) return <Editor docKey={docKey} original={null} />;
  if (schedule) return <Editor docKey={docKey} original={schedule} />;
  return (
    <div className="cb-split cb-reader">
      <div className="cb-reader__notice">
        {problem ? (
          <>
            <h1>{problem}</h1>
            <div className="cb-reader__actions">
              <Button onClick={load}>{t('schedules.retry')}</Button>
              <Button onClick={() => close(docKey)}>{t('schedules.closeTab')}</Button>
            </div>
          </>
        ) : (
          <Skeleton rows={6} />
        )}
      </div>
    </div>
  );
}
