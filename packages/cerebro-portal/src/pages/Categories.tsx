import { useCallback, useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Archive, ArrowRight, Pencil, Plus, Search } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { Button } from 'tabdeck-ui';
import { FilterBar, Card, CardGrid, Table, ViewSwitch, type TableColumn } from 'tabdeck-ui/data';
import { CategoryPanel, categoryDraftKey } from '../components/CategoryPanel';
import { useShortDate } from '../components/dates';
import { useDataView } from '../components/listParts';
import { emptyDocument, NEW_DOC } from '../components/NewDocumentPanel';
import { Badge, Bar, ComingSoon, useDiscardGuard } from '../components/parts';
import { focusHeading, SplitView } from '../components/SplitView';
import { useColumnLayout } from '../components/useColumnLayout';
import { filterCategories, nextCategorySort, sortCategories, type CategoryRow, type CategorySort, type CategorySortKey, type Visibility } from '../lib/categories';
import { browseDocuments, listCategories } from '../lib/documents';
import { dropDraft, getDraft, getOpen, saveDraft, setOpen } from '../lib/drafts';
import { useLocale } from '../lib/i18n';
import { useIntent } from '../lib/intents';

/** What the side panel shows. `fromDocuments`: opened from the new-document form, to go back to it. */
export type CategoriesOpen = { slug: string | null; fromDocuments?: boolean };

const VISIBILITY: Visibility[] = ['', 'visible', 'hidden'];

/** The categories with how many documents each holds and when one of them last changed. */
async function loadRows(): Promise<CategoryRow[]> {
  const categories = await listCategories({ includeHidden: true });
  return Promise.all(
    categories.map(async (category) => {
      const page = await browseDocuments({ category: category.slug, status: 'all', sort: 'updated_at', order: 'desc', limit: 1, offset: 0 });
      return { ...category, documents: page.total, updated: page.items[0]?.updated_at ?? null };
    }),
  );
}

export function Categories() {
  const { t } = useTranslation();
  const { lang } = useLocale();
  const date = useShortDate();
  const navigate = useNavigate();
  const [rows, setRows] = useState<CategoryRow[] | null>(null);
  const [error, setError] = useState(false);
  const [search, setSearch] = useState('');
  const [visibility, setVisibility] = useState<Visibility>('');
  const [view, setView] = useDataView('cerebro.docs.categoriesView');
  const [sort, setSort] = useState<CategorySort>({ key: 'documents', direction: 'descending' });
  const [open, setOpenState] = useState(() => getOpen<CategoriesOpen>('categories'));
  const { guard, dialog } = useDiscardGuard();
  const layout = useColumnLayout('cerebro.docs.categoriesColumns');

  const reload = useCallback(async () => {
    try {
      setRows(await loadRows());
      setError(false);
    } catch {
      setError(true);
    }
  }, []);
  useEffect(() => void reload(), [reload]);

  const show = (next: CategoriesOpen | null) => {
    setOpen('categories', next);
    setOpenState(next);
  };
  const draftKey = open ? categoryDraftKey(open.slug) : null;
  const close = () => guard(draftKey, () => show(null));
  const edit = (slug: string | null) => {
    if (open && open.slug === slug) return;
    guard(draftKey, () => show({ slug }));
  };
  useIntent('categories', () => edit(null));
  // In the list, a second click on what is open closes its panel.
  const toggle = (slug: string) => (open?.slug === slug ? close() : edit(slug));
  const viewDocuments = (slug: string) => {
    setOpen('documents.list', null); // a fresh look at that category
    navigate(`/documents?category=${encodeURIComponent(slug)}`);
  };

  const shown = sortCategories(filterCategories(rows ?? [], search, visibility), sort, lang);
  const largest = Math.max(1, ...(rows ?? []).map((c) => c.documents));
  const selected = open?.slug ? rows?.find((c) => c.slug === open.slug) : undefined;
  const state = (c: CategoryRow) => t(c.locked ? 'docs.cat.lockedBadge' : c.hidden ? 'docs.cat.hiddenBadge' : 'docs.cat.visibleBadge');
  const emptyText = error
    ? t('docs.cat.loadError')
    : rows === null
      ? '…'
      : rows.length === 0
        ? t('docs.cat.none')
        : visibility === 'hidden' && !rows.some((c) => c.hidden)
          ? t('docs.cat.noneHidden')
          : t('docs.cat.noMatch');

  const panel =
    open && (open.slug === null || selected)
      ? {
          key: draftKey!,
          label: open.slug === null ? t('docs.cat.newTitle') : t('docs.cat.editTitle'),
          form: true,
          onBack: () => show(null),
          content: (
            <CategoryPanel
              key={draftKey}
              category={selected ?? null}
              onClose={close}
              onCancel={() => {
                if (draftKey) dropDraft(draftKey);
                show(null);
              }}
              onSaved={(saved) => {
                const back = open.fromDocuments;
                show(null);
                if (back) {
                  saveDraft(NEW_DOC, { ...(getDraft<typeof emptyDocument>(NEW_DOC) ?? emptyDocument), category: saved.slug }, emptyDocument);
                  navigate('/documents');
                } else {
                  void reload();
                  // The filter in use may no longer show it.
                  if (visibility && saved.hidden !== (visibility === 'hidden')) focusHeading();
                }
              }}
              onDeleted={() => {
                show(null);
                void reload();
                focusHeading();
              }}
            />
          ),
        }
      : null;

  const columns: TableColumn<CategoryRow>[] = [
    {
      key: 'name',
      header: t('docs.category'),
      sortable: true,
      fixed: true,
      minWidth: 180,
      render: (c) => <b className="cb-clip">{c.name}</b>,
    },
    { key: 'slug', card: 'meta', header: t('docs.cat.slug'), minWidth: 120, render: (c) => <code>{c.slug}</code> },
    { key: 'description', card: 'text', header: t('docs.cat.description'), flexible: true, minWidth: 220, render: (c) => <span className="cb-long">{c.description || '\u2014'}</span> },
    { key: 'documents', header: t('docs.cat.documents'), sortable: true, minWidth: 110, align: 'end', render: (c) => c.documents },
    { key: 'weight', card: 'hidden', header: t('docs.cat.weight'), minWidth: 100, render: (c) => <Bar value={c.documents / largest} className="cb-bar--wide" /> },
    { key: 'updated', card: 'meta', header: t('docs.updated'), sortable: true, minWidth: 130, render: (c) => <span className="cb-muted">{c.updated ? date(c.updated) : '—'}</span> },
    { key: 'visibility', card: 'badge', header: t('docs.cat.visibility'), minWidth: 110, render: (c) => <Badge>{state(c)}</Badge> },
    {
      key: 'actions', card: 'actions',
      label: t('docs.cat.actions'),
      fixed: true,
      resizable: false,
      header: <span className="td-sr-only">{t('docs.cat.actions')}</span>,
      render: (c) => (
        <span className="cb-actions">
          <button type="button" className="cb-icon" aria-label={t('docs.cat.viewDocumentsOf', { name: c.name })} title={t('docs.cat.viewDocuments')} onClick={() => viewDocuments(c.slug)}>
            <ArrowRight size={16} aria-hidden />
          </button>
          <button type="button" className="cb-icon" aria-label={t('docs.cat.editOf', { name: c.name })} title={t('docs.actions.edit')} onClick={() => edit(c.slug)}>
            <Pencil size={16} aria-hidden />
          </button>
          <ComingSoon className="cb-icon" side="start" label={t('docs.cat.archiveOf', { name: c.name })}>
            <Archive size={16} aria-hidden />
          </ComingSoon>
        </span>
      ),
    },
  ];

  return (
    <SplitView panel={panel} onClose={close}>
      <header className="cb-head">
        <div>
          <h1 tabIndex={-1}>{t('nav.categories')}</h1>
          <p>
            {rows
              ? `${t('docs.cat.summary', { count: rows.length })} · ${t('docs.cat.documentCount', { count: rows.reduce((a, c) => a + c.documents, 0) })}`
              : '\u00a0'}
          </p>
        </div>
        <div className="cb-head__end">
          {view === 'table' && layout.resetButton}
          <div className="cb-seg" role="group" aria-label={t('docs.cat.show')}>
            <button type="button" aria-pressed="true">{t('docs.cat.showActive')}</button>
            <ComingSoon side="below">{t('docs.cat.showArchived')}</ComingSoon>
          </div>
          <Button variant="primary" onClick={() => edit(null)}>
            <Plus size={15} aria-hidden /> {t('docs.actions.newCategory')}
          </Button>
        </div>
      </header>

      <div className="cb-toolbar">
        <FilterBar
          search={
            <label className="cb-search">
              <Search size={15} aria-hidden />
              <input type="search" value={search} onChange={(e) => setSearch(e.target.value)} placeholder={t('docs.cat.search')} aria-label={t('docs.cat.search')} />
            </label>
          }
          active={visibility ? 1 : 0}
          onClear={() => setVisibility('')}
          sheetClassName="cb-phonefilters"
        >
          <div className="cb-seg" role="group" aria-label={t('docs.cat.visibility')}>
            {VISIBILITY.map((v) => (
              <button key={v} type="button" aria-pressed={visibility === v} onClick={() => setVisibility(v)}>
                {t(`docs.cat.filters.${v || 'all'}`)}
              </button>
            ))}
          </div>
        </FilterBar>
        <div className="cb-toolbar__end">
          <ViewSwitch value={view} onChange={setView} />
        </div>
      </div>

      {error && <p role="alert" className="cb-error">{t('docs.cat.loadError')}</p>}

      {view === 'cards' ? (
        <>
          {shown.length === 0 && !error && <p className="cb-muted">{emptyText}</p>}
          <CardGrid aria-label={t('nav.categories')} minColumnWidth={270}>
            {shown.map((c) => (
              <Card key={c.slug} className="cb-card" label={t('docs.cat.editOf', { name: c.name })} selected={open?.slug === c.slug} onSelect={() => toggle(c.slug)}>
                <div>
                  <h2>{c.name}</h2>
                  <code>{c.slug}</code>
                </div>
                <p className="cb-card__desc">{c.description || t('docs.cat.noDescription')}</p>
                <div className="cb-figures">
                  <strong>{c.documents}</strong>
                  <span>
                    {t('docs.cat.unit', { count: c.documents })}
                    {c.updated && ` · ${t('docs.cat.last', { date: date(c.updated) })}`}
                  </span>
                </div>
                <Bar value={c.documents / largest} />
                <div className="cb-card__foot">
                  <Badge>{state(c)}</Badge>
                  <button type="button" className="cb-link" aria-label={t('docs.cat.viewDocumentsOf', { name: c.name })} onClick={() => viewDocuments(c.slug)}>
                    {t('docs.cat.viewDocuments')} <ArrowRight size={14} aria-hidden />
                  </button>
                </div>
              </Card>
            ))}
            <Card key="+" className="cb-card cb-card--add" label={t('docs.actions.newCategory')} onSelect={() => edit(null)}>
              <Plus size={22} aria-hidden />
              <span>{t('docs.actions.newCategory')}</span>
            </Card>
          </CardGrid>
        </>
      ) : (
        <Table
          className="cb-table"
          label={t('nav.categories')}
          rows={shown}
          getRowKey={(c) => c.slug}
          selectedKey={open?.slug}
          onRowSelect={(c) => toggle(c.slug)}
          empty={emptyText}
          sort={sort}
          onSortChange={(next) => setSort(nextCategorySort(sort, next.key as CategorySortKey))}
          columns={columns}
          {...layout.tableProps(columns.map((column) => column.key))}
        />
      )}
      {dialog}
    </SplitView>
  );
}
