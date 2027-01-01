// `/calendar/connect`: where a provider sign-in ends. It attaches the account with the session of whoever
// is here, then goes on to choosing its calendars. Signed out, it waits for the sign-in.
import { useEffect, useState } from 'react';
import { Link, Navigate, useNavigate } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { ApiError } from '../lib/api';
import { useAuth } from '../lib/auth';
import { connectUrl, CONNECTIONS_PATH } from '../lib/calendar';
import { clearReturn, completeOAuth, readReturn, RETURN_PATH, type Connection } from '../lib/calendarSync';
import { useCalendarError } from './calendarParts';

// A code works once: a screen drawn twice must not send it twice.
let sending: { state: string; promise: Promise<Connection> } | null = null;

export function ConnectReturn() {
  const { t } = useTranslation();
  const { session } = useAuth();
  const navigate = useNavigate();
  const errMsg = useCalendarError();
  const [found] = useState(() => readReturn());
  const [failure, setFailure] = useState<string>();
  const refused = !!found && !found.code;

  useEffect(() => {
    if (!session || !found) return;
    if (!found.code || !found.state) {
      clearReturn();
      return;
    }
    const { code, state } = found;
    if (sending?.state !== state) sending = { state, promise: completeOAuth({ code, state }) };
    let cancelled = false;
    sending.promise.then(
      (connection) => {
        clearReturn();
        if (!cancelled) navigate(connectUrl(connection.id), { replace: true, state: { docTitle: t('calendar.connections.connect') } });
      },
      (e) => {
        // The session ran out: signing in brings the person back here with the same code.
        if (e instanceof ApiError && e.status === 401) {
          sending = null;
          return;
        }
        clearReturn();
        if (!cancelled) setFailure(errMsg(e));
      },
    );
    return () => {
      cancelled = true;
    };
  }, [session?.name, found]); // eslint-disable-line react-hooks/exhaustive-deps

  if (!session) return <Navigate to="/login" replace state={{ from: RETURN_PATH }} />;
  if (!found) return <Navigate to={CONNECTIONS_PATH} replace />;
  const problem = refused ? t('calendar.connections.refused') : failure;
  return (
    <main className="cb-return">
      {problem ? (
        <>
          <h1>{t('calendar.connections.returnFailed')}</h1>
          <p role="alert">{problem}</p>
          <Link className="cb-open" to={CONNECTIONS_PATH}>{t('calendar.connections.back')}</Link>
        </>
      ) : (
        <p role="status">{t('calendar.connections.finishing')}</p>
      )}
    </main>
  );
}
