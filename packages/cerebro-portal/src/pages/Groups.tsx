import { useCallback, useEffect, useState } from 'react';
import { Plus, Search } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { Button } from 'tabdeck-ui';
import { Card, CardGrid, Table, ViewSwitch, type TableColumn } from 'tabdeck-ui/data';
import { ModuleTags } from '../components/adminUi';
import { useShortDate } from '../components/dates';
import { GroupPanel, groupDraftKey } from '../components/GroupPanels';
import { Skeleton, useDataView } from '../components/listParts';
import { focusHeading, SplitView, type Panel } from '../components/SplitView';
import { useColumnLayout } from '../components/useColumnLayout';
import { useListPanel } from '../components/useListPanel';
import { listGroups, listUsers, type AdminUser, type Group } from '../lib/admin';
import { filterGroups, restrictedModules, sortRows, type Sort } from '../lib/adminForms';
import { useLocale } from '../lib/i18n';
import { useIntent } from '../lib/intents';

export function Groups() {
  const { t } = useTranslation();
  const { lang } = useLocale();
  const date = useShortDate();
  const [groups, setGroups] = useState<Group[] | null>(null);
  const [users, setUsers] = useState<AdminUser[]>([]);
  const [error, setError] = useState(false);
  const [search, setSearch] = useState('');
  const [view, setView] = useDataView('cerebro.admin.groupsView');
  const [sort, setSort] = useState<Sort>({ key: 'name', direction: 'ascending' });
  const side = useListPanel('group', 'groups.new', { create: groupDraftKey(null), edit: groupDraftKey });
  useIntent('groups', side.startCreating);
  const layout = useColumnLayout('cerebro.admin.groupsColumns');

  const reload = useCallback(() => {
    Promise.all([listGroups(), listUsers()]).then(
      ([g, u]) => {
        setGroups(g);
        setUsers(u);
        setError(false);
      },
      () => setError(true),
    );
  }, []);
  useEffect(reload, [reload]);

  const shown = sortRows(filterGroups(groups ?? [], search), sort, { name: (g) => g.name, slug: (g) => g.slug, members: (g) => g.members.length, created: (g) => g.created_at }, lang);
  const selected = groups?.find((g) => g.slug === side.openId);
  const grants = (g: Group) => <ModuleTags modules={g.allowed_modules} restricted={restrictedModules(g.module_scopes)} none={t('admin.groups.noScopesShort')} />;
  const emptyText = error ? t('admin.loadError') : groups === null ? <Skeleton rows={3} /> : t(groups.length === 0 ? 'admin.groups.empty' : 'admin.groups.noMatch');

  const done = () => {
    side.closeNow();
    reload();
    focusHeading();
  };
  const panel: Panel | null =
    side.creating || selected
      ? {
          key: groupDraftKey(side.creating ? null : selected!.slug),
          label: t(side.creating ? 'admin.groups.newTitle' : 'admin.groups.editTitle'),
          form: true,
          onBack: side.closeNow,
          url: !side.creating,
          content: (
            <GroupPanel
              key={groupDraftKey(side.creating ? null : selected!.slug)}
              group={side.creating ? null : selected!}
              users={users}
              onClose={side.close}
              onCancel={side.cancel}
              onSaved={done}
              onChanged={reload}
              onDeleted={done}
            />
          ),
        }
      : null;

  const columns: TableColumn<Group>[] = [
    { key: 'name', header: t('admin.groups.name'), flexible: true, sortable: true, fixed: true, minWidth: 180, render: (g) => <b className="cb-strong">{g.name}</b> },
    { key: 'slug', card: 'meta', header: t('admin.groups.slug'), sortable: true, minWidth: 140, render: (g) => <code>{g.slug}</code> },
    { key: 'members', header: t('admin.groups.members'), sortable: true, minWidth: 100, align: 'end', render: (g) => g.members.length },
    { key: 'grants', header: t('admin.groups.grants'), minWidth: 140, render: grants },
    { key: 'created', card: 'hidden', header: t('admin.users.createdCol'), sortable: true, minWidth: 110, render: (g) => <span className="cb-muted">{date(g.created_at)}</span> },
  ];

  return (
    <SplitView panel={panel} onClose={side.close}>
      <header className="cb-head">
        <div>
          <h1 tabIndex={-1}>{t('nav.groups')}</h1>
          <p>{t('admin.groups.description')}</p>
        </div>
        <div className="cb-head__end">
          {view === 'table' && layout.resetButton}
          <Button variant="primary" onClick={side.startCreating}>
            <Plus size={15} aria-hidden /> {t('admin.groups.new')}
          </Button>
        </div>
      </header>

      <div className="cb-toolbar">
        <label className="cb-search">
          <Search size={15} aria-hidden />
          <input type="search" value={search} onChange={(e) => setSearch(e.target.value)} placeholder={t('admin.groups.search')} aria-label={t('admin.groups.search')} />
        </label>
        <div className="cb-toolbar__end">
          <ViewSwitch value={view} onChange={setView} />
        </div>
      </div>

      {error && <p role="alert" className="cb-error">{t('admin.loadError')}</p>}

      {view === 'cards' ? (
        <>
          {shown.length === 0 && !error && <p className="cb-muted">{emptyText}</p>}
          <CardGrid aria-label={t('nav.groups')} minColumnWidth={270}>
            {shown.map((g) => (
              <Card key={g.slug} className="cb-card" label={t('admin.groups.editOf', { name: g.name })} selected={!side.creating && side.openId === g.slug} onSelect={() => side.toggle(g.slug)}>
                <div>
                  <h2>{g.name}</h2>
                  <code>{g.slug}</code>
                </div>
                <div className="cb-figures">
                  <strong>{g.members.length}</strong>
                  <span>{t('admin.groups.unit', { count: g.members.length })}</span>
                </div>
                <p className="cb-card__desc">{g.members.join(', ') || t('admin.groups.noMembers')}</p>
                <div className="cb-card__foot">{grants(g)}</div>
              </Card>
            ))}
          </CardGrid>
        </>
      ) : (
        <Table
          className="cb-table"
          label={t('nav.groups')}
          rows={shown}
          getRowKey={(g) => g.slug}
          selectedKey={side.creating ? null : side.openId}
          onRowSelect={(g) => side.toggle(g.slug)}
          empty={emptyText}
          sort={sort}
          onSortChange={setSort}
          columns={columns}
          {...layout.tableProps(columns.map((column) => column.key))}
        />
      )}
      <p className="cb-muted cb-legend">{t('admin.groups.legend')}</p>
      {side.dialog}
    </SplitView>
  );
}
