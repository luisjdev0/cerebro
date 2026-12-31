// The connected calendars as a table (a row opens its panel at the side), and the subscription link.
import { useCallback, useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Plus } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { Button } from 'tabdeck-ui';
import { Table, type TableColumn } from 'tabdeck-ui/data';
import { Dot } from '../components/calendarParts';
import { ConnectionPanel } from '../components/ConnectionPanel';
import { FeedSection } from '../components/FeedSection';
import { Skeleton } from '../components/listParts';
import { focusHeading, SplitView, type Panel } from '../components/SplitView';
import { useColumnLayout } from '../components/useColumnLayout';
import { useSheetParam } from '../components/useSheetParam';
import { ago, connectUrl, listCalendars, syncState, type CalendarRow } from '../lib/calendar';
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

  const reload = useCallback(
    () =>
      listCalendars().then(
        (list) => {
          setRows(list.filter((c) => c.kind !== 'local'));
          setError(false);
        },
        () => setError(true),
      ),
    [],
  );
  useEffect(() => void reload(), [reload]);

  const connect = () => navigate(connectUrl(), { state: { docTitle: t('calendar.connections.connect') } });
  // After the search's own navigation to this screen, which would otherwise take over the new tab.
  useIntent('connections', () => setTimeout(connect));
  const selected = rows?.find((c) => c.id === openId);
  const failing = rows?.filter((c) => c.sync_error).length ?? 0;

  const panel: Panel | null = selected
    ? {
        key: `connection:${selected.id}`,
        label: selected.name,
        url: true,
        content: (
          <ConnectionPanel
            // Starts over when what is saved changes.
            key={`${selected.id}:${selected.name}:${selected.color}:${selected.refresh_minutes}`}
            calendar={selected}
            onClose={() => setOpenId(null)}
            onChanged={() => void reload()}
            onRemoved={() => {
              setOpenId(null);
              void reload().then(focusHeading);
            }}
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
    { key: 'provider', header: t('calendar.connections.columns.provider'), minWidth: 130, render: () => t('calendar.connections.link') },
    { key: 'sync', header: t('calendar.connections.columns.sync'), minWidth: 130, render: () => t('calendar.connections.readOnly') },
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
          <Button variant="primary" onClick={connect}>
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

      <FeedSection />
    </SplitView>
  );
}
