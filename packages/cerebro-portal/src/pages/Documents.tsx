import { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { Plus, Search, X } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { Button } from 'tabdeck-ui';
import { Table, type TableColumn } from 'tabdeck-ui/data';
import { useShortDate } from '../components/dates';
import { Filter, Pager, Skeleton, useDebounced, usePageSize } from '../components/listParts';
import { clearImport, NEW_DOC, NewDocumentPanel } from '../components/NewDocumentPanel';
import { Badge, useDiscardGuard } from '../components/parts';
import { SplitView, type Panel } from '../components/SplitView';
import { useColumnLayout } from '../components/useColumnLayout';
import { useTableAnchor } from '../components/useTableAnchor';
import { bodyExcerpt, browseDocuments, docUrl, listCategories, type Category, type DocSortKey, type DocumentSummary } from '../lib/documents';
import { dropDraft, getOpen, setOpen } from '../lib/drafts';
import type { CategoriesOpen } from './Categories';

type Status = 'active' | 'archived' | 'all';
/** What the list was showing, to come back to it from a document's tab. */
type ListState = { q: string; status: Status; sort: DocSortKey; order: 'asc' | 'desc'; page: number; category: string; scroll: number };

export function Documents() {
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

  const [left] = useState(() => getOpen<ListState>('documents.list'));
  const same = left?.category === category;
  const [categories, setCategories] = useState<Category[]>([]);
  const [q, setQ] = useState(left?.q ?? '');
  const [status, setStatus] = useState<Status>(left?.status ?? 'active');
  const [sort, setSort] = useState<DocSortKey>(left?.sort ?? 'updated_at');
  const [order, setOrder] = useState<'asc' | 'desc'>(left?.order ?? 'desc');
  const [page, setPage] = useState(same ? left.page : 1);
  const [pageSize, setPageSizeState] = usePageSize('cerebro.docs.pageSize');
  const [reloadKey, setReloadKey] = useState(0);
  const [creating, setCreatingState] = useState(() => getOpen<boolean>('documents.new') === true);
  const [items, setItems] = useState<DocumentSummary[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(false);
  const { barRef, tableRef, resetTableHeight, holdBar } = useTableAnchor(loading, items);
  const { guard, dialog } = useDiscardGuard();
  const layout = useColumnLayout('cerebro.docs.listColumns');

  const debounced = useDebounced(q.trim());
  // What was remembered is searched at once, not after the debounce.
  const query = q.trim() === (left?.q.trim() ?? '') ? q.trim() : debounced;
  const searching = query !== '';

  // The category filter lives in the address, so it can change under us: back to the first page then.
  const [pagedCategory, setPagedCategory] = useState(category);
  if (pagedCategory !== category) {
    setPagedCategory(category);
    setPage(1);
  }

  // Remembered on the way out, the scroll position included.
  const root = useRef<HTMLDivElement>(null);
  const scroll = useRef(same ? left.scroll : 0);
  const latest = useRef<Omit<ListState, 'scroll'>>(null!);
  latest.current = { q, status, sort, order, page, category };
  useLayoutEffect(() => {
    const box = root.current?.querySelector<HTMLElement>('.cb-main');
    const onScroll = () => (scroll.current = box!.scrollTop);
    box?.addEventListener('scroll', onScroll);
    return () => {
      box?.removeEventListener('scroll', onScroll);
      setOpen('documents.list', { ...latest.current, scroll: scroll.current });
    };
  }, []);
  const restored = useRef(false);
  useLayoutEffect(() => {
    if (loading || restored.current) return;
    restored.current = true;
    const box = root.current?.querySelector<HTMLElement>('.cb-main');
    if (box && scroll.current) box.scrollTop = scroll.current;
  }, [loading]);

  const loadCategories = () =>
    // Hidden ones too: the screen can be opened filtered by one of them.
    listCategories({ includeHidden: true }).then(
      (list) => {
        setCategories(list);
        // A remembered filter may name a category deleted since.
        const filter = new URLSearchParams(window.location.search).get('category');
        if (filter && !list.some((c) => c.slug === filter)) setCategory('');
      },
      () => setCategories([]),
    );
  useEffect(() => {
    void loadCategories();
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(false);
    browseDocuments({ category: category || undefined, q: query || undefined, status, sort, order, limit: pageSize, offset: (page - 1) * pageSize }).then(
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
  }, [query, category, status, sort, order, page, pageSize, reloadKey]);

  const reset = <T,>(set: (v: T) => void) => (v: T) => {
    resetTableHeight();
    set(v);
    setPage(1);
  };
  const toggleSort = (key: DocSortKey) => {
    if (sort === key) setOrder((o) => (o === 'desc' ? 'asc' : 'desc'));
    else {
      setSort(key);
      setOrder(key === 'title' || key === 'category' ? 'asc' : 'desc');
    }
    setPage(1);
  };
  const filtered = q !== '' || category !== '' || status !== 'active';
  const clearFilters = () => {
    resetTableHeight();
    setQ('');
    setCategory('');
    setStatus('active');
    setPage(1);
  };
  const refresh = () => setReloadKey((k) => k + 1);
  const pages = Math.max(1, Math.ceil(total / pageSize));
  const from = total === 0 ? 0 : (page - 1) * pageSize + 1;
  const to = Math.min(total, page * pageSize);

  const setCreating = (value: boolean) => {
    setOpen('documents.new', value || null);
    setCreatingState(value);
  };
  const closePanel = () => {
    clearImport();
    setCreating(false);
  };
  const openDocument = (d: { category: string; slug: string; title: string }) =>
    navigate(docUrl(d.category, d.slug), { state: { docTitle: d.title } });

  const panel: Panel | null = creating
    ? {
        key: NEW_DOC,
        label: t('docs.form.newTitle'),
        content: (
          <NewDocumentPanel
            categories={categories}
            defaultCategory={category || undefined}
            onClose={() => guard(NEW_DOC, closePanel)}
            onCancel={() => {
              dropDraft(NEW_DOC);
              closePanel();
            }}
            onCreated={(d) => {
              closePanel();
              refresh();
              openDocument(d);
            }}
            onImported={() => {
              refresh();
              void loadCategories();
            }}
            onNewCategory={() => {
              setOpen('categories', { slug: null, fromDocuments: true } satisfies CategoriesOpen);
              navigate('/documents/categories');
            }}
          />
        ),
      }
    : null;

  const emptyContent = loading ? <Skeleton rows={pageSize} /> : error ? t('docs.loadError') : searching ? t('docs.emptySearch') : t('docs.empty');

  const columns: TableColumn<DocumentSummary>[] = [
    {
      key: 'title',
      header: t('docs.document'),
      flexible: true,
      sortable: !searching,
      fixed: true,
      minWidth: 220,
      render: (d) => (
        <>
          <span className="cb-cell__line">
            <b>{d.title}</b>
            {d.status === 'archived' && <span className="cb-pill" data-type="superseded">{t('docs.statuses.archived')}</span>}
          </span>
          <small>{bodyExcerpt(d)}</small>
        </>
      ),
    },
    { key: 'category', header: t('docs.category'), sortable: !searching, minWidth: 140, render: (d) => <Badge>{d.category}</Badge> },
    // One key for both, so the column keeps its place and width while searching.
    searching
      ? { key: 'updated_at', header: t('docs.relevance'), minWidth: 130, render: (d) => <span className="cb-muted">{`${Math.round(Math.min(1, d.score ?? 0) * 100)}%`}</span> }
      : { key: 'updated_at', header: t('docs.updated'), sortable: true, minWidth: 130, render: (d) => <span className="cb-muted">{date(d.updated_at)}</span> },
  ];

  return (
    <div ref={root} className="cb-fill">
      <SplitView panel={panel} onClose={() => guard(NEW_DOC, closePanel)}>
        <header className="cb-head">
          <div>
            <h1 tabIndex={-1}>{t('nav.documents')}</h1>
            <p>{t('docs.description')}</p>
          </div>
          <div className="cb-head__end">
            <Button variant="primary" onClick={() => setCreating(true)}>
              <Plus size={15} aria-hidden /> {t('docs.actions.newDocument')}
            </Button>
          </div>
        </header>

        <div className="cb-toolbar">
          <label className="cb-search cb-search--grow">
            <Search size={15} aria-hidden />
            <input type="search" value={q} onChange={(e) => reset(setQ)(e.target.value)} placeholder={t('docs.searchPlaceholder')} aria-label={t('docs.searchPlaceholder')} />
          </label>
          <Filter label={t('docs.category')} value={category} onChange={(v) => { resetTableHeight(); setCategory(v); }}>
            <option value="">{t('docs.allCategories')}</option>
            {categories.filter((c) => !c.hidden || c.slug === category).map((c) => (
              <option key={c.slug} value={c.slug}>{c.name}</option>
            ))}
            {/* Until the list arrives, or for a category this token cannot list. */}
            {category && !categories.some((c) => c.slug === category) && <option value={category}>{category}</option>}
          </Filter>
          <Filter label={t('docs.status')} value={status} onChange={(v) => reset(setStatus)(v as Status)}>
            <option value="active">{t('docs.statuses.active')}</option>
            <option value="archived">{t('docs.statuses.archived')}</option>
            <option value="all">{t('docs.statuses.all')}</option>
          </Filter>
          {filtered && (
            <Button variant="ghost" onClick={clearFilters}>
              <X size={15} aria-hidden /> {t('docs.actions.clearFilters')}
            </Button>
          )}
          {layout.resetButton && <div className="cb-toolbar__end">{layout.resetButton}</div>}
        </div>

        <div ref={tableRef} className="cb-tablebox" data-loading={loading || undefined} aria-busy={loading}>
          <Table
            className="cb-table"
            label={t('nav.documents')}
            rows={items}
            getRowKey={(d) => d.id}
            onRowSelect={openDocument}
            empty={emptyContent}
            sort={searching ? null : { key: sort, direction: order === 'asc' ? 'ascending' : 'descending' }}
            onSortChange={searching ? undefined : (next) => toggleSort(next.key as DocSortKey)}
            columns={columns}
            {...layout.tableProps(columns.map((column) => column.key))}
          />
        </div>

        <Pager
          barRef={barRef}
          summary={loading || error ? '' : searching ? t('docs.searchResults', { count: total }) : t('ui.range', { from, to, total })}
          paged
          page={page}
          pages={pages}
          pageSize={pageSize}
          onPageSize={(n) => { resetTableHeight(); setPageSizeState(n); setPage(1); }}
          onPage={(next) => { holdBar(); setPage(next); }}
        />
        {dialog}
      </SplitView>
    </div>
  );
}
