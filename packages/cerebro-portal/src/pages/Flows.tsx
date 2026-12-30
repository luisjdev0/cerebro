import { useEffect, useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { Plus, Search, X } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { Button } from 'tabdeck-ui';
import { FilterBar, Table, type TableColumn } from 'tabdeck-ui/data';
import { ArchiveSwitch, RestoreButton, useArchiving } from '../components/archive';
import { useShortDate } from '../components/dates';
import { FlowCode } from '../components/flowParts';
import { Filter, Pager, Skeleton, useDebounced, useKeptList, useLeftList, usePageSize } from '../components/listParts';
import { NEW_FLOW, NewFlowPanel } from '../components/NewFlowPanel';
import { Badge, useDiscardGuard } from '../components/parts';
import { SplitView, type Panel } from '../components/SplitView';
import { useColumnLayout } from '../components/useColumnLayout';
import { useTableAnchor } from '../components/useTableAnchor';
import { dropDraft, getOpen, setOpen } from '../lib/drafts';
import { browseFlows, flowUrl, listFlowCategories, unarchiveFlow, type FlowCategory, type FlowSortKey, type FlowSummary } from '../lib/flows';
import type { FlowCategoriesOpen } from './FlowCategories';
import { useIntent } from '../lib/intents';

type ListState = { q: string; sort: FlowSortKey; order: 'asc' | 'desc'; page: number; category: string; archived?: boolean };

export function Flows() {
  const { t } = useTranslation();
  const date = useShortDate();
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const category = params.get('category') ?? '';
  const setCategory = (value: string) =>
    setParams(
      (p) => {
        const n = new URLSearchParams(p);
        if (value) n.set('category', value);
        else n.delete('category');
        return n;
      },
      { replace: true },
    );

  const left = useLeftList<ListState>('flows.list');
  const same = left?.category === category;
  const [archived, setArchived] = useState(left?.archived ?? false);
  const [reloadKey, setReloadKey] = useState(0);
  const [categories, setCategories] = useState<FlowCategory[]>([]);
  const [q, setQ] = useState(left?.q ?? '');
  const [sort, setSort] = useState<FlowSortKey>(left?.sort ?? 'updated_at');
  const [order, setOrder] = useState<'asc' | 'desc'>(left?.order ?? 'desc');
  const [page, setPage] = useState(same ? left.page : 1);
  const [pageSize, setPageSizeState] = usePageSize('cerebro.flows.pageSize');
  const [creating, setCreatingState] = useState(() => getOpen<boolean>('flows.new') === true);
  const [items, setItems] = useState<FlowSummary[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(false);
  const { barRef, tableRef, resetTableHeight, holdBar } = useTableAnchor(loading, items);
  const { guard, dialog } = useDiscardGuard();
  const layout = useColumnLayout('cerebro.flows.listColumns');
  const root = useKeptList<ListState>('flows.list', { q, sort, order, page, category, archived }, same ? left.scroll : 0, loading);

  const debounced = useDebounced(q.trim());
  // What was remembered is searched at once, not after the debounce.
  const query = q.trim() === (left?.q.trim() ?? '') ? q.trim() : debounced;

  // The category filter lives in the address, so it can change under us: back to the first page then.
  const [pagedCategory, setPagedCategory] = useState(category);
  if (pagedCategory !== category) {
    setPagedCategory(category);
    setPage(1);
  }

  useEffect(() => {
    listFlowCategories().then(
      (list) => {
        setCategories(list);
        // A remembered filter may name a category deleted since.
        const filter = new URLSearchParams(window.location.search).get('category');
        if (filter && !list.some((c) => c.slug === filter)) setCategory('');
      },
      () => setCategories([]),
    );
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(false);
    browseFlows({ status: archived ? 'archived' : undefined, category: category || undefined, q: query || undefined, sort, order, limit: pageSize, offset: (page - 1) * pageSize }).then(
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
  }, [query, category, archived, sort, order, page, pageSize, reloadKey]);

  // Restoring needs no question; archiving is done from the flow's own tab.
  const archiving = useArchiving(() => setReloadKey((k) => k + 1), { title: () => '', description: '' });
  const showArchived = (next: boolean) => {
    resetTableHeight();
    archiving.clearError();
    setArchived(next);
    setPage(1);
  };

  const toggleSort = (key: FlowSortKey) => {
    if (sort === key) setOrder((o) => (o === 'desc' ? 'asc' : 'desc'));
    else {
      setSort(key);
      setOrder(key === 'name' || key === 'category' ? 'asc' : 'desc');
    }
    setPage(1);
  };
  const filtered = q !== '' || category !== '';
  const clearFilters = () => {
    resetTableHeight();
    setQ('');
    setCategory('');
    setPage(1);
  };
  const pages = Math.max(1, Math.ceil(total / pageSize));
  const from = total === 0 ? 0 : (page - 1) * pageSize + 1;
  const to = Math.min(total, page * pageSize);

  const setCreating = (value: boolean) => {
    setOpen('flows.new', value || null);
    setCreatingState(value);
  };
  useIntent('workflows', () => setCreating(true));
  const openFlow = (f: { code: string; name: string }) => navigate(flowUrl(f.code), { state: { docTitle: f.name } });

  const panel: Panel | null = creating
    ? {
        key: NEW_FLOW,
        label: t('flows.form.newTitle'),
        form: true,
        onBack: () => setCreating(false),
        content: (
          <NewFlowPanel
            categories={categories}
            defaultCategory={category || undefined}
            onClose={() => guard(NEW_FLOW, () => setCreating(false))}
            onCancel={() => {
              dropDraft(NEW_FLOW);
              setCreating(false);
            }}
            onCreated={(f) => {
              setCreating(false);
              openFlow(f);
            }}
            onNewCategory={() => {
              setOpen('flowCategories', { slug: null, fromFlows: true } satisfies FlowCategoriesOpen);
              navigate('/workflows/categories');
            }}
          />
        ),
      }
    : null;

  const emptyContent = loading ? <Skeleton rows={pageSize} /> : error ? t('flows.loadError') : query ? t('flows.emptySearch') : archived ? t('flows.noArchived') : t('flows.empty');

  const columns: TableColumn<FlowSummary>[] = [
    { key: 'code', card: 'meta', header: t('flows.cat.code'), fixed: true, minWidth: 100, render: (f) => <FlowCode code={f.code} /> },
    {
      key: 'name', card: 'title',
      header: t('flows.flow'),
      sortable: true,
      fixed: true,
      minWidth: 200,
      render: (f) => <b className="cb-clip">{f.name}</b>,
    },
    { key: 'description', card: 'text', header: t('docs.cat.description'), flexible: true, minWidth: 220, render: (f) => <span className="cb-long">{f.description || '\u2014'}</span> },
    { key: 'category', card: 'badge', header: t('docs.category'), sortable: true, minWidth: 140, render: (f) => <Badge>{f.category}</Badge> },
    { key: 'version', card: 'meta', header: t('flows.version'), minWidth: 90, render: (f) => <span className="cb-muted">v{f.current_version}</span> },
    { key: 'updated_at', card: 'meta', header: archived ? t('flows.archivedColumn') : t('docs.updated'), sortable: true, minWidth: 130, render: (f) => <span className="cb-muted">{date(f.updated_at)}</span> },
    ...(archived
      ? [{
          key: 'actions', card: 'actions' as const,
          label: t('docs.cat.actions'),
          fixed: true,
          resizable: false,
          header: <span className="td-sr-only">{t('docs.cat.actions')}</span>,
          render: (f: FlowSummary) => (
            <span className="cb-actions">
              <RestoreButton icon name={f.name} busy={archiving.busy} onClick={() => archiving.restore(() => unarchiveFlow(f.code))} />
            </span>
          ),
        }]
      : []),
  ];

  return (
    <div ref={root} className="cb-fill">
      <SplitView panel={panel} onClose={() => guard(NEW_FLOW, () => setCreating(false))}>
        <header className="cb-head">
          <div>
            <h1 tabIndex={-1}>{t('nav.workflows')}</h1>
            <p>{t(archived ? 'flows.archivedDescription' : 'flows.description')}</p>
          </div>
          <div className="cb-head__end">
            {filtered && (
              <Button variant="ghost" onClick={clearFilters}>
                <X size={15} aria-hidden /> {t('docs.actions.clearFilters')}
              </Button>
            )}
            {layout.resetButton}
            <ArchiveSwitch archived={archived} onChange={showArchived} label={t('flows.show')} activeLabel={t('flows.showActive')} archivedLabel={t('flows.showArchived')} />
            <Button variant="primary" onClick={() => setCreating(true)}>
              <Plus size={15} aria-hidden /> {t('flows.actions.newFlow')}
            </Button>
          </div>
        </header>

        <div className="cb-toolbar">
          <FilterBar
            search={
              <label className="cb-search cb-search--grow">
                <Search size={15} aria-hidden />
                <input
                  type="search"
                  value={q}
                  onChange={(e) => { resetTableHeight(); setQ(e.target.value); setPage(1); }}
                  placeholder={t('flows.searchPlaceholder')}
                  aria-label={t('flows.searchPlaceholder')}
                />
              </label>
            }
            active={category ? 1 : 0}
            onClear={clearFilters}
            sheetClassName="cb-phonefilters"
          >
            <Filter label={t('docs.category')} value={category} onChange={(v) => { resetTableHeight(); setCategory(v); }}>
              <option value="">{t('docs.allCategories')}</option>
              {categories.map((c) => (
                <option key={c.slug} value={c.slug}>{c.name}</option>
              ))}
              {/* Until the list arrives, or for a category this token cannot list. */}
              {category && !categories.some((c) => c.slug === category) && <option value={category}>{category}</option>}
            </Filter>
          </FilterBar>
        </div>

        {archiving.error && <p role="alert" className="cb-error">{archiving.error}</p>}

        <div ref={tableRef} className="cb-tablebox" data-loading={loading || undefined} aria-busy={loading}>
          <Table
            className="cb-table"
            label={t('nav.workflows')}
            rows={items}
            getRowKey={(f) => f.id}
            onRowSelect={openFlow}
            empty={emptyContent}
            sort={{ key: sort, direction: order === 'asc' ? 'ascending' : 'descending' }}
            onSortChange={(next) => toggleSort(next.key as FlowSortKey)}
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
        {dialog}
        {archiving.dialog}
      </SplitView>
    </div>
  );
}
