// The side panels of the Devices screen: connect one (which shows its app password, once) and one that is
// connected, to revoke it.
import { useState, type FormEvent } from 'react';
import { Trash2 } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { Button } from 'tabdeck-ui';
import { ApiError } from '../lib/api';
import { ago } from '../lib/calendar';
import { copyText } from '../lib/clipboard';
import { createDevice, davAddress, revokeDevice, type Device, type NewDevice } from '../lib/devices';
import { useLocale } from '../lib/i18n';
import { useCalendarError } from './calendarParts';
import { useDateTime } from './dates';
import { Confirm, Facts } from './parts';
import { PanelFrame } from './SplitView';

function CopyField({ label, value }: { label: string; value: string }) {
  const { t } = useTranslation();
  const [copied, setCopied] = useState(false);
  return (
    <div className="cb-field">
      <span>{label}</span>
      <div className="cb-copy">
        <input className="cb-input cb-mono" readOnly aria-label={label} value={value} onFocus={(e) => e.target.select()} />
        <Button aria-label={`${t('calendar.devices.copy')}: ${label}`} onClick={() => void copyText(value).then(setCopied)}>
          {copied ? t('calendar.devices.copied') : t('calendar.devices.copy')}
        </Button>
      </div>
    </div>
  );
}

/** The password lives only in this component: no draft, no storage, no address. Closing loses it. */
export function NewDevicePanel({ onClose, onCreated }: { onClose: () => void; onCreated: () => void }) {
  const { t } = useTranslation();
  const errMsg = useCalendarError();
  const [name, setName] = useState('');
  const [includeDates, setIncludeDates] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();
  const [created, setCreated] = useState<NewDevice>();

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (!name.trim()) return;
    setBusy(true);
    setError(undefined);
    try {
      setCreated(await createDevice({ name: name.trim(), include_dates: includeDates }));
      onCreated();
    } catch (err) {
      setError(err instanceof ApiError && err.status === 409 ? t('calendar.devices.limit') : errMsg(err));
    }
    setBusy(false);
  };

  if (created) {
    const address = davAddress(created.server_url, window.location.origin);
    return (
      <PanelFrame title={created.name} onClose={onClose} footer={<Button variant="primary" onClick={onClose}>{t('calendar.devices.done')}</Button>}>
        <p className="cb-warn" role="status">{t('calendar.devices.once')}</p>
        {!address.secure && <p className="cb-warn">{t('calendar.devices.insecure')}</p>}
        <CopyField label={t('calendar.devices.server')} value={address.server} />
        <CopyField label={t('calendar.devices.user')} value={created.username} />
        <CopyField label={t('calendar.devices.password')} value={created.password} />
        <h3>{t('calendar.devices.iphone')}</h3>
        <ol className="cb-steps">
          {['1', '2', '3'].map((step) => (
            <li key={step}>{t(`calendar.devices.steps.${step}`)}</li>
          ))}
        </ol>
        <p className="cb-muted cb-break">{t('calendar.devices.others', { url: address.url })}</p>
      </PanelFrame>
    );
  }

  return (
    <PanelFrame
      title={t('calendar.devices.connect')}
      onClose={onClose}
      footer={
        <>
          <Button variant="secondary" disabled={busy} onClick={onClose}>{t('calendar.cancel')}</Button>
          <Button variant="primary" type="submit" form="new-device-form" disabled={busy || !name.trim()}>
            {busy ? t('calendar.devices.creating') : t('calendar.create')}
          </Button>
        </>
      }
    >
      <form id="new-device-form" className="cb-form" onSubmit={submit}>
        <label className="cb-field">
          <span>{t('calendar.devices.name')}</span>
          <input data-autofocus required maxLength={100} autoComplete="off" className="cb-input" value={name} onChange={(e) => setName(e.target.value)} />
          <small>{t('calendar.devices.nameHint')}</small>
        </label>
        <label className="cb-check">
          <input type="checkbox" checked={includeDates} onChange={(e) => setIncludeDates(e.target.checked)} />
          {t('calendar.devices.includeDates')}
        </label>
        {error && <p role="alert" className="cb-error">{error}</p>}
      </form>
    </PanelFrame>
  );
}

export function DevicePanel({ device, username, onClose, onRevoked }: {
  device: Device;
  username: string;
  onClose: () => void;
  onRevoked: () => void;
}) {
  const { t } = useTranslation();
  const { lang } = useLocale();
  const errMsg = useCalendarError();
  const dateTime = useDateTime();
  const [asking, setAsking] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();

  const revoke = async () => {
    setBusy(true);
    setError(undefined);
    try {
      await revokeDevice(device.id);
      onRevoked();
    } catch (err) {
      setError(errMsg(err));
      setBusy(false);
    }
    setAsking(false);
  };

  return (
    <PanelFrame title={device.name} onClose={onClose}>
      <Facts
        rows={[
          [t('calendar.devices.created'), dateTime(device.created_at)],
          [t('calendar.devices.lastUsed'), device.last_used_at ? ago(device.last_used_at, lang) : t('calendar.devices.never')],
          [t('calendar.devices.dates'), t(device.include_dates ? 'calendar.devices.yes' : 'calendar.devices.no')],
          [t('calendar.devices.user'), username],
        ]}
      />
      {error && <p role="alert" className="cb-error">{error}</p>}
      <div className="cb-danger-zone">
        <button type="button" className="cb-outline cb-outline--danger" onClick={() => setAsking(true)}>
          <Trash2 size={15} aria-hidden /> {t('calendar.devices.revoke')}
        </button>
      </div>
      <Confirm
        open={asking}
        onOpenChange={setAsking}
        title={t('calendar.devices.revokeTitle', { name: device.name })}
        description={t('calendar.devices.revokeDesc')}
        confirmLabel={t('calendar.devices.revoke')}
        cancelLabel={t('calendar.cancel')}
        isPending={busy}
        onConfirm={() => void revoke()}
      />
    </PanelFrame>
  );
}
