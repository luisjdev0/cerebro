import { useCallback, useEffect, useState } from 'react';
import { Plus, Search, X } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { Button } from 'tabdeck-ui';
import { FilterBar, Table, type TableColumn } from 'tabdeck-ui/data';
import { LevelPill, Tags } from '../components/adminUi';
import { useShortDate } from '../components/dates';
import { Filter, Skeleton } from '../components/listParts';
import { focusHeading, SplitView, type Panel } from '../components/SplitView';
import { useColumnLayout } from '../components/useColumnLayout';
import { useListPanel } from '../components/useListPanel';
import { NewUserPanel, userDraftKey, UserPanel } from '../components/UserPanels';
import { listGroups, listUsers, type AccessLevel, type AdminUser, type Group } from '../lib/admin';
import { filterUsers, LEVELS, sortRows, type Sort, type UserStatus } from '../lib/adminForms';
import { useAuth } from '../lib/auth';
import { useLocale } from '../lib/i18n';
import { useIntent } from '../lib/intents';

const STATUSES: UserStatus[] = ['active', 'inactive', 'all'];

export function Users() {
  const { t } = useTranslation();
  const { lang } = useLocale();
  const date = useShortDate();
  const { session } = useAuth();
  const [users, setUsers] = useState<AdminUser[] | null>(null);
  const [groups, setGroups] = useState<Group[]>([]);
  const [error, setError] = useState(false);
  const [search, setSearch] = useState('');
  const [level, setLevel] = useState<AccessLevel | ''>('');
  const [status, setStatus] = useState<UserStatus>('active');
  const [sort, setSort] = useState<Sort>({ key: 'created', direction: 'ascending' });
  const side = useListPanel('user', 'users.new', { create: userDraftKey(null), edit: userDraftKey });
  useIntent('users', side.startCreating);
  const layout = useColumnLayout('cerebro.admin.usersColumns');

  const reload = useCallback(() => {
    Promise.all([listUsers(), listGroups()]).then(
      ([u, g]) => {
        setUsers(u);
        setGroups(g);
        setError(false);
      },
      () => setError(true),
    );
  }, []);
  useEffect(reload, [reload]);

  const groupName = (slug: string) => groups.find((g) => g.slug === slug)?.name ?? slug;
  const access = (u: AdminUser) => t(u.revoked_at ? 'admin.users.inactive' : u.has_password ? 'admin.users.passwordOn' : 'admin.users.tokenOnly');
  const shown = sortRows(
    filterUsers(users ?? [], search, level, status),
    sort,
    { name: (u) => u.name, email: (u) => u.email ?? '', level: (u) => LEVELS.indexOf(u.access_level), created: (u) => u.created_at },
    lang,
  );
  const selected = users?.find((u) => u.name === side.openId);
  const filtered = search !== '' || level !== '' || status !== 'active';

  const panel: Panel | null = side.creating
    ? {
        key: userDraftKey(null),
        label: t('admin.users.newTitle'),
        form: true,
        onBack: side.closeNow,
        content: (
          <NewUserPanel
            groups={groups}
            onClose={side.close}
            onCancel={side.cancel}
            onCreated={(u) => {
              reload();
              side.show(u.name);
            }}
          />
        ),
      }
    : selected
      ? {
          key: userDraftKey(selected.name),
          label: selected.name,
          form: true,
          onBack: side.closeNow,
          url: true,
          content: (
            <UserPanel
              key={selected.name}
              user={selected}
              groups={groups}
              me={session?.name}
              onClose={side.close}
              onCancel={side.cancel}
              onSaved={() => {
                side.closeNow();
                reload();
                focusHeading();
              }}
              onChanged={reload}
            />
          ),
        }
      : null;

  const columns: TableColumn<AdminUser>[] = [
    { key: 'name', header: t('admin.users.user'), flexible: true, sortable: true, fixed: true, minWidth: 180, render: (u) => <b className="cb-strong">{u.name}</b> },
    { key: 'email', card: 'meta', header: t('admin.users.email'), sortable: true, minWidth: 190, render: (u) => <span className="cb-muted">{u.email ?? '—'}</span> },
    { key: 'level', card: 'badge', header: t('admin.users.levelCol'), sortable: true, minWidth: 110, render: (u) => <LevelPill level={u.access_level} /> },
    { key: 'groups', header: t('admin.users.groups'), minWidth: 130, render: (u) => <Tags items={u.groups.map(groupName)} /> },
    { key: 'access', card: 'meta', header: t('admin.users.login'), minWidth: 110, render: (u) => <span className="cb-muted">{access(u)}</span> },
    { key: 'created', card: 'hidden', header: t('admin.users.createdCol'), sortable: true, minWidth: 110, render: (u) => <span className="cb-muted">{date(u.created_at)}</span> },
  ];

  return (
    <SplitView panel={panel} onClose={side.close}>
      <header className="cb-head">
        <div>
          <h1 tabIndex={-1}>{t('nav.users')}</h1>
          <p>{t('admin.users.description')}</p>
        </div>
        <div className="cb-head__end">
          {filtered && (
            <Button variant="ghost" onClick={() => { setSearch(''); setLevel(''); setStatus('active'); }}>
              <X size={15} aria-hidden /> {t('admin.clearFilters')}
            </Button>
          )}
          {layout.resetButton}
          <Button variant="primary" onClick={side.startCreating}>
            <Plus size={15} aria-hidden /> {t('admin.users.new')}
          </Button>
        </div>
      </header>

      <div className="cb-toolbar">
        <FilterBar
          search={
            <label className="cb-search cb-search--grow">
              <Search size={15} aria-hidden />
              <input type="search" value={search} onChange={(e) => setSearch(e.target.value)} placeholder={t('admin.users.search')} aria-label={t('admin.users.search')} />
            </label>
          }
          active={(level ? 1 : 0) + (status !== 'active' ? 1 : 0)}
          onClear={() => { setLevel(''); setStatus('active'); }}
          sheetClassName="cb-phonefilters"
        >
          <Filter label={t('admin.users.levelCol')} value={level} onChange={(v) => setLevel(v as AccessLevel | '')}>
            <option value="">{t('admin.all')}</option>
            {LEVELS.map((l) => (
              <option key={l} value={l}>{t(`admin.level.${l}`)}</option>
            ))}
          </Filter>
          <div className="cb-seg" role="group" aria-label={t('admin.status')}>
            {STATUSES.map((s) => (
              <button key={s} type="button" aria-pressed={status === s} onClick={() => setStatus(s)}>
                {t(`admin.users.filters.${s}`)}
              </button>
            ))}
          </div>
        </FilterBar>
      </div>

      {error && <p role="alert" className="cb-error">{t('admin.loadError')}</p>}

      <Table
        className="cb-table"
        label={t('nav.users')}
        rows={shown}
        getRowKey={(u) => u.name}
        selectedKey={side.creating ? null : side.openId}
        onRowSelect={(u) => side.toggle(u.name)}
        empty={users === null && !error ? <Skeleton rows={4} /> : t(error ? 'admin.loadError' : 'admin.users.empty')}
        sort={sort}
        onSortChange={setSort}
        columns={columns}
        {...layout.tableProps(columns.map((column) => column.key))}
      />
      {side.dialog}
    </SplitView>
  );
}
