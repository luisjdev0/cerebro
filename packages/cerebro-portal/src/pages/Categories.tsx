import { useCallback, useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Archive, ArrowRight, Pencil, Plus, Search, Upload } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { Button } from 'tabdeck-ui';
import { FilterBar, Card, CardGrid, Table, ViewSwitch, type TableColumn } from 'tabdeck-ui/data';
import { CategoryPanel, categoryDraftKey } from '../components/CategoryPanel';
import { ArchiveSwitch, RestoreButton, useArchiving } from '../components/archive';
import { useShortDate } from '../components/dates';
import { useDataView } from '../components/listParts';
import { clearCategoryImport, ImportCategoryPanel, importDraftKey } from '../components/ImportCategoryPanel';
import { emptyDocument, NEW_DOC } from '../components/NewDocumentPanel';
import { Badge, Bar, useDiscardGuard } from '../components/parts';
import { focusHeading, SplitView } from '../components/SplitView';
import { useColumnLayout } from '../components/useColumnLayout';
import { filterCategories, nextCategorySort, sortCategories, type CategoryRow, type CategorySort, type CategorySortKey, type Visibility } from '../lib/categories';
import { archiveCategory, browseDocuments, listCategories, unarchiveCategory } from '../lib/documents';
import { dropDraft, getDraft, getOpen, saveDraft, setOpen } from '../lib/drafts';
import { useLocale } from '../lib/i18n';
import { useIntent } from '../lib/intents';

/** What the side panel shows. `fromDocuments`: opened from the new-document form, to go back to it. */
export type CategoriesOpen = { slug: string | null; fromDocuments?: boolean; importing?: boolean };

const VISIBILITY: Visibility[] = ['', 'visible', 'hidden'];

/** The categories with how many documents each holds and when one of them last changed. */
async function loadRows(): Promise<CategoryRow[]> {
  const categories = await listCategories({ includeHidden: true, includeArchived: true });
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
  /** Every category, archived ones included. */
  const [all, setRows] = useState<CategoryRow[] | null>(null);
  const [archived, setArchived] = useState(false);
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
  const rows = all && all.filter((c) => !!c.archived_at === archived);
  const archiving = useArchiving(reload, {
    title: (name) => t('docs.cat.archiveTitle', { name }),
    description: t('docs.cat.archiveDesc'),
  });

  const show = (next: CategoriesOpen | null) => {
    setOpen('categories', next);
    setOpenState(next);
  };
  const draftKey = !open ? null : open.importing ? importDraftKey('docs') : categoryDraftKey(open.slug);
  const close = () => guard(draftKey, () => show(null));
  const edit = (slug: string | null) => {
    if (open && !open.importing && open.slug === slug) return;
    guard(draftKey, () => show({ slug }));
  };
  useIntent('categories', () => edit(null));
  const startImport = () => {
    if (open?.importing) return;
    guard(draftKey, () => {
      clearCategoryImport('docs');
      show({ slug: null, importing: true });
    });
  };
  useIntent('importDocCategory', startImport);
  // In the list, a second click on what is open closes its panel.
  const toggle = (slug: string) => (open?.slug === slug ? close() : edit(slug));
  const showArchived = (next: boolean) =>
    guard(draftKey, () => {
      show(null);
      archiving.clearError();
      setArchived(next);
    });
  const archiveRow = (c: CategoryRow) =>
    archiving.archive(c.name, async () => {
      await archiveCategory(c.slug);
      if (open?.slug === c.slug) {
        dropDraft(categoryDraftKey(c.slug));
        show(null);
      }
    });
  const restoreRow = (c: CategoryRow) => archiving.restore(() => unarchiveCategory(c.slug));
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
        ? t(archived ? 'docs.cat.noArchived' : 'docs.cat.none')
        : visibility === 'hidden' && !rows.some((c) => c.hidden)
          ? t('docs.cat.noneHidden')
          : t('docs.cat.noMatch');

  const panel = open?.importing
    ? {
        key: draftKey!,
        label: t('transfer.title'),
        form: true,
        onBack: () => show(null),
        content: (
          <ImportCategoryPanel
            kind="docs"
            onClose={close}
            onCancel={() => {
              if (draftKey) dropDraft(draftKey);
              clearCategoryImport('docs');
              show(null);
            }}
            onImported={() => {
              setArchived(false); // what is imported is active
              void reload();
            }}
          />
        ),
      }
    : open && (open.slug === null || selected)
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
                setArchived(false); // a new category is an active one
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
              onArchived={() => {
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
    { key: 'weight', card: 'hidden', header: t('docs.cat.weight'), sortable: true, minWidth: 100, render: (c) => <Bar value={c.documents / largest} className="cb-bar--wide" /> },
    archived
      ? { key: 'archived_at', card: 'meta', header: t('docs.cat.archivedColumn'), sortable: true, minWidth: 130, render: (c) => <span className="cb-muted">{c.archived_at ? date(c.archived_at) : '\u2014'}</span> }
      : { key: 'updated', card: 'meta', header: t('docs.updated'), sortable: true, minWidth: 130, render: (c) => <span className="cb-muted">{c.updated ? date(c.updated) : '—'}</span> },
    { key: 'visibility', card: 'badge', header: t('docs.cat.visibility'), minWidth: 110, render: (c) => <Badge>{state(c)}</Badge> },
    {
      key: 'actions', card: 'actions',
      label: t('docs.cat.actions'),
      fixed: true,
      resizable: false,
      header: <span className="td-sr-only">{t('docs.cat.actions')}</span>,
      render: (c) =>
        archived ? (
          <span className="cb-actions">
            <RestoreButton icon name={c.name} busy={archiving.busy} onClick={() => restoreRow(c)} />
          </span>
        ) : (
          <span className="cb-actions">
            <button type="button" className="cb-icon" aria-label={t('docs.cat.viewDocumentsOf', { name: c.name })} title={t('docs.cat.viewDocuments')} onClick={() => viewDocuments(c.slug)}>
              <ArrowRight size={16} aria-hidden />
            </button>
            <button type="button" className="cb-icon" aria-label={t('docs.cat.editOf', { name: c.name })} title={t('docs.actions.edit')} onClick={() => edit(c.slug)}>
              <Pencil size={16} aria-hidden />
            </button>
            <button type="button" className="cb-icon" aria-label={t('docs.cat.archiveOf', { name: c.name })} title={t('docs.actions.archive')} onClick={() => archiveRow(c)}>
              <Archive size={16} aria-hidden />
            </button>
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
            {!rows
              ? '\u00a0'
              : archived
                ? t('docs.cat.archivedSummary', { count: rows.length })
                : `${t('docs.cat.summary', { count: rows.length })} · ${t('docs.cat.documentCount', { count: rows.reduce((a, c) => a + c.documents, 0) })}`}
          </p>
        </div>
        <div className="cb-head__end">
          {view === 'table' && layout.resetButton}
          <ArchiveSwitch
            archived={archived}
            onChange={showArchived}
            label={t('docs.cat.show')}
            activeLabel={t('docs.cat.showActive')}
            archivedLabel={t('docs.cat.showArchived')}
          />
          <Button variant="secondary" onClick={startImport}>
            <Upload size={15} aria-hidden /> {t('transfer.import')}
          </Button>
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
      {archiving.error && <p role="alert" className="cb-error">{archiving.error}</p>}

      {view === 'cards' ? (
        <>
          {shown.length === 0 && !error && <p className="cb-muted">{emptyText}</p>}
          <CardGrid aria-label={t('nav.categories')} minColumnWidth={270}>
            {shown.map((c) =>
              archived ? (
                <Card key={c.slug} className="cb-card">
                  <div>
                    <h2>{c.name}</h2>
                    <code>{c.slug}</code>
                  </div>
                  <p className="cb-card__desc">{c.description || t('docs.cat.noDescription')}</p>
                  <div className="cb-figures">
                    <strong>{c.documents}</strong>
                    <span>{t('docs.cat.archivedFigure', { count: c.documents, date: date(c.archived_at!) })}</span>
                  </div>
                  <div className="cb-card__foot">
                    <Badge>{state(c)}</Badge>
                    <RestoreButton name={c.name} busy={archiving.busy} onClick={() => restoreRow(c)} />
                  </div>
                </Card>
              ) : (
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
              ),
            )}
            {!archived && (
              <Card key="+" className="cb-card cb-card--add" label={t('docs.actions.newCategory')} onSelect={() => edit(null)}>
                <Plus size={22} aria-hidden />
                <span>{t('docs.actions.newCategory')}</span>
              </Card>
            )}
          </CardGrid>
        </>
      ) : (
        <Table
          className="cb-table"
          label={t('nav.categories')}
          rows={shown}
          getRowKey={(c) => c.slug}
          selectedKey={open?.slug}
          onRowSelect={archived ? undefined : (c) => toggle(c.slug)}
          empty={emptyText}
          sort={sort}
          onSortChange={(next) => setSort(nextCategorySort(sort, next.key as CategorySortKey))}
          columns={columns}
          {...layout.tableProps(columns.map((column) => column.key))}
        />
      )}
      {dialog}
      {archiving.dialog}
    </SplitView>
  );
}
