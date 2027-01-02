// Administration: the applications of Google and Microsoft that let people connect their calendars.
import { useCallback, useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Table, type TableColumn } from 'tabdeck-ui/data';
import { useCalendarError } from '../components/calendarParts';
import { IntegrationPanel, statePill, useIntegrationWarning } from '../components/IntegrationPanel';
import { Skeleton } from '../components/listParts';
import { SplitView, type Panel } from '../components/SplitView';
import { useColumnLayout } from '../components/useColumnLayout';
import { useSheetParam } from '../components/useSheetParam';
import { listIntegrations, type Integration } from '../lib/integrations';

export function Integrations() {
  const { t } = useTranslation();
  const errMsg = useCalendarError();
  const warning = useIntegrationWarning();
  const [data, setData] = useState<{ items: Integration[]; encryption_ready: boolean } | null>(null);
  const [error, setError] = useState<string>();
  const [openId, setOpenId] = useSheetParam('open');
  const layout = useColumnLayout('cerebro.integrations.columns');

  const reload = useCallback(
    () =>
      listIntegrations().then(
        (found) => {
          setData(found);
          setError(undefined);
        },
        (e) => setError(errMsg(e)),
      ),
    [], // eslint-disable-line react-hooks/exhaustive-deps
  );
  useEffect(() => void reload(), [reload]);

  const rows = data?.items.filter((i) => i.setup_needed) ?? [];
  const selected = rows.find((i) => i.provider === openId);
  const name = (i: Integration) => t(`integrations.names.${i.provider}`);

  const panel: Panel | null = selected
    ? {
        key: `integration:${selected.provider}`,
        label: name(selected),
        url: true,
        content: (
          <IntegrationPanel
            // Starts over when what is saved changes, so no typed secret stays behind.
            key={JSON.stringify(selected)}
            integration={selected}
            ready={data!.encryption_ready}
            onClose={() => setOpenId(null)}
            onChanged={reload}
          />
        ),
      }
    : null;

  const columns: TableColumn<Integration>[] = [
    { key: 'provider', header: t('integrations.columns.provider'), flexible: true, minWidth: 160, card: 'title', render: name },
    { key: 'state', header: t('integrations.columns.state'), card: 'badge', minWidth: 160, render: (i) => statePill(i.state, t(`integrations.state.${i.state}`)) },
    { key: 'accounts', header: t('integrations.columns.accounts'), minWidth: 160, render: (i) => i.connected_accounts },
  ];

  return (
    <SplitView panel={panel} onClose={() => setOpenId(null)}>
      <header className="cb-head">
        <div>
          <h1 tabIndex={-1}>{t('nav.integrations')}</h1>
          <p>{t('integrations.description')}</p>
        </div>
        <div className="cb-head__end">{layout.resetButton}</div>
      </header>

      {error && <p role="alert" className="cb-error">{error}</p>}
      {data && !data.encryption_ready && <p role="alert" className="cb-warn">{t('integrations.noKey')}</p>}
      {data?.encryption_ready &&
        rows.filter((i) => i.state === 'expiring' || i.state === 'expired').map((i) => (
          <p key={i.provider} role="alert" className="cb-warn">{warning(i)}</p>
        ))}

      <Table
        className="cb-table"
        label={t('nav.integrations')}
        rows={rows}
        getRowKey={(i) => i.provider}
        rowLabel={name}
        selectedKey={openId}
        onRowSelect={(i) => setOpenId(i.provider === openId ? null : i.provider)}
        empty={data === null && !error ? <Skeleton rows={2} /> : t('integrations.loadError')}
        columns={columns}
        {...layout.tableProps(columns.map((column) => column.key))}
      />
      <p className="cb-muted">{t('integrations.others')}</p>
    </SplitView>
  );
}
