// "See cerebro in your other calendar": the person's subscription link and what it holds.
import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Button } from 'tabdeck-ui';
import { ApiError } from '../lib/api';
import { useAuth } from '../lib/auth';
import { deleteFeed, feedLink, getFeed, maskedLink, putFeed, rotateFeed, type Feed, type Source } from '../lib/calendar';
import { copyText } from '../lib/clipboard';
import { useCalendarError } from './calendarParts';
import { Confirm } from './parts';

const CHOICES: [key: string, sources: Source[]][] = [
  ['event', ['event']],
  ['external', ['external']],
  ['task', ['task']],
  ['project', ['project', 'stage']],
  ['hook', ['hook']],
];

export function FeedSection() {
  const { t } = useTranslation();
  const { isAdmin } = useAuth();
  const errMsg = useCalendarError();
  const [feed, setFeed] = useState<Feed | null>(null);
  /** Why this account cannot have or manage a link: nothing else is offered then. */
  const [refused, setRefused] = useState<string>();
  const [error, setError] = useState<string>();
  const [busy, setBusy] = useState(false);
  const [copied, setCopied] = useState(false);
  const [asking, setAsking] = useState<'rotate' | 'off' | null>(null);

  const fail = (e: unknown) => {
    if (e instanceof ApiError && e.status === 403) {
      if (/user account/.test(e.message)) return setRefused(t('calendar.feed.noAccount'));
      if (/limited/.test(e.message)) return setRefused(t('calendar.feed.narrowed'));
    }
    setError(errMsg(e));
  };
  const load = () => {
    setError(undefined);
    getFeed().then(setFeed, fail);
  };
  useEffect(load, []); // eslint-disable-line react-hooks/exhaustive-deps

  const act = async (action: () => Promise<Feed>) => {
    setBusy(true);
    setError(undefined);
    setCopied(false);
    try {
      setFeed(await action());
    } catch (e) {
      fail(e);
    }
    setAsking(null);
    setBusy(false);
  };
  const turnOff = () =>
    act(async () => {
      await deleteFeed();
      return getFeed();
    });

  const link = feed?.enabled ? feedLink(feed, window.location.origin) : '';
  const has = (sources: Source[]) => sources.every((s) => feed!.sources.includes(s));
  const toggle = (sources: Source[]) => {
    const next = has(sources) ? feed!.sources.filter((s) => !sources.includes(s)) : [...new Set([...feed!.sources, ...sources])];
    void act(() => putFeed({ sources: next }));
  };
  const copy = async () => {
    setCopied(await copyText(link));
  };

  return (
    <section className="cb-feed">
      <h2>{t('calendar.feed.title')}</h2>
      <p className="cb-muted">{t('calendar.feed.lead')}</p>
      {refused ? (
        <p className="cb-note">{refused}</p>
      ) : (
        <>
          {error && (
            <p role="alert" className="cb-error">
              {error} {!feed && <button type="button" className="cb-link" onClick={load}>{t('calendar.retry')}</button>}
            </p>
          )}
          {feed && !feed.enabled && (
            <div className="cb-buttons">
              <Button disabled={busy} onClick={() => void act(() => putFeed({}))}>{t('calendar.feed.create')}</Button>
            </div>
          )}
          {feed?.enabled && (
            <>
              <div className="cb-feed__link">
                <input className="cb-input" readOnly aria-label={t('calendar.feed.link')} value={maskedLink(link)} />
                <Button onClick={() => void copy()}>{copied ? t('calendar.feed.copied') : t('calendar.feed.copy')}</Button>
                <Button disabled={busy} onClick={() => setAsking('rotate')}>{t('calendar.feed.rotate')}</Button>
                <button type="button" className="cb-outline cb-outline--danger" disabled={busy} onClick={() => setAsking('off')}>{t('calendar.feed.off')}</button>
              </div>
              <fieldset className="cb-feed__sources" disabled={busy}>
                <legend className="sr-only">{t('calendar.feed.includes')}</legend>
                {CHOICES.filter(([key]) => key !== 'hook' || isAdmin).map(([key, sources]) => (
                  <label key={key} className="cb-check">
                    <input type="checkbox" checked={has(sources)} onChange={() => toggle(sources)} />
                    {t(`calendar.feed.sources.${key}`)}
                  </label>
                ))}
              </fieldset>
            </>
          )}
        </>
      )}
      <Confirm
        open={asking !== null}
        onOpenChange={(open) => !open && setAsking(null)}
        title={t(asking === 'off' ? 'calendar.feed.offTitle' : 'calendar.feed.rotateTitle')}
        description={t(asking === 'off' ? 'calendar.feed.offDesc' : 'calendar.feed.rotateDesc')}
        confirmLabel={t(asking === 'off' ? 'calendar.feed.off' : 'calendar.feed.rotate')}
        cancelLabel={t('calendar.cancel')}
        isPending={busy}
        onConfirm={() => void (asking === 'off' ? turnOff() : act(rotateFeed))}
      />
    </section>
  );
}
