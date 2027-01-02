import { useEffect, useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { Plus, Search, X } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { Button } from 'tabdeck-ui';
import { FilterBar, Table, type TableColumn } from 'tabdeck-ui/data';
import { MemoryDetail, memoryDraftKey } from '../components/MemoryDetail';
import { Filter, Pager, Skeleton, useDebounced, usePageSize } from '../components/listParts';
import { TypePill, useExpiry } from '../components/memoryParts';
import { Badge, Bar, useDiscardGuard } from '../components/parts';
import { useShortDate } from '../components/dates';
import { NEW_MEMORY, NewMemoryPanel } from '../components/NewMemoryPanel';
import { focusHeading, SplitView, type Panel } from '../components/SplitView';
import { useColumnLayout } from '../components/useColumnLayout';
import { useSheetParam } from '../components/useSheetParam';
import { useTableAnchor } from '../components/useTableAnchor';
import { dropDraft, getOpen, setOpen } from '../lib/drafts';
import { listContexts, listMemories, MEMORY_STATUSES, MEMORY_TYPES, searchMemories, type Context, type Memory, type SortKey } from '../lib/memories';
import type { ContextsOpen } from './Contexts';
import { useIntent } from '../lib/intents';

export function Records() {
  const { t } = useTranslation();
  const date = useShortDate();
  const expiry = useExpiry();
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const [openId, setOpenId] = useSheetParam('id');
  const context = params.get('context') ?? '';
  const setParam = (name: 'context', value: string | null, replace = false) =>
    setParams(
      (p) => {
        const n = new URLSearchParams(p);
        if (value) n.set(name, value);
        else n.delete(name);
        return n;
      },
      { replace },
    );

  const [contexts, setContexts] = useState<Context[]>([]);
  const [q, setQ] = useState('');
  const [type, setType] = useState('');
  const [status, setStatus] = useState<'active' | 'superseded' | 'archived' | 'all'>('active');
  const [sort, setSort] = useState<SortKey>('updated_at');
  const [order, setOrder] = useState<'asc' | 'desc'>('desc');
  const [page, setPage] = useState(1);
  const [pageSize, setPageSizeState] = usePageSize('cerebro.memory.pageSize');
  const [reloadKey, setReloadKey] = useState(0);
  const [creating, setCreatingState] = useState(() => !openId && getOpen<boolean>('records') === true);
  const [items, setItems] = useState<Memory[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(false);
  const { barRef, tableRef, resetTableHeight, holdBar } = useTableAnchor(loading, items);
  const { guard, dialog } = useDiscardGuard();
  const layout = useColumnLayout('cerebro.memory.recordsColumns');

  const query = useDebounced(q.trim());
  const searching = query !== '';

  const setCreating = (value: boolean) => {
    setOpen('records', value || null);
    setCreatingState(value);
  };

  // The context filter lives in the address, so it can change under us: back to the first page then.
  const [pagedContext, setPagedContext] = useState(context);
  if (pagedContext !== context) {
    setPagedContext(context);
    setPage(1);
  }
  // Opening a memory by its address (back, forward) replaces the new-memory form, whose draft stays.
  const [shownId, setShownId] = useState(openId);
  if (shownId !== openId) {
    setShownId(openId);
    if (openId && creating) setCreating(false);
  }

  useEffect(() => {
    listContexts().then(
      (list) => {
        setContexts(list);
        // A remembered filter may name a context deleted since.
        const filter = new URLSearchParams(window.location.search).get('context');
        if (filter && !list.some((c) => c.slug === filter)) setParam('context', null, true);
      },
      () => setContexts([]),
    );
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(false);
    const run = searching
      ? searchMemories(query, { context: context || undefined, type: type || undefined }).then((r) => ({ items: r, total: r.length }))
      : listMemories({ context: context || undefined, type: type || undefined, status, sort, order, limit: pageSize, offset: (page - 1) * pageSize });
    run.then(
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
  }, [query, searching, context, type, status, sort, order, page, pageSize, reloadKey]);

  const reset = <T,>(set: (v: T) => void) => (v: T) => {
    resetTableHeight();
    set(v);
    setPage(1);
  };
  const toggleSort = (key: SortKey) => {
    if (sort === key) setOrder((o) => (o === 'desc' ? 'asc' : 'desc'));
    else {
      setSort(key);
      // For expiry, what runs out first is what one looks for.
      setOrder(key === 'expires_at' ? 'asc' : 'desc');
    }
    setPage(1);
  };
  const setPageSize = (n: number) => {
    resetTableHeight();
    setPageSizeState(n);
    setPage(1);
  };
  const filtered = q !== '' || context !== '' || type !== '' || status !== 'active';
  const clearFilters = () => {
    resetTableHeight();
    setQ('');
    setParam('context', null, true);
    setType('');
    setStatus('active');
    setPage(1);
  };

  const pages = Math.max(1, Math.ceil(total / pageSize));
  const from = total === 0 ? 0 : (page - 1) * pageSize + 1;
  const to = Math.min(total, page * pageSize);
  const refresh = () => setReloadKey((k) => k + 1);

  const draftKey = creating ? NEW_MEMORY : openId ? memoryDraftKey(openId) : null;
  const closePanel = () => {
    setCreating(false);
    if (openId) setOpenId(null);
  };
  const close = () => guard(draftKey, closePanel);
  const openMemory = (id: string) => {
    // A second click on the open record closes its panel.
    if (id === openId && !creating) return close();
    guard(draftKey, () => {
      setCreating(false);
      setOpenId(id);
    });
  };
  const startCreating = () => {
    if (creating) return;
    guard(draftKey, () => {
      if (openId) setOpenId(null);
      setCreating(true);
    });
  };
  useIntent('memory', startCreating);
  const newContext = () => {
    setOpen('contexts', { slug: null, fromRecords: true } satisfies ContextsOpen);
    navigate('/contexts');
  };

  const panel: Panel | null = creating
    ? {
        key: NEW_MEMORY,
        label: t('memory.form.newMemoryTitle'),
        form: true,
        onBack: closePanel,
        content: (
          <NewMemoryPanel
            contexts={contexts}
            defaultContext={context || undefined}
            onClose={close}
            onCancel={() => {
              dropDraft(NEW_MEMORY);
              closePanel();
            }}
            onCreated={(m) => {
              setCreating(false);
              refresh();
              setOpenId(m.id);
            }}
            onNewContext={newContext}
          />
        ),
      }
    : openId
      ? {
          key: openId,
          label: t('memory.memory'),
          url: true,
          content: (
            <MemoryDetail
              key={openId}
              id={openId}
              onOpen={(id) => setOpenId(id)}
              onClose={close}
              onChanged={refresh}
              onForgotten={() => {
                refresh();
                closePanel();
                focusHeading();
              }}
            />
          ),
        }
      : null;

  const emptyContent = loading ? <Skeleton rows={pageSize} /> : error ? t('memory.loadError') : searching ? t('memory.emptySearch') : t('memory.empty');

  const columns: TableColumn<Memory>[] = [
    {
      key: 'title',
      header: t('memory.memory'),
      sortable: true,
      fixed: true,
      minWidth: 200,
      render: (m) => <b className="cb-clip">{m.title}</b>,
    },
    { key: 'content', card: 'hidden', header: t('memory.form.content'), flexible: true, minWidth: 220, render: (m) => <span className="cb-long">{m.content}</span> },
    {
      key: 'expires_at', card: 'meta',
      header: t('memory.expiry.column'),
      sortable: true,
      minWidth: 110,
      render: (m) => (m.expires_at ? <Badge>{expiry(m.expires_at)}</Badge> : <span className="cb-muted cb-permanent">{'\u2014'}</span>),
    },
    // Only when the list mixes states: in the other views every row has the same one.
    ...(status === 'all' ? [{ key: 'status', card: 'meta' as const, header: t('memory.status'), minWidth: 120, render: (m: Memory) => <span className="cb-muted">{t(`memory.statuses.${m.status}`, { defaultValue: m.status })}</span> }] : []),
    { key: 'context', card: 'meta', header: t('memory.context'), sortable: true, minWidth: 140, render: (m) => <Badge>{m.context}</Badge> },
    { key: 'type', card: 'badge', header: t('memory.type'), sortable: true, minWidth: 130, render: (m) => <TypePill type={m.type} /> },
    {
      key: 'importance', card: 'hidden',
      header: t('memory.importance'),
      sortable: true,
      minWidth: 140,
      render: (m) => (
        <span className="cb-importance">
          <Bar value={m.importance} />
          {m.importance.toFixed(2)}
        </span>
      ),
    },
    // One key for both, so the column keeps its place and width while searching.
    searching
      ? { key: 'updated_at', card: 'meta', header: t('memory.relevance'), minWidth: 130, render: (m) => <span className="cb-muted">{`${Math.round((m.score ?? 0) * 100)}%`}</span> }
      : { key: 'updated_at', card: 'meta', header: t('memory.updated'), sortable: true, minWidth: 130, render: (m) => <span className="cb-muted">{date(m.updated_at)}</span> },
  ];

  return (
    <SplitView panel={panel} onClose={close}>
      <header className="cb-head">
        <div>
          <h1 tabIndex={-1}>{t('nav.records')}</h1>
          <p>{t('memory.description')}</p>
        </div>
        <div className="cb-head__end">
          {filtered && (
            <Button variant="ghost" onClick={clearFilters}>
              <X size={15} aria-hidden /> {t('memory.actions.clearFilters')}
            </Button>
          )}
          {layout.resetButton}
          <Button variant="primary" onClick={startCreating}>
            <Plus size={15} aria-hidden /> {t('memory.actions.newMemory')}
          </Button>
        </div>
      </header>

      <div className="cb-toolbar">
        <FilterBar
          search={
            <label className="cb-search cb-search--grow">
              <Search size={15} aria-hidden />
              <input type="search" value={q} onChange={(e) => reset(setQ)(e.target.value)} placeholder={t('memory.searchPlaceholder')} aria-label={t('memory.searchPlaceholder')} />
            </label>
          }
          active={(context ? 1 : 0) + (type ? 1 : 0) + (status !== 'active' ? 1 : 0)}
          onClear={clearFilters}
          sheetClassName="cb-phonefilters"
        >
          <Filter label={t('memory.context')} value={context} onChange={(v) => { resetTableHeight(); setParam('context', v, true); }}>
            <option value="">{t('memory.allContexts')}</option>
            {contexts.map((c) => (
              <option key={c.slug} value={c.slug}>{c.name}</option>
            ))}
            {/* Until the list arrives, or for a context this token cannot list. */}
            {context && !contexts.some((c) => c.slug === context) && <option value={context}>{context}</option>}
          </Filter>
          <Filter label={t('memory.type')} value={type} onChange={reset(setType)}>
            <option value="">{t('memory.allTypes')}</option>
            {MEMORY_TYPES.map((x) => (
              <option key={x} value={x}>{t(`memory.types.${x}`)}</option>
            ))}
          </Filter>
          <Filter label={t('memory.status')} value={status} disabled={searching} onChange={(v) => reset(setStatus)(v as typeof status)}>
            {MEMORY_STATUSES.map((x) => (
              <option key={x} value={x}>{t(`memory.statuses.${x}`)}</option>
            ))}
            <option value="all">{t('memory.allStatuses')}</option>
          </Filter>
        </FilterBar>
      </div>

      <div ref={tableRef} className="cb-tablebox" data-loading={loading || undefined} aria-busy={loading}>
        <Table
          className="cb-table"
          label={t('nav.records')}
          rows={items}
          getRowKey={(m) => m.id}
          selectedKey={creating ? null : openId}
          onRowSelect={(m) => openMemory(m.id)}
          empty={emptyContent}
          sort={searching ? null : { key: sort, direction: order === 'asc' ? 'ascending' : 'descending' }}
          onSortChange={searching ? undefined : (next) => toggleSort(next.key as SortKey)}
          columns={columns}
          {...layout.tableProps(columns.map((column) => column.key))}
        />
      </div>

      <Pager
        barRef={barRef}
        summary={loading || error ? '' : searching ? t('memory.searchResults', { count: total }) : t('ui.range', { from, to, total })}
        paged={!searching}
        page={page}
        pages={pages}
        pageSize={pageSize}
        onPageSize={setPageSize}
        onPage={(next) => { holdBar(); setPage(next); }}
      />
      {dialog}
    </SplitView>
  );
}
