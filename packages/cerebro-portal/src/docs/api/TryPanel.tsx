// "Try it": sends the call to this instance, with the token the reader types.
import { CodeBlock } from '../../components/CodeBlock';
import { useEffect, useRef, useState } from 'react';
import { Eye, EyeOff } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { copyText } from '../../lib/clipboard';
import { isDestructive, type Endpoint, type Parameter } from './model';
import { buildRequest, readResult, toCurl, type Problem, type Request, type Result } from './request';
import { setToken, useToken } from './store';

/** What was typed and answered. It lives with the endpoint's tab, so switching tabs keeps it. */
export function useTryState(endpoint: Endpoint) {
  const [values, setValues] = useState<Record<string, string>>({});
  // Null until edited: the sample then follows the document.
  const [edited, setBody] = useState<string | null>(null);
  const [confirming, setConfirming] = useState<Request | null>(null);
  const [sending, setSending] = useState(false);
  const [result, setResult] = useState<Result | null>(null);
  const [failure, setFailure] = useState<Problem | { kind: 'network' } | null>(null);
  const abort = useRef<AbortController>(null);
  useEffect(() => () => abort.current?.abort(), []);
  const body = edited ?? endpoint.body?.example ?? '';

  const token = useRef('');
  token.current = useToken().trim();

  const send = async (request: Request) => {
    setConfirming(null);
    setSending(true);
    setResult(null);
    setFailure(null);
    abort.current = new AbortController();
    const started = performance.now();
    try {
      const response = await fetch(request.url, {
        method: request.method,
        headers: { ...request.headers, ...(endpoint.auth && token.current ? { Authorization: `Bearer ${token.current}` } : {}) },
        body: request.body,
        cache: 'no-store',
        signal: abort.current.signal,
      });
      setResult(await readResult(response, Math.round(performance.now() - started)));
    } catch {
      setFailure({ kind: 'network' });
    } finally {
      setSending(false);
    }
  };
  return {
    values,
    body,
    setValue: (name: string, value: string) => {
      setValues((current) => ({ ...current, [name]: value }));
      setConfirming(null);
    },
    setBody: (value: string | null) => {
      setBody(value);
      setConfirming(null);
    },
    confirming,
    cancel: () => setConfirming(null),
    sending,
    result,
    failure,
    send,
    submit: () => {
      const built = buildRequest(endpoint, { values, body });
      if ('problem' in built) return setFailure(built.problem);
      setFailure(null);
      if (isDestructive(endpoint)) return setConfirming(built.request);
      void send(built.request);
    },
  };
}

type State = ReturnType<typeof useTryState>;

function Field({ parameter, value, onChange }: { parameter: Parameter; value: string; onChange: (value: string) => void }) {
  const { type } = parameter;
  const choices = type.kind === 'choice' ? type.choices! : type.kind === 'boolean' ? ['true', 'false'] : null;
  return (
    <label className="cb-try__field">
      <span>
        <code>{parameter.name}</code>
        {parameter.required && <b aria-hidden> *</b>}
      </span>
      {choices ? (
        <select value={value} onChange={(e) => onChange(e.target.value)}>
          <option value="">{parameter.fallback ?? ''}</option>
          {choices.map((choice) => (
            <option key={choice} value={choice}>
              {choice}
            </option>
          ))}
        </select>
      ) : (
        <input value={value} required={parameter.required} placeholder={parameter.fallback} autoComplete="off" spellCheck={false} onChange={(e) => onChange(e.target.value)} />
      )}
    </label>
  );
}

/** A link to save a body; its object address lives as long as the link. */
function SaveLink({ blob, name }: { blob: Blob; name: string }) {
  const { t } = useTranslation();
  const [url, setUrl] = useState('');
  useEffect(() => {
    const made = URL.createObjectURL(blob);
    setUrl(made);
    return () => URL.revokeObjectURL(made);
  }, [blob]);
  return (
    <a className="cb-apibutton" href={url} download={name}>
      {t('site.api.save', { name })}
    </a>
  );
}

const size = (bytes: number) => (bytes < 1024 ? `${bytes} B` : bytes < 1024 * 1024 ? `${(bytes / 1024).toFixed(1)} KB` : `${(bytes / 1024 / 1024).toFixed(1)} MB`);

export function TryPanel({ endpoint, state }: { endpoint: Endpoint; state: State }) {
  const { t } = useTranslation();
  const token = useToken();
  const [shown, setShown] = useState(false);
  const [copied, setCopied] = useState(false);
  const { result, failure, confirming } = state;

  const curl = async () => {
    const built = buildRequest(endpoint, { values: state.values, body: state.body });
    // An unfinished form still gives a command, with the path as declared.
    const request: Request = 'request' in built ? built.request : { method: endpoint.method, url: endpoint.url, headers: {} };
    const download = endpoint.responses.some((r) => r.download);
    if (await copyText(toCurl(request, window.location.origin, { auth: endpoint.auth, download }))) {
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1800);
    }
  };

  return (
    <div className="cb-try">
      <h3>{t('site.api.try')}</h3>
      <p className="cb-try__warning">{t('site.api.warning')}</p>
      {endpoint.auth && (
        <div className="cb-try__field">
          <label htmlFor="cb-try-token">{t('site.api.token')}</label>
          <span className="cb-try__token">
            <input
              id="cb-try-token"
              type={shown ? 'text' : 'password'}
              value={token}
              autoComplete="off"
              spellCheck={false}
              data-1p-ignore
              data-lpignore="true"
              onChange={(e) => setToken(e.target.value)}
            />
            <button type="button" aria-label={t(shown ? 'site.api.hideToken' : 'site.api.showToken')} title={t(shown ? 'site.api.hideToken' : 'site.api.showToken')} aria-pressed={shown} onClick={() => setShown(!shown)}>
              {shown ? <EyeOff size={15} aria-hidden /> : <Eye size={15} aria-hidden />}
            </button>
          </span>
          <small>{t('site.api.tokenNote')}</small>
        </div>
      )}
      {endpoint.parameters.map((parameter) => (
        <Field key={parameter.name} parameter={parameter} value={state.values[parameter.name] ?? ''} onChange={(value) => state.setValue(parameter.name, value)} />
      ))}
      {endpoint.body && (
        <div className="cb-try__field">
          <span className="cb-try__row">
            <label htmlFor={`cb-try-body-${endpoint.id}`}>{t('site.api.bodyInput')}</label>
            <button type="button" className="cb-try__link" onClick={() => state.setBody(null)}>
              {t('site.api.reset')}
            </button>
          </span>
          <textarea id={`cb-try-body-${endpoint.id}`} value={state.body} spellCheck={false} rows={Math.min(14, state.body.split('\n').length + 1)} onChange={(e) => state.setBody(e.target.value)} />
        </div>
      )}
      <div className="cb-try__actions">
        <button type="button" className="cb-apibutton cb-apibutton--primary" disabled={state.sending || !!confirming} onClick={state.submit}>
          {t(state.sending ? 'site.api.sending' : 'site.api.send')}
        </button>
        <button type="button" className="cb-apibutton" onClick={() => void curl()}>
          {t(copied ? 'site.api.copied' : 'site.api.curl')}
        </button>
      </div>
      {confirming && (
        <div className="cb-try__confirm" role="alertdialog" aria-label={t('site.api.confirmTitle')}>
          <b>{t('site.api.confirmTitle')}</b>
          <p>{t('site.api.confirmText')}</p>
          <code>
            {confirming.method} {confirming.url}
          </code>
          <div className="cb-try__actions">
            <button type="button" className="cb-apibutton cb-apibutton--danger" onClick={() => void state.send(confirming)}>
              {t('site.api.confirm')}
            </button>
            {/* eslint-disable-next-line jsx-a11y/no-autofocus */}
            <button type="button" className="cb-apibutton" autoFocus onClick={state.cancel}>
              {t('site.api.cancel')}
            </button>
          </div>
        </div>
      )}
      <div aria-live="polite">
        {failure && (
          <p className="cb-try__error">
            {t(`site.api.problem.${failure.kind}`, { name: 'name' in failure ? failure.name : '' })}
          </p>
        )}
        {result && (
          <>
            <h4>
              {t('site.api.response')} <b className={result.status < 400 ? 'cb-try__ok' : 'cb-try__bad'}>{result.status}</b>
              <span>
                {' '}
                · {result.ms} ms · {size(result.size)}
              </span>
            </h4>
            {result.text !== undefined && result.text !== '' && <CodeBlock code={result.text} lang={result.type.includes('json') ? 'json' : ''} />}
            {result.text === '' && <p className="cb-apinote">{t('site.api.empty')}</p>}
            {result.text === undefined && <p className="cb-apinote">{t('site.api.binary', { type: result.type || '?' })}</p>}
            {result.truncated && <p className="cb-apinote">{t('site.api.truncated')}</p>}
            {result.file && <SaveLink blob={result.file.blob} name={result.file.name} />}
          </>
        )}
      </div>
    </div>
  );
}
