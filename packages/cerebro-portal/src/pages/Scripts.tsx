// The uploaded .sh files: a table, and at the side the content of one, to replace or delete it.
import { useCallback, useEffect, useRef, useState } from 'react';
import { Trash2, Upload } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { Button } from 'tabdeck-ui';
import { Table, type TableColumn } from 'tabdeck-ui/data';
import { Tags } from '../components/adminUi';
import { useShortDate } from '../components/dates';
import { Skeleton } from '../components/listParts';
import { Confirm, Facts } from '../components/parts';
import { RunnerNotice, useScheduleError } from '../components/scheduleParts';
import { ScriptFileButton } from '../components/ScriptFileButton';
import { focusHeading, PanelFrame, SplitView, type Panel } from '../components/SplitView';
import { useColumnLayout } from '../components/useColumnLayout';
import { useSheetParam } from '../components/useSheetParam';
import { useLocale } from '../lib/i18n';
import { createScript, deleteScript, getScript, listScripts, replaceScript, type Script, type ScriptSummary } from '../lib/schedules';

function useSize() {
  const { lang } = useLocale();
  return (bytes: number) =>
    new Intl.NumberFormat(lang, { style: 'unit', unit: bytes < 1024 ? 'byte' : 'kilobyte', maximumFractionDigits: 1 }).format(bytes < 1024 ? bytes : bytes / 1024);
}

function ScriptPanel({ summary, onClose, onChanged, onDeleted }: {
  summary: ScriptSummary;
  onClose: () => void;
  onChanged: () => void;
  onDeleted: () => void;
}) {
  const { t } = useTranslation();
  const day = useShortDate();
  const size = useSize();
  const errMsg = useScheduleError();
  const [script, setScript] = useState<Script | null>(null);
  const [error, setError] = useState<string>();
  const [deleting, setDeleting] = useState(false);
  const [busy, setBusy] = useState(false);
  const alive = useRef(true);
  useEffect(() => {
    alive.current = true;
    getScript(summary.id).then((s) => alive.current && setScript(s), (e) => alive.current && setError(errMsg(e)));
    return () => {
      alive.current = false;
    };
  }, [summary.id]); // eslint-disable-line react-hooks/exhaustive-deps

  const run = async (action: () => Promise<void>) => {
    setBusy(true);
    setError(undefined);
    try {
      await action();
    } catch (e) {
      setError(errMsg(e));
    } finally {
      setDeleting(false);
      setBusy(false);
    }
  };
  const remove = () => {
    void run(async () => {
      await deleteScript(summary.id);
      onDeleted();
    });
  };
  const inUse = summary.used_by.length > 0;

  return (
    <PanelFrame
      title={summary.name}
      onClose={onClose}
      footer={
        <>
          <button
            type="button"
            className="cb-outline cb-outline--danger cb-push-start"
            disabled={busy}
            onClick={() => (inUse ? setError(t('scripts.errors.inUse', { names: summary.used_by.join(', ') })) : setDeleting(true))}
          >
            <Trash2 size={15} aria-hidden /> {t('scripts.delete')}
          </button>
          <ScriptFileButton
            label={t('scripts.replace')}
            disabled={busy}
            expectName={summary.name}
            onProblem={setError}
            onFile={(_, content) =>
              void run(async () => {
                setScript(await replaceScript(summary.id, content));
                onChanged();
              })
            }
          />
        </>
      }
    >
      <Facts
        rows={[
          [t('scripts.columns.size'), size(script?.size_bytes ?? summary.size_bytes)],
          [t('scripts.columns.usedBy'), summary.used_by.join(', ') || '—'],
          [t('scripts.columns.updated'), day(script?.updated_at ?? summary.updated_at)],
        ]}
      />
      {error && <p role="alert" className="cb-error">{error}</p>}
      <h3>{t('scripts.content')}</h3>
      {script ? <pre className="cb-output cb-output--tall" tabIndex={0}>{script.content}</pre> : !error && <Skeleton rows={6} />}
      <Confirm
        open={deleting}
        onOpenChange={setDeleting}
        title={t('scripts.deleteTitle', { name: summary.name })}
        description={t('scripts.deleteDesc')}
        confirmLabel={t('scripts.delete')}
        cancelLabel={t('schedules.cancel')}
        isPending={busy}
        onConfirm={remove}
      />
    </PanelFrame>
  );
}

export function Scripts() {
  const { t } = useTranslation();
  const day = useShortDate();
  const size = useSize();
  const errMsg = useScheduleError();
  const [scripts, setScripts] = useState<ScriptSummary[] | null>(null);
  const [error, setError] = useState(false);
  const [problem, setProblem] = useState<string>();
  const [openId, setOpenId] = useSheetParam('script');
  const layout = useColumnLayout('cerebro.schedules.scriptColumns');

  const reload = useCallback(() => {
    listScripts().then(
      (list) => {
        setScripts(list);
        setError(false);
      },
      () => setError(true),
    );
  }, []);
  useEffect(reload, [reload]);
  const selected = scripts?.find((s) => s.id === openId);

  const upload = async (name: string, content: string) => {
    setProblem(undefined);
    try {
      const created = await createScript(name, content);
      reload();
      setOpenId(created.id);
    } catch (e) {
      setProblem(`${name}: ${errMsg(e)}`);
    }
  };

  const panel: Panel | null = selected
    ? {
        key: `script:${selected.id}`,
        label: selected.name,
        url: true,
        content: (
          <ScriptPanel
            key={selected.id}
            summary={selected}
            onClose={() => setOpenId(null)}
            onChanged={reload}
            onDeleted={() => {
              setOpenId(null);
              reload();
              focusHeading();
            }}
          />
        ),
      }
    : null;

  const columns: TableColumn<ScriptSummary>[] = [
    { key: 'name', header: t('scripts.columns.name'), flexible: true, minWidth: 180, card: 'title', render: (s) => s.name },
    { key: 'size', header: t('scripts.columns.size'), minWidth: 90, render: (s) => size(s.size_bytes) },
    { key: 'usedBy', header: t('scripts.columns.usedBy'), minWidth: 160, render: (s) => <Tags items={s.used_by} /> },
    { key: 'updated', header: t('scripts.columns.updated'), minWidth: 120, render: (s) => day(s.updated_at) },
  ];

  return (
    <SplitView panel={panel} onClose={() => setOpenId(null)}>
      <header className="cb-head">
        <div>
          <h1 tabIndex={-1}>{t('nav.scripts')}</h1>
          <p>{scripts ? t('scripts.summary', { count: scripts.length }) : '\u00a0'}</p>
        </div>
        <div className="cb-head__end">
          {layout.resetButton}
          <ScriptFileButton
            primary
            label={t('scripts.upload')}
            icon={<Upload size={15} aria-hidden />}
            onProblem={setProblem}
            onFile={(name, content) => void upload(name, content)}
          />
        </div>
      </header>

      {error && <p role="alert" className="cb-error">{t('scripts.loadError')}</p>}
      {problem && <p role="alert" className="cb-error">{problem}</p>}
      <RunnerNotice />

      <Table
        className="cb-table"
        label={t('nav.scripts')}
        rows={scripts ?? []}
        getRowKey={(s) => s.id}
        rowLabel={(s) => s.name}
        selectedKey={openId}
        onRowSelect={(s) => setOpenId(s.id === openId ? null : s.id)}
        empty={scripts === null && !error ? <Skeleton rows={4} /> : t(error ? 'scripts.loadError' : 'scripts.empty')}
        columns={columns}
        {...layout.tableProps(columns.map((column) => column.key))}
      />
    </SplitView>
  );
}
