// The devices that read and change the person's calendars over CalDAV. A row opens its panel at the side.
import { useCallback, useEffect, useState } from 'react';
import { Plus } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { Button } from 'tabdeck-ui';
import { Table, type TableColumn } from 'tabdeck-ui/data';
import { DevicePanel, NewDevicePanel } from '../components/DevicePanels';
import { useShortDate } from '../components/dates';
import { Skeleton } from '../components/listParts';
import { focusHeading, SplitView, type Panel } from '../components/SplitView';
import { useColumnLayout } from '../components/useColumnLayout';
import { useSheetParam } from '../components/useSheetParam';
import { ApiError } from '../lib/api';
import { ago } from '../lib/calendar';
import { listDevices, type Device, type DeviceList } from '../lib/devices';
import { useLocale } from '../lib/i18n';
import { useIntent } from '../lib/intents';

export function Devices() {
  const { t } = useTranslation();
  const { lang } = useLocale();
  const shortDate = useShortDate();
  const [openId, setOpenId] = useSheetParam('open');
  const layout = useColumnLayout('cerebro.devices.columns');
  const [devices, setDevices] = useState<DeviceList | null>(null);
  /** The master user and limited sign-ins cannot have app passwords; anything else is a failed load. */
  const [problem, setProblem] = useState<'refused' | 'failed'>();

  const reload = useCallback(
    () =>
      listDevices().then(
        (list) => {
          setDevices(list);
          setProblem(undefined);
        },
        (e) => setProblem(e instanceof ApiError && e.status === 403 ? 'refused' : 'failed'),
      ),
    [],
  );
  useEffect(() => void reload(), [reload]);
  useIntent('devices', () => setTimeout(() => setOpenId('new')));

  const device = devices?.items.find((d) => d.id === openId);
  const panel: Panel | null =
    openId === 'new'
      ? {
          key: 'new',
          label: t('calendar.devices.connect'),
          url: true,
          form: true,
          content: <NewDevicePanel onClose={() => setOpenId(null)} onCreated={() => void reload()} />,
        }
      : device
        ? {
            key: device.id,
            label: device.name,
            url: true,
            content: (
              <DevicePanel
                key={device.id}
                device={device}
                username={devices!.username}
                onClose={() => setOpenId(null)}
                onRevoked={() => {
                  setOpenId(null);
                  void reload().then(focusHeading);
                }}
              />
            ),
          }
        : null;

  const columns: TableColumn<Device>[] = [
    { key: 'name', header: t('calendar.devices.device'), flexible: true, minWidth: 180, card: 'title', render: (d) => <span className="cb-clip">{d.name}</span> },
    { key: 'created', header: t('calendar.devices.created'), minWidth: 120, render: (d) => shortDate(d.created_at) },
    { key: 'used', header: t('calendar.devices.lastUsed'), minWidth: 120, render: (d) => (d.last_used_at ? ago(d.last_used_at, lang) : t('calendar.devices.never')) },
  ];
  const toggle = (id: string) => setOpenId(openId === id ? null : id);

  return (
    <SplitView panel={panel} onClose={() => setOpenId(null)}>
      <header className="cb-head">
        <div>
          <h1 tabIndex={-1}>{t('nav.devices')}</h1>
          <p>{t('calendar.devices.lead')}</p>
        </div>
        {problem !== 'refused' && (
          <div className="cb-head__end">
            {layout.resetButton}
            <Button variant="primary" onClick={() => toggle('new')}>
              <Plus size={15} aria-hidden /> {t('calendar.devices.connect')}
            </Button>
          </div>
        )}
      </header>

      {problem === 'refused' ? (
        <p className="cb-note">{t('calendar.devices.noAccount')}</p>
      ) : (
        <Table
          className="cb-table"
          label={t('nav.devices')}
          rows={devices?.items ?? []}
          getRowKey={(d) => d.id}
          rowLabel={(d) => d.name}
          selectedKey={device?.id}
          onRowSelect={(d) => toggle(d.id)}
          empty={devices === null && !problem ? <Skeleton rows={3} /> : t(problem ? 'calendar.devices.loadError' : 'calendar.devices.empty')}
          columns={columns}
          {...layout.tableProps(columns.map((column) => column.key))}
        />
      )}
    </SplitView>
  );
}
