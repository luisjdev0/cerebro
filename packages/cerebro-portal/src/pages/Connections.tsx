// The connected calendars as a table (a row opens its panel at the side), the accounts they come from,
// the devices that reach cerebro over CalDAV and the subscription link.
import { useCallback, useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Plus } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { Button } from 'tabdeck-ui';
import { Table, type TableColumn } from 'tabdeck-ui/data';
import { AccountPanel } from '../components/AccountPanel';
import { Dot } from '../components/calendarParts';
import { ConnectionPanel } from '../components/ConnectionPanel';
import { DevicePanel, NewDevicePanel } from '../components/DevicePanels';
import { useShortDate } from '../components/dates';
import { FeedSection } from '../components/FeedSection';
import { Skeleton } from '../components/listParts';
import { focusHeading, SplitView, type Panel } from '../components/SplitView';
import { useColumnLayout } from '../components/useColumnLayout';
import { useSheetParam } from '../components/useSheetParam';
import { ApiError } from '../lib/api';
import { ago, connectUrl, listCalendars, syncState, type CalendarRow } from '../lib/calendar';
import { listConnections, type Connection } from '../lib/calendarSync';
import { listDevices, type Device, type DeviceList } from '../lib/devices';
import { useLocale } from '../lib/i18n';
import { useIntent } from '../lib/intents';

export function Connections() {
  const { t } = useTranslation();
  const { lang } = useLocale();
  const navigate = useNavigate();
  const [rows, setRows] = useState<CalendarRow[] | null>(null);
  const [error, setError] = useState(false);
  const [openId, setOpenId] = useSheetParam('open');
  const layout = useColumnLayout('cerebro.connections.columns');
  const accountLayout = useColumnLayout('cerebro.accounts.columns');
  const [accounts, setAccounts] = useState<Connection[]>([]);
  const deviceLayout = useColumnLayout('cerebro.devices.columns');
  const shortDate = useShortDate();
  const [devices, setDevices] = useState<DeviceList | null>(null);
  /** The master user and limited sign-ins cannot have app passwords; anything else is a failed load. */
  const [devicesProblem, setDevicesProblem] = useState<'refused' | 'failed'>();

  const reloadDevices = useCallback(
    () =>
      listDevices().then(
        (list) => {
          setDevices(list);
          setDevicesProblem(undefined);
        },
        (e) => setDevicesProblem(e instanceof ApiError && e.status === 403 ? 'refused' : 'failed'),
      ),
    [],
  );
  useEffect(() => void reloadDevices(), [reloadDevices]);

  const reload = useCallback(async () => {
    // The master user and limited tokens hold no accounts: that list is just not there for them.
    const found = listConnections().then(setAccounts, () => setAccounts([]));
    await listCalendars().then(
      (list) => {
        setRows(list.filter((c) => c.kind !== 'local'));
        setError(false);
      },
      () => setError(true),
    );
    await found;
  }, []);
  useEffect(() => void reload(), [reload]);

  const connect = (ref?: string) => navigate(connectUrl(ref), { state: { docTitle: t('calendar.connections.connect') } });
  // After the search's own navigation to this screen, which would otherwise take over the new tab.
  useIntent('connections', () => setTimeout(() => connect()));
  const selected = rows?.find((c) => c.id === openId);
  const account = accounts.find((a) => `account:${a.id}` === openId);
  const device = devices?.items.find((d) => `device:${d.id}` === openId);
  const toggleDevice = (id: string) => setOpenId(openId === id ? null : id);
  const failing = rows?.filter((c) => c.sync_error || c.needs_reconnect).length ?? 0;
  const removed = () => {
    setOpenId(null);
    void reload().then(focusHeading);
  };

  const panel: Panel | null = openId === 'device:new'
    ? {
        key: 'device:new',
        label: t('calendar.devices.connect'),
        url: true,
        form: true,
        content: <NewDevicePanel onClose={() => setOpenId(null)} onCreated={() => void reloadDevices()} />,
      }
    : device
    ? {
        key: `device:${device.id}`,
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
              void reloadDevices().then(focusHeading);
            }}
          />
        ),
      }
    : account
    ? {
        key: `account:${account.id}`,
        label: account.account,
        url: true,
        content: (
          <AccountPanel
            key={account.id}
            connection={account}
            pending={rows?.filter((c) => c.connection_id === account.id).reduce((n, c) => n + c.pending_changes, 0) ?? 0}
            onClose={() => setOpenId(null)}
            onChoose={() => connect(account.id)}
            onChanged={() => void reload()}
            onRemoved={removed}
          />
        ),
      }
    : selected
    ? {
        key: `connection:${selected.id}`,
        label: selected.name,
        url: true,
        content: (
          <ConnectionPanel
            // Starts over when what is saved changes.
            key={`${selected.id}:${selected.name}:${selected.color}:${selected.refresh_minutes}:${selected.sync_mode}`}
            calendar={selected}
            onClose={() => setOpenId(null)}
            onChanged={() => void reload()}
            onRemoved={removed}
            onReconnect={() => connect(selected.connection_id ?? undefined)}
          />
        ),
      }
    : null;

  const columns: TableColumn<CalendarRow>[] = [
    {
      key: 'name',
      header: t('calendar.connections.columns.calendar'),
      flexible: true,
      minWidth: 180,
      card: 'title',
      render: (c) => (
        <span className="cb-detail__cal">
          <Dot color={c.color} /> <span className="cb-clip">{c.name}</span>
        </span>
      ),
    },
    { key: 'provider', header: t('calendar.connections.columns.provider'), minWidth: 130, render: (c) => t(`calendar.provider.${c.kind}`) },
    { key: 'sync', header: t('calendar.connections.columns.sync'), minWidth: 130, render: (c) => t(`calendar.connections.mode.${c.sync_mode ?? 'read_only'}`) },
    { key: 'last', header: t('calendar.connections.columns.last'), minWidth: 110, render: (c) => (c.last_sync_at ? ago(c.last_sync_at, lang) : '—') },
    {
      key: 'state',
      header: t('calendar.connections.columns.state'),
      card: 'badge',
      minWidth: 100,
      render: (c) => (
        <span className="cb-pill cb-dotpill" data-sync={syncState(c)}>
          {t(`calendar.connections.state.${syncState(c)}`)}
        </span>
      ),
    },
  ];

  const accountColumns: TableColumn<Connection>[] = [
    { key: 'account', header: t('calendar.connections.account'), flexible: true, minWidth: 200, card: 'title', render: (a) => <span className="cb-clip">{a.account}</span> },
    { key: 'provider', header: t('calendar.connections.columns.provider'), minWidth: 130, render: (a) => t(`calendar.provider.${a.provider}`) },
    { key: 'calendars', header: t('calendar.connections.columns.calendars'), minWidth: 110, render: (a) => a.calendars },
    {
      key: 'state',
      header: t('calendar.connections.columns.state'),
      card: 'badge',
      minWidth: 120,
      render: (a) => (
        <span className="cb-pill cb-dotpill" data-sync={a.status === 'reauth' ? 'reauth' : a.error ? 'error' : 'ok'}>
          {t(`calendar.connections.accountState.${a.status === 'reauth' ? 'reauth' : a.error ? 'error' : 'ok'}`)}
        </span>
      ),
    },
  ];

  const deviceColumns: TableColumn<Device>[] = [
    { key: 'name', header: t('calendar.devices.device'), flexible: true, minWidth: 180, card: 'title', render: (d) => <span className="cb-clip">{d.name}</span> },
    { key: 'created', header: t('calendar.devices.created'), minWidth: 120, render: (d) => shortDate(d.created_at) },
    { key: 'used', header: t('calendar.devices.lastUsed'), minWidth: 120, render: (d) => (d.last_used_at ? ago(d.last_used_at, lang) : t('calendar.devices.never')) },
  ];

  return (
    <SplitView panel={panel} onClose={() => setOpenId(null)}>
      <header className="cb-head">
        <div>
          <h1 tabIndex={-1}>{t('nav.connections')}</h1>
          <p>
            {rows
              ? `${t('calendar.connections.summary', { count: rows.length })}${failing ? ` · ${t('calendar.connections.failing', { count: failing })}` : ''}`
              : '\u00a0'}
          </p>
        </div>
        <div className="cb-head__end">
          {layout.resetButton}
          <Button variant="primary" onClick={() => connect()}>
            <Plus size={15} aria-hidden /> {t('calendar.connections.connect')}
          </Button>
        </div>
      </header>

      {error && <p role="alert" className="cb-error">{t('calendar.connections.loadError')}</p>}

      <Table
        className="cb-table"
        label={t('nav.connections')}
        rows={rows ?? []}
        getRowKey={(c) => c.id}
        rowLabel={(c) => c.name}
        selectedKey={openId}
        // A second click on the open one closes its panel.
        onRowSelect={(c) => setOpenId(c.id === openId ? null : c.id)}
        empty={rows === null && !error ? <Skeleton rows={3} /> : t(error ? 'calendar.connections.loadError' : 'calendar.connections.empty')}
        columns={columns}
        {...layout.tableProps(columns.map((column) => column.key))}
      />

      {accounts.length > 0 && (
        <section className="cb-accounts" aria-label={t('calendar.connections.accounts')}>
          <h2>{t('calendar.connections.accounts')}</h2>
          <Table
            className="cb-table"
            label={t('calendar.connections.accounts')}
            rows={accounts}
            getRowKey={(a) => a.id}
            rowLabel={(a) => a.account}
            selectedKey={account?.id}
            onRowSelect={(a) => setOpenId(a.id === account?.id ? null : `account:${a.id}`)}
            columns={accountColumns}
            {...accountLayout.tableProps(accountColumns.map((column) => column.key))}
          />
        </section>
      )}

      <section className="cb-accounts" aria-label={t('calendar.devices.title')}>
        <div className="cb-head">
          <h2>{t('calendar.devices.title')}</h2>
          {devicesProblem !== 'refused' && (
            <div className="cb-head__end">
              {deviceLayout.resetButton}
              <Button onClick={() => toggleDevice('device:new')}>
                <Plus size={15} aria-hidden /> {t('calendar.devices.connect')}
              </Button>
            </div>
          )}
        </div>
        <p className="cb-muted">{t('calendar.devices.lead')}</p>
        {devicesProblem === 'refused' ? (
          <p className="cb-note">{t('calendar.devices.noAccount')}</p>
        ) : (
          <Table
            className="cb-table"
            label={t('calendar.devices.title')}
            rows={devices?.items ?? []}
            getRowKey={(d) => d.id}
            rowLabel={(d) => d.name}
            selectedKey={device?.id}
            onRowSelect={(d) => toggleDevice(`device:${d.id}`)}
            empty={devices === null && !devicesProblem ? <Skeleton rows={2} /> : t(devicesProblem ? 'calendar.devices.loadError' : 'calendar.devices.empty')}
            columns={deviceColumns}
            {...deviceLayout.tableProps(deviceColumns.map((column) => column.key))}
          />
        )}
      </section>

      <FeedSection />
    </SplitView>
  );
}
