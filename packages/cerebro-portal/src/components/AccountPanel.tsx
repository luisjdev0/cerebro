// The side panel of a connected account: which calendars come from it, synchronize, sign in again or
// disconnect it.
import { useState } from 'react';
import { RefreshCw, Trash2 } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { Button } from 'tabdeck-ui';
import { disconnect, syncConnection, type Connection } from '../lib/calendarSync';
import { useCalendarError } from './calendarParts';
import { Confirm, Facts } from './parts';
import { PanelFrame } from './SplitView';

export function AccountPanel({ connection, pending, onClose, onChoose, onChanged, onRemoved }: {
  connection: Connection;
  /** Changes of its calendars not sent yet. */
  pending: number;
  onClose: () => void;
  onChoose: () => void;
  onChanged: () => void;
  onRemoved: () => void;
}) {
  const { t } = useTranslation();
  const errMsg = useCalendarError();
  const provider = t(`calendar.provider.${connection.provider}`);
  const [busy, setBusy] = useState<'sync' | 'remove'>();
  const [error, setError] = useState<string>();
  const [asking, setAsking] = useState(false);
  const reauth = connection.status === 'reauth';

  const sync = async () => {
    setBusy('sync');
    setError(undefined);
    try {
      await syncConnection(connection.id);
      onChanged();
    } catch (e) {
      setError(errMsg(e));
    }
    setBusy(undefined);
  };
  const remove = async () => {
    setBusy('remove');
    setError(undefined);
    try {
      await disconnect(connection.id);
      setAsking(false);
      onRemoved();
    } catch (e) {
      setAsking(false);
      setError(errMsg(e));
      setBusy(undefined);
    }
  };

  return (
    <PanelFrame title={connection.account} onClose={onClose}>
      <Facts
        rows={[
          [t('calendar.connections.columns.provider'), provider],
          ...(connection.server_host ? [[t('calendar.connections.host'), connection.server_host] as [string, string]] : []),
          [t('calendar.connections.columns.calendars'), String(connection.calendars)],
        ]}
      />
      {reauth && <p role="alert" className="cb-warn">{t('calendar.connections.reauth', { account: connection.account })}</p>}
      {connection.error && !reauth && <p role="alert" className="cb-warn">{connection.error}</p>}
      <div className="cb-buttons">
        <Button variant={reauth ? 'primary' : undefined} onClick={onChoose}>
          {reauth ? t('calendar.connections.connectAgain') : t('calendar.connections.choose')}
        </Button>
        {!reauth && connection.calendars > 0 && (
          <Button disabled={!!busy} onClick={() => void sync()}>
            <RefreshCw size={15} aria-hidden /> {busy === 'sync' ? t('calendar.connections.syncing') : t('calendar.connections.syncNow')}
          </Button>
        )}
      </div>
      {error && <p role="alert" className="cb-error">{error}</p>}
      <div className="cb-danger-zone">
        <button type="button" className="cb-outline cb-outline--danger" disabled={!!busy} onClick={() => setAsking(true)}>
          <Trash2 size={15} aria-hidden /> {t('calendar.connections.disconnect')}
        </button>
      </div>
      <Confirm
        open={asking}
        onOpenChange={setAsking}
        title={t('calendar.connections.disconnectTitle', { account: connection.account })}
        description={`${t('calendar.connections.disconnectDesc', { provider })}${pending ? ` ${t('calendar.connections.lost', { count: pending })}` : ''}`}
        confirmLabel={t('calendar.connections.disconnect')}
        cancelLabel={t('calendar.cancel')}
        isPending={busy === 'remove'}
        onConfirm={() => void remove()}
      />
    </PanelFrame>
  );
}
