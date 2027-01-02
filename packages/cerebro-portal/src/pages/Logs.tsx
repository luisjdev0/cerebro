import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { Check, Copy, Download, RefreshCw, Search } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { Button } from 'tabdeck-ui';
import { Switch, useAdminError } from '../components/adminUi';
import { SplitView } from '../components/SplitView';
import { useAuth } from '../lib/auth';
import { copyText } from '../lib/clipboard';
import { LOG_SOURCES, lineToText, type LogLine, type LogSource } from '../lib/logs';

const LIVE_MS = 5000;

function download(name: string, text: string) {
  const url = URL.createObjectURL(new Blob([text], { type: 'text/plain;charset=utf-8' }));
  const a = document.createElement('a');
  a.href = url;
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function Head({ children }: { children?: ReactNode }) {
  const { t } = useTranslation();
  return (
    <header className="cb-head">
      <div>
        <h1 tabIndex={-1}>{t('nav.logs')}</h1>
        <p>{t('admin.logs.description')}</p>
      </div>
      <div className="cb-head__end">{children}</div>
    </header>
  );
}

function LogView({ source, sources }: { source: LogSource; sources: ReactNode }) {
  const { t } = useTranslation();
  const errMsg = useAdminError();
  const [lines, setLines] = useState<LogLine[] | null>(null);
  const [next, setNext] = useState<string | null>(null);
  const [error, setError] = useState<string>();
  const [loadingMore, setLoadingMore] = useState(false);
  const [live, setLive] = useState(false);
  const [copied, setCopied] = useState(false);
  const [q, setQ] = useState('');
  const known = useRef(new Set<string>());

  const refresh = useCallback(async () => {
    try {
      const page = await source.fetch();
      setError(undefined);
      setLines((prev) => {
        if (prev === null) {
          known.current = new Set(page.lines.map((l) => l.key));
          setNext(page.next);
          return page.lines;
        }
        const fresh = page.lines.filter((l) => !known.current.has(l.key)); // newer than anything we hold
        fresh.forEach((l) => known.current.add(l.key));
        return fresh.length ? [...fresh, ...prev] : prev;
      });
    } catch (e) {
      setError(errMsg(e));
      setLines((prev) => prev ?? []);
    }
  }, [source]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => void refresh(), [refresh]);

  useEffect(() => {
    if (!live) return;
    const id = window.setInterval(() => void refresh(), LIVE_MS);
    return () => window.clearInterval(id);
  }, [live, refresh]);

  useEffect(() => {
    if (!copied) return;
    const id = window.setTimeout(() => setCopied(false), 1800);
    return () => window.clearTimeout(id);
  }, [copied]);

  const more = async () => {
    if (!next) return;
    setLoadingMore(true);
    try {
      const page = await source.fetch(next);
      const older = page.lines.filter((l) => !known.current.has(l.key));
      older.forEach((l) => known.current.add(l.key));
      setLines((prev) => [...(prev ?? []), ...older]);
      setNext(page.next);
    } catch (e) {
      setError(errMsg(e));
    } finally {
      setLoadingMore(false);
    }
  };

  const shown = useMemo(() => {
    const needle = q.trim().toLowerCase();
    return needle ? (lines ?? []).filter((l) => lineToText(l).toLowerCase().includes(needle)) : (lines ?? []);
  }, [lines, q]);
  const plain = useMemo(() => shown.map(lineToText).join('\n'), [shown]);

  return (
    <>
      <Head>
        <Button variant="secondary" disabled={shown.length === 0} onClick={() => void copyText(plain).then((ok) => setCopied(ok))}>
          {copied ? <Check size={15} aria-hidden /> : <Copy size={15} aria-hidden />} {t(copied ? 'admin.logs.copied' : 'admin.logs.copy')}
        </Button>
        <Button variant="secondary" disabled={shown.length === 0} onClick={() => download(`cerebro-${source.id}.log`, plain + '\n')}>
          <Download size={15} aria-hidden /> {t('admin.logs.download')}
        </Button>
      </Head>

      <div className="cb-toolbar">
        {sources}
        <label className="cb-search cb-search--grow">
          <Search size={15} aria-hidden />
          <input type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder={t('admin.logs.filter')} aria-label={t('admin.logs.filter')} />
        </label>
        <span className="cb-check">
          <Switch checked={live} label={t('admin.logs.live')} onChange={setLive} />
          <span aria-hidden>{t('admin.logs.live')}</span>
        </span>
        <Button variant="secondary" onClick={() => void refresh()}>
          <RefreshCw size={15} aria-hidden /> {t('admin.logs.refresh')}
        </Button>
      </div>

      {error && <p role="alert" className="cb-error">{error}</p>}

      <div className="cb-console" role="log" tabIndex={0} aria-label={t(`admin.logs.sources.${source.id}`)}>
        {lines === null ? (
          <p className="cb-muted">…</p>
        ) : shown.length === 0 ? (
          <p className="cb-muted">{t(lines.length === 0 ? 'admin.logs.empty' : 'admin.logs.noMatch')}</p>
        ) : (
          shown.map((l) => (
            <div key={l.key}>
              <span>{l.at}</span>
              {l.text}
            </div>
          ))
        )}
        {next && !q && (
          <button type="button" className="cb-link" disabled={loadingMore} onClick={() => void more()}>
            {loadingMore ? '…' : t('admin.logs.older')}
          </button>
        )}
      </div>
      <p className="cb-muted cb-legend">
        {t('admin.logs.count', { count: shown.length })} · {t('admin.logs.hint')}
      </p>
    </>
  );
}

export function Logs() {
  const { t } = useTranslation();
  const { canSee } = useAuth();
  const sources = LOG_SOURCES.filter((s) => canSee(s.module));
  const [active, setActive] = useState(sources[0]?.id ?? '');
  const source = sources.find((s) => s.id === active) ?? sources[0];

  return (
    <SplitView panel={null} onClose={() => {}}>
      {source ? (
        <LogView
          key={source.id}
          source={source}
          sources={
            <div className="cb-seg" role="group" aria-label={t('admin.logs.module')}>
              {sources.map((s) => (
                <button key={s.id} type="button" aria-pressed={source.id === s.id} onClick={() => setActive(s.id)}>
                  {t(`admin.logs.sources.${s.id}`)}
                </button>
              ))}
            </div>
          }
        />
      ) : (
        <>
          <Head />
          <p className="cb-muted">{t('admin.logs.empty')}</p>
        </>
      )}
    </SplitView>
  );
}
