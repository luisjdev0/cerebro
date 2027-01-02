import { useEffect, useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { Search, X } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { Button } from 'tabdeck-ui';
import { FilterBar, Table, type TableColumn } from 'tabdeck-ui/data';
import { useDateTime } from '../components/dates';
import { FlowCode, RunStatus } from '../components/flowParts';
import { Filter, Pager, Skeleton, useDebounced, useKeptList, useLeftList, usePageSize } from '../components/listParts';
import { RunPanel } from '../components/RunPanel';
import { SplitView, type Panel } from '../components/SplitView';
import { useColumnLayout } from '../components/useColumnLayout';
import { useSheetParam } from '../components/useSheetParam';
import { useTableAnchor } from '../components/useTableAnchor';
import {
  browseRuns,
  flowUrl,
  listFlowCategories,
  runDuration,
  type FlowCategory,
  type RunSortKey,
  type RunStatus as Status,
  type RunSummary,
} from '../lib/flows';

type ListState = { q: string; status: Status | 'all'; awaiting: boolean; category: string; sort: RunSortKey; order: 'asc' | 'desc'; page: number; flow: string };

export function Runs() {
  const { t } = useTranslation();
  const when = useDateTime();
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const [openId, setOpenId] = useSheetParam('run');
  /** The runs of one flow only, as linked from it. */
  const flow = params.get('flow') ?? '';
  const setParam = (name: 'flow', value: string | null, replace = false) =>
    setParams(
      (p) => {
        const n = new URLSearchParams(p);
        if (value) n.set(name, value);
        else n.delete(name);
        return n;
      },
      { replace },
    );

  const left = useLeftList<ListState>('runs.list');
  const same = left?.flow === flow;
  const [categories, setCategories] = useState<FlowCategory[]>([]);
  const [q, setQ] = useState(left?.q ?? '');
  const [status, setStatus] = useState<Status | 'all'>(left?.status ?? 'all');
  const [awaiting, setAwaiting] = useState(left?.awaiting ?? false);
  const [category, setCategory] = useState(left?.category ?? '');
  const [sort, setSort] = useState<RunSortKey>(left?.sort ?? 'started_at');
  const [order, setOrder] = useState<'asc' | 'desc'>(left?.order ?? 'desc');
  const [page, setPage] = useState(same ? left.page : 1);
  const [pageSize, setPageSizeState] = usePageSize('cerebro.runs.pageSize');
  const [items, setItems] = useState<RunSummary[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(false);
  /** All the runs, and those stopped at a checkpoint: the figures under the title. */
  const [counts, setCounts] = useState<{ all: number; awaiting: number } | null>(null);
  const [found, setFound] = useState<{ id: string; run: RunSummary | null } | null>(null);
  const { barRef, tableRef, resetTableHeight, holdBar } = useTableAnchor(loading, items);
  const layout = useColumnLayout('cerebro.runs.listColumns');
  const root = useKeptList<ListState>('runs.list', { q, status, awaiting, category, sort, order, page, flow }, same ? left.scroll : 0, loading);

  const debounced = useDebounced(q.trim());
  const query = q.trim() === (left?.q.trim() ?? '') ? q.trim() : debounced;

  const [pagedFlow, setPagedFlow] = useState(flow);
  if (pagedFlow !== flow) {
    setPagedFlow(flow);
    setPage(1);
  }

  useEffect(() => {
    listFlowCategories().then(
      (list) => {
        setCategories(list);
        setCategory((c) => (c && !list.some((x) => x.slug === c) ? '' : c));
      },
      () => setCategories([]),
    );
    const count = (awaiting: boolean) => browseRuns({ status: 'all', awaiting, sort: 'started_at', order: 'desc', limit: 1, offset: 0 }).then((r) => r.total);
    Promise.all([count(false), count(true)]).then(([all, pending]) => setCounts({ all, awaiting: pending }), () => setCounts(null));
  }, []);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(false);
    browseRuns({ status, awaiting, category: category || undefined, flow: flow || undefined, q: query || undefined, sort, order, limit: pageSize, offset: (page - 1) * pageSize }).then(
      (r) => {
        if (cancelled) return;
        setItems(r.items);
        setTotal(r.total);
        setLoading(false);
      },
      () => {
        if (cancelled) return;
        setError(true);
        setItems([]);
        setLoading(false);
      },
    );
    return () => {
      cancelled = true;
    };
  }, [query, status, awaiting, category, flow, sort, order, page, pageSize]);

  // The open panel follows its row. A run that is not on this page (a link, a filter) is looked up by its id.
  const row = openId ? items.find((r) => r.run_id === openId) : undefined;
  const open = row ?? (found && found.id === openId ? found.run : null);
  useEffect(() => {
    if (!openId || loading || row || found?.id === openId) return;
    let cancelled = false;
    browseRuns({ status: 'all', q: openId, sort: 'started_at', order: 'desc', limit: 1, offset: 0 }).then(
      (r) => !cancelled && setFound({ id: openId, run: r.items.find((x) => x.run_id === openId) ?? null }),
      () => !cancelled && setFound({ id: openId, run: null }),
    );
    return () => {
      cancelled = true;
    };
  }, [openId, loading, row, found]);

  const reset = <T,>(set: (v: T) => void) => (v: T) => {
    resetTableHeight();
    set(v);
    setPage(1);
  };
  const toggleSort = (key: RunSortKey) => {
    if (sort === key) setOrder((o) => (o === 'desc' ? 'asc' : 'desc'));
    else {
      setSort(key);
      setOrder(key === 'flow_code' || key === 'status' ? 'asc' : 'desc');
    }
    setPage(1);
  };
  const filtered = q !== '' || status !== 'all' || awaiting || category !== '' || flow !== '';
  const clearFilters = () => {
    resetTableHeight();
    setQ('');
    setStatus('all');
    setAwaiting(false);
    setCategory('');
    setParam('flow', null, true);
    setPage(1);
  };
  const pages = Math.max(1, Math.ceil(total / pageSize));
  const from = total === 0 ? 0 : (page - 1) * pageSize + 1;
  const to = Math.min(total, page * pageSize);
  const close = () => setOpenId(null);
  // A second click on the open run closes its panel.
  const toggle = (r: RunSummary) => {
    if (r.run_id === openId) return close();
    setFound({ id: r.run_id, run: r });
    setOpenId(r.run_id);
  };

  const panel: Panel | null = openId
    ? {
        key: openId,
        label: t('flows.run.title'),
        url: true,
        content: (
          <RunPanel
            key={openId}
            id={openId}
            run={open}
            missing={found?.id === openId && found.run === null}
            onClose={close}
            onOpenFlow={(r) => navigate(flowUrl(r.flow_code), { state: { docTitle: r.flow_name } })}
          />
        ),
      }
    : null;

  const emptyContent = loading ? <Skeleton rows={pageSize} /> : error ? t('flows.loadError') : query ? t('flows.runs.emptySearch') : awaiting ? t('flows.runs.noneAwaiting') : t('flows.runs.empty');
  // "Awaiting approval" is a view of in-progress runs sorted by age: the column sort does not apply to it.
  const sortable = !awaiting;

  const columns: TableColumn<RunSummary>[] = [
    { key: 'flow_code', card: 'meta', header: t('flows.cat.code'), sortable, fixed: true, minWidth: 100, render: (r) => <FlowCode code={r.flow_code} /> },
    { key: 'flow', card: 'title', header: t('flows.flow'), flexible: true, fixed: true, minWidth: 220, render: (r) => <b className="cb-long">{r.flow_name}</b> },
    { key: 'run_id', card: 'meta', header: t('flows.run.id'), minWidth: 110, render: (r) => <span className="cb-muted cb-mono">{r.run_id}</span> },
    { key: 'status', card: 'badge', header: t('docs.status'), sortable, minWidth: 130, render: (r) => <RunStatus run={r} /> },
    { key: 'step', card: 'meta', header: t('flows.runs.step'), minWidth: 130, render: (r) => <span className="cb-muted cb-mono">{r.current_step_id ?? '\u2014'}</span> },
    { key: 'started_at', card: 'meta', header: t('flows.runs.started'), sortable, minWidth: 140, render: (r) => <span className="cb-muted">{when(r.started_at)}</span> },
    { key: 'duration', card: 'meta', header: t('flows.runs.duration'), minWidth: 110, render: (r) => <span className="cb-muted">{runDuration(r)}</span> },
  ];

  return (
    <div ref={root} className="cb-fill">
      <SplitView panel={panel} onClose={close}>
        <header className="cb-head">
          <div>
            <h1 tabIndex={-1}>{t('nav.runs')}</h1>
            <p>{counts ? `${t('flows.runs.count', { count: counts.all })} · ${t('flows.runs.awaitingCount', { count: counts.awaiting })}` : '\u00a0'}</p>
          </div>
          <div className="cb-head__end">
            {flow && (
              <button type="button" className="cb-outline" aria-label={t('flows.runs.clearFlow', { code: flow })} onClick={() => { resetTableHeight(); setParam('flow', null, true); }}>
                <FlowCode code={flow} /> <X size={14} aria-hidden />
              </button>
            )}
            {filtered && (
              <Button variant="ghost" onClick={clearFilters}>
                <X size={15} aria-hidden /> {t('docs.actions.clearFilters')}
              </Button>
            )}
            {layout.resetButton}
          </div>
        </header>

        <div className="cb-toolbar">
          <FilterBar
            search={
              <label className="cb-search cb-search--grow">
                <Search size={15} aria-hidden />
                <input type="search" value={q} onChange={(e) => reset(setQ)(e.target.value)} placeholder={t('flows.runs.searchPlaceholder')} aria-label={t('flows.runs.searchPlaceholder')} />
              </label>
            }
            active={(category ? 1 : 0) + (status !== 'all' ? 1 : 0) + (awaiting ? 1 : 0)}
            onClear={() => { reset(setCategory)(''); reset(setStatus)('all'); reset(setAwaiting)(false); }}
            sheetClassName="cb-phonefilters"
          >
            <Filter label={t('docs.category')} value={category} onChange={reset(setCategory)}>
              <option value="">{t('docs.allCategories')}</option>
              {categories.map((c) => (
                <option key={c.slug} value={c.slug}>{c.name}</option>
              ))}
            </Filter>
            <Filter label={t('docs.status')} value={awaiting ? 'in_progress' : status} disabled={awaiting} onChange={(v) => reset(setStatus)(v as Status | 'all')}>
              <option value="all">{t('flows.runStatus.all')}</option>
              <option value="in_progress">{t('flows.runStatus.in_progress')}</option>
              <option value="completed">{t('flows.runStatus.completed')}</option>
              <option value="aborted">{t('flows.runStatus.aborted')}</option>
            </Filter>
            <div className="cb-seg" role="group" aria-label={t('flows.runs.show')}>
              <button type="button" aria-pressed={!awaiting} onClick={() => reset(setAwaiting)(false)}>{t('flows.runs.all')}</button>
              <button type="button" aria-pressed={awaiting} onClick={() => reset(setAwaiting)(true)}>{t('flows.runs.awaiting')}</button>
            </div>
          </FilterBar>
        </div>

        <div ref={tableRef} className="cb-tablebox" data-loading={loading || undefined} aria-busy={loading}>
          <Table
            className="cb-table"
            label={t('nav.runs')}
            rows={items}
            getRowKey={(r) => r.run_id}
            selectedKey={openId}
            onRowSelect={toggle}
            empty={emptyContent}
            sort={sortable ? { key: sort, direction: order === 'asc' ? 'ascending' : 'descending' } : null}
            onSortChange={sortable ? (next) => toggleSort(next.key as RunSortKey) : undefined}
            columns={columns}
            {...layout.tableProps(columns.map((column) => column.key))}
          />
        </div>

        <Pager
          barRef={barRef}
          summary={loading || error ? '' : t('ui.range', { from, to, total })}
          paged
          page={page}
          pages={pages}
          pageSize={pageSize}
          onPageSize={(n) => { resetTableHeight(); setPageSizeState(n); setPage(1); }}
          onPage={(next) => { holdBar(); setPage(next); }}
        />
      </SplitView>
    </div>
  );
}
