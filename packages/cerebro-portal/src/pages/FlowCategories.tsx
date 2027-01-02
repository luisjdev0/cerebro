import { useCallback, useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Archive, ArrowRight, Pencil, Plus, Search, Upload } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { Button } from 'tabdeck-ui';
import { Card, CardGrid, Table, ViewSwitch, type TableColumn } from 'tabdeck-ui/data';
import { ArchiveSwitch, RestoreButton, useArchiving } from '../components/archive';
import { useShortDate } from '../components/dates';
import { FlowCategoryPanel, flowCategoryDraftKey } from '../components/FlowCategoryPanel';
import { clearCategoryImport, ImportCategoryPanel, importDraftKey } from '../components/ImportCategoryPanel';
import { useDataView } from '../components/listParts';
import { emptyFlow, NEW_FLOW } from '../components/NewFlowPanel';
import { Badge, Bar, useDiscardGuard } from '../components/parts';
import { focusHeading, SplitView } from '../components/SplitView';
import { useColumnLayout } from '../components/useColumnLayout';
import { filterCategories, nextCategorySort, sortCategories, type CategorySort, type CategorySortKey } from '../lib/categories';
import { dropDraft, getDraft, getOpen, saveDraft, setOpen } from '../lib/drafts';
import { archiveFlowCategory, browseFlows, listFlowCategories, unarchiveFlowCategory, type FlowCategory } from '../lib/flows';
import { useLocale } from '../lib/i18n';
import { useIntent } from '../lib/intents';

/** What the side panel shows. `fromFlows`: opened from the new-flow form, to go back to it. */
export type FlowCategoriesOpen = { slug: string | null; fromFlows?: boolean; importing?: boolean };

type Row = FlowCategory & { flows: number; updated: string | null };

/** The categories with how many flows each holds and when one of them last changed. */
async function loadRows(): Promise<Row[]> {
  const categories = await listFlowCategories({ includeArchived: true });
  return Promise.all(
    categories.map(async (category) => {
      const page = await browseFlows({ category: category.slug, sort: 'updated_at', order: 'desc', limit: 1, offset: 0 });
      return { ...category, flows: page.total, updated: page.items[0]?.updated_at ?? null };
    }),
  );
}

export function FlowCategories() {
  const { t } = useTranslation();
  const { lang } = useLocale();
  const date = useShortDate();
  const navigate = useNavigate();
  /** Every category, archived ones included. */
  const [all, setRows] = useState<Row[] | null>(null);
  const [archived, setArchived] = useState(false);
  const [error, setError] = useState(false);
  const [search, setSearch] = useState('');
  const [view, setView] = useDataView('cerebro.flows.categoriesView');
  const [sort, setSort] = useState<CategorySort>({ key: 'flows', direction: 'descending' });
  const [open, setOpenState] = useState(() => getOpen<FlowCategoriesOpen>('flowCategories'));
  const { guard, dialog } = useDiscardGuard();
  const layout = useColumnLayout('cerebro.flows.categoriesColumns');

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
    title: (name) => t('flows.cat.archiveTitle', { name }),
    description: t('flows.cat.archiveDesc'),
  });

  const show = (next: FlowCategoriesOpen | null) => {
    setOpen('flowCategories', next);
    setOpenState(next);
  };
  const draftKey = !open ? null : open.importing ? importDraftKey('flows') : flowCategoryDraftKey(open.slug);
  const close = () => guard(draftKey, () => show(null));
  const edit = (slug: string | null) => {
    if (open && !open.importing && open.slug === slug) return;
    guard(draftKey, () => show({ slug }));
  };
  useIntent('flowCategories', () => edit(null));
  const startImport = () => {
    if (open?.importing) return;
    guard(draftKey, () => {
      clearCategoryImport('flows');
      show({ slug: null, importing: true });
    });
  };
  useIntent('importFlowCategory', startImport);
  // In the list, a second click on what is open closes its panel.
  const toggle = (slug: string) => (open?.slug === slug ? close() : edit(slug));
  const showArchived = (next: boolean) =>
    guard(draftKey, () => {
      show(null);
      archiving.clearError();
      setArchived(next);
    });
  const archiveRow = (c: Row) =>
    archiving.archive(c.name, async () => {
      await archiveFlowCategory(c.slug);
      if (open?.slug === c.slug) {
        dropDraft(flowCategoryDraftKey(c.slug));
        show(null);
      }
    });
  const restoreRow = (c: Row) => archiving.restore(() => unarchiveFlowCategory(c.slug));
  const viewFlows = (slug: string) => {
    setOpen('flows.list', null); // a fresh look at that category
    navigate(`/workflows?category=${encodeURIComponent(slug)}`);
  };

  const shown = sortCategories(filterCategories(rows ?? [], search), sort, lang);
  const largest = Math.max(1, ...(rows ?? []).map((c) => c.flows));
  const selected = open?.slug ? rows?.find((c) => c.slug === open.slug) : undefined;
  const emptyText = error ? t('flows.cat.loadError') : rows === null ? '\u2026' : rows.length === 0 ? t(archived ? 'docs.cat.noArchived' : 'flows.cat.none') : t('flows.cat.noMatch');

  const panel = open?.importing
    ? {
        key: draftKey!,
        label: t('transfer.title'),
        form: true,
        onBack: () => show(null),
        content: (
          <ImportCategoryPanel
            kind="flows"
            onClose={close}
            onCancel={() => {
              if (draftKey) dropDraft(draftKey);
              clearCategoryImport('flows');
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
          label: open.slug === null ? t('flows.cat.newTitle') : t('flows.cat.editTitle'),
          form: true,
          onBack: () => show(null),
          content: (
            <FlowCategoryPanel
              key={draftKey}
              category={selected ?? null}
              onClose={close}
              onCancel={() => {
                if (draftKey) dropDraft(draftKey);
                show(null);
              }}
              onSaved={(saved) => {
                const back = open.fromFlows;
                show(null);
                setArchived(false); // a new category is an active one
                if (back) {
                  saveDraft(NEW_FLOW, { ...(getDraft<typeof emptyFlow>(NEW_FLOW) ?? emptyFlow), category: saved.slug }, emptyFlow);
                  navigate('/workflows');
                } else {
                  void reload();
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

  const columns: TableColumn<Row>[] = [
    {
      key: 'name',
      header: t('docs.category'),
      sortable: true,
      fixed: true,
      minWidth: 180,
      render: (c) => <b className="cb-clip">{c.name}</b>,
    },
    { key: 'code', card: 'badge', header: t('flows.cat.code'), minWidth: 120, render: (c) => <code>{c.code}</code> },
    { key: 'slug', card: 'meta', header: t('flows.cat.slug'), minWidth: 120, render: (c) => <code>{c.slug}</code> },
    { key: 'description', card: 'text', header: t('docs.cat.description'), flexible: true, minWidth: 220, render: (c) => <span className="cb-long">{c.description || '\u2014'}</span> },
    { key: 'flows', header: t('flows.cat.flows'), sortable: true, minWidth: 100, align: 'end', render: (c) => c.flows },
    { key: 'weight', card: 'hidden', header: t('docs.cat.weight'), sortable: true, minWidth: 100, render: (c) => <Bar value={c.flows / largest} className="cb-bar--wide" /> },
    archived
      ? { key: 'archived_at', card: 'meta', header: t('docs.cat.archivedColumn'), sortable: true, minWidth: 130, render: (c) => <span className="cb-muted">{c.archived_at ? date(c.archived_at) : '\u2014'}</span> }
      : { key: 'updated', card: 'meta', header: t('docs.updated'), sortable: true, minWidth: 130, render: (c) => <span className="cb-muted">{c.updated ? date(c.updated) : '\u2014'}</span> },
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
            <button type="button" className="cb-icon" aria-label={t('flows.cat.viewFlowsOf', { name: c.name })} title={t('flows.cat.viewFlows')} onClick={() => viewFlows(c.slug)}>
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
                ? t('flows.cat.archivedSummary', { count: rows.length })
                : `${t('docs.cat.summary', { count: rows.length })} · ${t('flows.cat.flowCount', { count: rows.reduce((a, c) => a + c.flows, 0) })}`}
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
        <label className="cb-search">
          <Search size={15} aria-hidden />
          <input type="search" value={search} onChange={(e) => setSearch(e.target.value)} placeholder={t('docs.cat.search')} aria-label={t('docs.cat.search')} />
        </label>
        <div className="cb-toolbar__end">
          <ViewSwitch value={view} onChange={setView} />
        </div>
      </div>

      {error && <p role="alert" className="cb-error">{t('flows.cat.loadError')}</p>}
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
                    <code>{c.code} · {c.slug}</code>
                  </div>
                  <p className="cb-card__desc">{c.description || t('docs.cat.noDescription')}</p>
                  <div className="cb-figures">
                    <strong>{c.flows}</strong>
                    <span>{t('flows.cat.archivedFigure', { count: c.flows, date: date(c.archived_at!) })}</span>
                  </div>
                  <div className="cb-card__foot">
                    <Badge>{c.code}-n</Badge>
                    <RestoreButton name={c.name} busy={archiving.busy} onClick={() => restoreRow(c)} />
                  </div>
                </Card>
              ) : (
                <Card key={c.slug} className="cb-card" label={t('docs.cat.editOf', { name: c.name })} selected={open?.slug === c.slug} onSelect={() => toggle(c.slug)}>
                  <div>
                    <h2>{c.name}</h2>
                    <code>{c.code} · {c.slug}</code>
                  </div>
                  <p className="cb-card__desc">{c.description || t('docs.cat.noDescription')}</p>
                  <div className="cb-figures">
                    <strong>{c.flows}</strong>
                    <span>{t('flows.cat.unit', { count: c.flows })}</span>
                  </div>
                  <Bar value={c.flows / largest} />
                  <div className="cb-card__foot">
                    <Badge>{c.code}-n</Badge>
                    <button type="button" className="cb-link" aria-label={t('flows.cat.viewFlowsOf', { name: c.name })} onClick={() => viewFlows(c.slug)}>
                      {t('flows.cat.viewFlows')} <ArrowRight size={14} aria-hidden />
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
