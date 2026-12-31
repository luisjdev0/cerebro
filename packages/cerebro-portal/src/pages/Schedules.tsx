// The schedules as a table; a row opens its run history at the side, writing one has a tab of its own.
import { useCallback, useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Plus } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { Button } from 'tabdeck-ui';
import { Table, type TableColumn } from 'tabdeck-ui/data';
import { Switch } from '../components/adminUi';
import { Skeleton } from '../components/listParts';
import { ScheduleHistory } from '../components/ScheduleHistory';
import { KindPill, RunnerNotice, RunPill, useScheduleError } from '../components/scheduleParts';
import { SplitView, type Panel } from '../components/SplitView';
import { useColumnLayout } from '../components/useColumnLayout';
import { useSheetParam } from '../components/useSheetParam';
import { useLocale } from '../lib/i18n';
import { useIntent } from '../lib/intents';
import { describeSchedule, formatMoment, getStats, listSchedules, scheduleUrl, updateSchedule, type ScheduleSummary, type Stats } from '../lib/schedules';

export function Schedules() {
  const { t } = useTranslation();
  const { lang } = useLocale();
  const navigate = useNavigate();
  const errMsg = useScheduleError();
  const [schedules, setSchedules] = useState<ScheduleSummary[] | null>(null);
  const [stats, setStats] = useState<Stats | null>(null);
  const [error, setError] = useState(false);
  const [problem, setProblem] = useState<string>();
  const [openId, setOpenId] = useSheetParam('open');
  const layout = useColumnLayout('cerebro.schedules.columns');

  const reload = useCallback(async () => {
    try {
      const [list, counts] = await Promise.all([listSchedules(), getStats()]);
      setSchedules(list);
      setStats(counts);
      setError(false);
    } catch {
      setError(true);
    }
  }, []);
  useEffect(() => void reload(), [reload]);

  const create = () => navigate(scheduleUrl('new'), { state: { docTitle: t('schedules.newTitle') } });
  useIntent('schedules', create);
  const selected = schedules?.find((s) => s.id === openId);

  // Shown at once, then read again: what the server keeps is what stays.
  const setEnabled = async (schedule: ScheduleSummary, enabled: boolean) => {
    setSchedules((all) => all && all.map((s) => (s.id === schedule.id ? { ...s, enabled } : s)));
    setProblem(undefined);
    try {
      await updateSchedule(schedule.id, { enabled });
    } catch (e) {
      setProblem(`${schedule.name}: ${errMsg(e)}`);
    }
    await reload();
  };

  const panel: Panel | null = selected
    ? {
        key: `schedule:${selected.id}`,
        label: selected.name,
        url: true,
        content: (
          <ScheduleHistory
            key={selected.id}
            schedule={selected}
            onClose={() => setOpenId(null)}
            onEdit={() => navigate(scheduleUrl(selected.id), { state: { docTitle: selected.name } })}
            onRan={() => void reload()}
            onDeleted={() => {
              setOpenId(null);
              void reload();
            }}
          />
        ),
      }
    : null;

  const columns: TableColumn<ScheduleSummary>[] = [
    { key: 'name', header: t('schedules.columns.name'), flexible: true, minWidth: 180, card: 'title', render: (s) => s.name },
    { key: 'kind', header: t('schedules.columns.kind'), card: 'badge', minWidth: 110, render: (s) => <KindPill kind={s.kind} /> },
    { key: 'schedule', header: t('schedules.columns.schedule'), minWidth: 150, render: (s) => describeSchedule(s.cron, t, lang) },
    { key: 'next', header: t('schedules.columns.next'), minWidth: 140, render: (s) => (s.next_run_at ? formatMoment(s.next_run_at, lang) : '—') },
    { key: 'last', header: t('schedules.columns.last'), minWidth: 110, render: (s) => (s.last_run_status ? <RunPill status={s.last_run_status} /> : '—') },
    {
      key: 'active',
      header: t('schedules.columns.active'),
      card: 'actions',
      minWidth: 80,
      render: (s) => (
        // The switch is not the row: flipping it must not open the history.
        <span onClick={(e) => e.stopPropagation()} onKeyDown={(e) => e.stopPropagation()}>
          <Switch checked={s.enabled} label={t('schedules.activeOf', { name: s.name })} onChange={(next) => void setEnabled(s, next)} />
        </span>
      ),
    },
  ];

  return (
    <SplitView panel={panel} onClose={() => setOpenId(null)}>
      <header className="cb-head">
        <div>
          <h1 tabIndex={-1}>{t('nav.schedules')}</h1>
          <p>
            {stats
              ? `${t('schedules.activeSummary', { count: stats.active })} · ${stats.failures_24h ? t('schedules.failureSummary', { count: stats.failures_24h }) : t('schedules.noFailures')}`
              : '\u00a0'}
          </p>
        </div>
        <div className="cb-head__end">
          {layout.resetButton}
          <Button variant="primary" onClick={create}>
            <Plus size={15} aria-hidden /> {t('schedules.new')}
          </Button>
        </div>
      </header>

      {error && <p role="alert" className="cb-error">{t('schedules.loadError')}</p>}
      {problem && <p role="alert" className="cb-error">{problem}</p>}
      {schedules?.some((s) => s.kind === 'command') && <RunnerNotice />}

      <Table
        className="cb-table"
        label={t('nav.schedules')}
        rows={schedules ?? []}
        getRowKey={(s) => s.id}
        rowLabel={(s) => s.name}
        selectedKey={openId}
        // A second click on the open one closes its panel.
        onRowSelect={(s) => setOpenId(s.id === openId ? null : s.id)}
        empty={schedules === null && !error ? <Skeleton rows={4} /> : t(error ? 'schedules.loadError' : 'schedules.empty')}
        columns={columns}
        {...layout.tableProps(columns.map((column) => column.key))}
      />
    </SplitView>
  );
}
