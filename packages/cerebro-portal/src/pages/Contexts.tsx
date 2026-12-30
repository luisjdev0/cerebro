import { useCallback, useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Archive, ArrowRight, Pencil, Plus, Search } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { Button } from 'tabdeck-ui';
import { FilterBar, Card, CardGrid, Table, ViewSwitch, type TableColumn } from 'tabdeck-ui/data';
import { ContextPanel, contextDraftKey } from '../components/ContextPanel';
import { Filter, useDataView } from '../components/listParts';
import { Badge, Bar, ComingSoon, useDiscardGuard } from '../components/parts';
import { useShortDate } from '../components/dates';
import { useColumnLayout } from '../components/useColumnLayout';
import { focusHeading, SplitView } from '../components/SplitView';
import { canonicalKind, contextRows, filterContexts, kindsOf, nextContextSort, sortContexts, type ContextRow, type ContextSort, type ContextSortKey } from '../lib/contexts';
import { dropDraft, getDraft, getOpen, saveDraft, setOpen } from '../lib/drafts';
import { useLocale } from '../lib/i18n';
import { getContextCounts, listContexts } from '../lib/memories';
import { NEW_MEMORY, emptyMemory } from '../components/NewMemoryPanel';
import { useIntent } from '../lib/intents';

const VIEW_KEY = 'cerebro.memory.contextsView';

/** What the side panel shows. `fromRecords`: opened from the new-memory form, to go back to it. */
export type ContextsOpen = { slug: string | null; fromRecords?: boolean };

export function Contexts() {
  const { t } = useTranslation();
  const { lang } = useLocale();
  const date = useShortDate();
  const navigate = useNavigate();
  const [rows, setRows] = useState<ContextRow[] | null>(null);
  const [error, setError] = useState(false);
  const [search, setSearch] = useState('');
  const [kind, setKind] = useState('');
  const [view, setView] = useDataView(VIEW_KEY);
  const [sort, setSort] = useState<ContextSort>({ key: 'active', direction: 'descending' });
  const [open, setOpenState] = useState(() => getOpen<ContextsOpen>('contexts'));
  const { guard, dialog } = useDiscardGuard();
  const layout = useColumnLayout('cerebro.memory.contextsColumns');

  const reload = useCallback(async () => {
    try {
      const [contexts, counts] = await Promise.all([listContexts(), getContextCounts()]);
      setRows(contextRows(contexts, counts));
      setError(false);
    } catch {
      setError(true);
    }
  }, []);
  useEffect(() => void reload(), [reload]);

  const show = (next: ContextsOpen | null) => {
    setOpen('contexts', next);
    setOpenState(next);
  };
  const draftKey = open ? contextDraftKey(open.slug) : null;
  const close = () => guard(draftKey, () => show(null));
  const edit = (slug: string | null) => {
    if (open && open.slug === slug) return;
    guard(draftKey, () => show({ slug }));
  };
  useIntent('contexts', () => edit(null));
  // In the list, a second click on what is open closes its panel.
  const toggle = (slug: string) => (open?.slug === slug ? close() : edit(slug));
  const viewRecords = (slug: string) => navigate(`/memories?context=${encodeURIComponent(slug)}`);

  const shown = sortContexts(filterContexts(rows ?? [], search, kind), sort, lang);
  const largest = Math.max(1, ...(rows ?? []).map((c) => c.active));
  const selected = open?.slug ? rows?.find((c) => c.slug === open.slug) : undefined;
  const kindName = (k: string) => t(`memory.form.kinds.${canonicalKind(k)}`, { defaultValue: k });
  const emptyText = error ? t('memory.contexts.loadError') : rows === null ? '…' : rows.length === 0 ? t('memory.contexts.empty') : t('memory.contexts.noMatch');

  const panel =
    open && (open.slug === null || selected)
      ? {
          key: draftKey!,
          label: open.slug === null ? t('memory.form.newContextTitle') : t('memory.contexts.editTitle'),
          form: true,
          onBack: () => show(null),
          content: (
            <ContextPanel
              key={draftKey}
              context={selected ?? null}
              onClose={close}
              onCancel={() => {
                if (draftKey) dropDraft(draftKey);
                show(null);
              }}
              onSaved={(saved) => {
                const back = open.fromRecords;
                show(null);
                if (back) {
                  saveDraft(NEW_MEMORY, { ...(getDraft<typeof emptyMemory>(NEW_MEMORY) ?? emptyMemory), context: saved.slug }, emptyMemory);
                  navigate('/memories');
                } else void reload();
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

  const columns: TableColumn<ContextRow>[] = [
    {
      key: 'name',
      header: t('memory.contexts.context'),
      sortable: true,
      fixed: true,
      minWidth: 180,
      render: (c) => <b className="cb-clip">{c.name}</b>,
    },
    { key: 'slug', card: 'meta', header: t('memory.form.slug'), minWidth: 120, render: (c) => <code>{c.slug}</code> },
    { key: 'description', card: 'text', header: t('memory.form.description'), flexible: true, minWidth: 220, render: (c) => <span className="cb-long">{c.description || '\u2014'}</span> },
    { key: 'kind', card: 'badge', header: t('memory.form.kind'), sortable: true, minWidth: 120, render: (c) => <Badge>{kindName(c.kind)}</Badge> },
    { key: 'active', header: t('memory.contexts.active'), sortable: true, minWidth: 110, align: 'end', render: (c) => c.active },
    { key: 'weight', card: 'hidden', header: t('memory.contexts.weight'), minWidth: 100, render: (c) => <Bar value={c.active / largest} className="cb-bar--wide" /> },
    { key: 'created', card: 'hidden', header: t('memory.contexts.created'), sortable: true, minWidth: 130, render: (c) => <span className="cb-muted">{date(c.created_at)}</span> },
    {
      key: 'actions', card: 'actions',
      label: t('memory.contexts.actions'),
      fixed: true,
      resizable: false,
      header: <span className="td-sr-only">{t('memory.contexts.actions')}</span>,
      render: (c) => (
        <span className="cb-actions">
          <button type="button" className="cb-icon" aria-label={t('memory.contexts.viewRecordsOf', { name: c.name })} title={t('memory.contexts.viewRecords')} onClick={() => viewRecords(c.slug)}>
            <ArrowRight size={16} aria-hidden />
          </button>
          <button type="button" className="cb-icon" aria-label={t('memory.contexts.editOf', { name: c.name })} title={t('memory.actions.edit')} onClick={() => edit(c.slug)}>
            <Pencil size={16} aria-hidden />
          </button>
          <ComingSoon className="cb-icon" side="start" label={t('memory.contexts.archiveOf', { name: c.name })}>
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
          <h1 tabIndex={-1}>{t('nav.contexts')}</h1>
          <p>
            {rows
              ? `${t('memory.contexts.summary', { count: rows.length })} · ${t('memory.contexts.activeMemories', { count: rows.reduce((a, c) => a + c.active, 0) })}`
              : '\u00a0'}
          </p>
        </div>
        <div className="cb-head__end">
          {view === 'table' && layout.resetButton}
          <div className="cb-seg" role="group" aria-label={t('memory.contexts.show')}>
            <button type="button" aria-pressed="true">{t('memory.contexts.showActive')}</button>
            <ComingSoon side="below">{t('memory.contexts.showArchived')}</ComingSoon>
          </div>
          <Button variant="primary" onClick={() => edit(null)}>
            <Plus size={15} aria-hidden /> {t('memory.actions.newContext')}
          </Button>
        </div>
      </header>

      <div className="cb-toolbar">
        <FilterBar
          search={
            <label className="cb-search">
              <Search size={15} aria-hidden />
              <input type="search" value={search} onChange={(e) => setSearch(e.target.value)} placeholder={t('memory.contexts.search')} aria-label={t('memory.contexts.search')} />
            </label>
          }
          active={kind ? 1 : 0}
          onClear={() => setKind('')}
          sheetClassName="cb-phonefilters"
        >
          <Filter label={t('memory.contexts.kindFilter')} value={kind} onChange={setKind}>
            <option value="">{t('memory.contexts.allKinds')}</option>
            {kindsOf(rows ?? []).map((k) => (
              <option key={k} value={k}>{kindName(k)}</option>
            ))}
          </Filter>
        </FilterBar>
        <div className="cb-toolbar__end">
          <ViewSwitch value={view} onChange={setView} />
        </div>
      </div>

      {error && <p role="alert" className="cb-error">{t('memory.contexts.loadError')}</p>}

      {view === 'cards' ? (
        <>
          {shown.length === 0 && !error && <p className="cb-muted">{emptyText}</p>}
          <CardGrid aria-label={t('nav.contexts')} minColumnWidth={270}>
            {shown.map((c) => (
              <Card key={c.slug} className="cb-card" label={t('memory.contexts.editOf', { name: c.name })} selected={open?.slug === c.slug} onSelect={() => toggle(c.slug)}>
                <div>
                  <h2>{c.name}</h2>
                  <code>{c.slug}</code>
                </div>
                <p className="cb-card__desc">{c.description || t('memory.contexts.noDescription')}</p>
                <div className="cb-figures">
                  <strong>{c.active}</strong>
                  <span>{t('memory.contexts.breakdown', { count: c.active, superseded: c.superseded, archived: c.archived })}</span>
                </div>
                <Bar value={c.active / largest} />
                <div className="cb-card__foot">
                  <Badge>{kindName(c.kind)}</Badge>
                  <button type="button" className="cb-link" aria-label={t('memory.contexts.viewRecordsOf', { name: c.name })} onClick={() => viewRecords(c.slug)}>
                    {t('memory.contexts.viewRecords')} <ArrowRight size={14} aria-hidden />
                  </button>
                </div>
              </Card>
            ))}
            <Card key="+" className="cb-card cb-card--add" label={t('memory.actions.newContext')} onSelect={() => edit(null)}>
              <Plus size={22} aria-hidden />
              <span>{t('memory.actions.newContext')}</span>
            </Card>
          </CardGrid>
        </>
      ) : (
        <Table
          className="cb-table"
          label={t('nav.contexts')}
          rows={shown}
          getRowKey={(c) => c.slug}
          selectedKey={open?.slug}
          onRowSelect={(c) => toggle(c.slug)}
          empty={emptyText}
          sort={sort}
          onSortChange={(next) => setSort(nextContextSort(sort, next.key as ContextSortKey))}
          columns={columns}
          {...layout.tableProps(columns.map((column) => column.key))}
        />
      )}
      {dialog}
    </SplitView>
  );
}
