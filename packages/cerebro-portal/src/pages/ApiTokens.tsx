import { useCallback, useEffect, useState } from 'react';
import { Plus, Search, X } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { Button } from 'tabdeck-ui';
import { FilterBar, Table, type TableColumn } from 'tabdeck-ui/data';
import { ModuleTags, Switch, Tags, useAdminError } from '../components/adminUi';
import { useShortDate } from '../components/dates';
import { Filter, Skeleton } from '../components/listParts';
import { Badge } from '../components/parts';
import { SplitView, type Panel } from '../components/SplitView';
import { NEW_TOKEN, NewTokenPanel, TokenPanel } from '../components/TokenPanels';
import { useColumnLayout } from '../components/useColumnLayout';
import { useListPanel } from '../components/useListPanel';
import { listTokens, listUsers, revokeToken, setTokenActive, type AdminUser, type ApiToken } from '../lib/admin';
import { filterTokens, restrictedModules, sortRows, tokenState, type Sort, type TokenState } from '../lib/adminForms';
import { useLocale } from '../lib/i18n';
import { useIntent } from '../lib/intents';

const STATES: TokenState[] = ['on', 'off', 'revoked'];
const STATE_LABEL: Record<TokenState, string> = { on: 'admin.tokens.statusOnPlural', off: 'admin.tokens.statusOffPlural', revoked: 'admin.tokens.statusRevokedPlural' };

export function ApiTokens() {
  const { t } = useTranslation();
  const { lang } = useLocale();
  const date = useShortDate();
  const errMsg = useAdminError();
  const [tokens, setTokens] = useState<ApiToken[] | null>(null);
  const [users, setUsers] = useState<AdminUser[]>([]);
  const [loadFailed, setLoadFailed] = useState(false);
  const [actionError, setActionError] = useState<string>();
  const [search, setSearch] = useState('');
  const [state, setState] = useState<TokenState | 'all'>('all');
  const [sessions, setSessions] = useState(false);
  const [sort, setSort] = useState<Sort>({ key: 'created', direction: 'descending' });
  const [busyId, setBusyId] = useState<string | null>(null);
  // Leaving the panel while it shows a secret loses it for good: the question says so.
  const [secretShown, setSecretShown] = useState(false);
  const side = useListPanel(
    'token',
    'tokens.new',
    { create: NEW_TOKEN, edit: () => null },
    secretShown ? { title: t('admin.tokens.leaveTitle'), description: t('admin.tokens.leaveDesc') } : undefined,
  );
  useIntent('tokens', side.startCreating);
  const layout = useColumnLayout('cerebro.admin.tokensColumns');
  if (secretShown && !side.creating) setSecretShown(false);

  const reload = useCallback(() => {
    Promise.all([listTokens(), listUsers()]).then(
      ([tk, us]) => {
        setTokens(tk);
        setUsers(us);
        setLoadFailed(false);
      },
      () => setLoadFailed(true),
    );
  }, []);
  useEffect(reload, [reload]);

  const owner = (tk: ApiToken) => (tk.user_id ? (users.find((u) => u.id === tk.user_id) ?? null) : null);
  const ownerName = (tk: ApiToken) => (tk.user_id ? (owner(tk)?.name ?? t('admin.tokens.unknownUser')) : t('admin.tokens.service'));
  const shown = sortRows(filterTokens(tokens ?? [], search, state, sessions, ownerName), sort, { name: (tk) => tk.name, owner: ownerName, created: (tk) => tk.created_at }, lang);
  const selected = tokens?.find((tk) => tk.id === side.openId);
  const filtered = search !== '' || state !== 'all' || sessions;

  const change = async (tk: ApiToken, action: () => Promise<ApiToken>) => {
    setBusyId(tk.id);
    setActionError(undefined);
    try {
      const updated = await action();
      setTokens((list) => list && list.map((x) => (x.id === updated.id ? { ...x, ...updated } : x)));
    } catch (e) {
      setActionError(errMsg(e));
    } finally {
      setBusyId(null);
    }
  };
  const toggle = (tk: ApiToken, active: boolean) => void change(tk, () => setTokenActive(tk.id, active));

  const panel: Panel | null = side.creating
    ? {
        key: NEW_TOKEN,
        label: t('admin.tokens.newTitle'),
        form: true,
        // A secret on screen cannot be shown again, so leaving it asks first.
        onBack: secretShown ? side.close : side.closeNow,
        content: (
          <NewTokenPanel
            users={users}
            onClose={side.close}
            onCancel={side.cancel}
            onDone={side.closeNow}
            onCreated={() => {
              setSecretShown(true);
              side.forgetNew();
              reload();
            }}
          />
        ),
      }
    : selected
      ? {
          key: selected.id,
          label: selected.name,
          url: true,
          content: (
            <TokenPanel
              key={selected.id}
              token={selected}
              owner={owner(selected)}
              busy={busyId === selected.id}
              error={actionError}
              onToggle={(active) => toggle(selected, active)}
              onRevoke={() => void change(selected, () => revokeToken(selected.name))}
              onClose={side.close}
            />
          ),
        }
      : null;

  const columns: TableColumn<ApiToken>[] = [
    { key: 'name', header: t('admin.tokens.token'), flexible: true, sortable: true, fixed: true, minWidth: 200, render: (tk) => <b className="cb-strong">{tk.name}</b> },
    { key: 'owner', card: 'meta', header: t('admin.tokens.owner'), sortable: true, minWidth: 120, render: (tk) => <span className="cb-muted">{ownerName(tk)}</span> },
    { key: 'permissions', header: t('admin.tokens.permissions'), minWidth: 110, render: (tk) => <Tags items={tk.scopes} /> },
    {
      key: 'scope',
      header: t('admin.tokens.scope'),
      minWidth: 130,
      render: (tk) => <ModuleTags modules={tk.allowed_modules} restricted={restrictedModules(tk.module_scopes)} none={t('admin.tokens.allOfUser')} />,
    },
    { key: 'created', card: 'meta', header: t('admin.tokens.createdCol'), sortable: true, minWidth: 110, render: (tk) => <span className="cb-muted">{date(tk.created_at)}</span> },
    {
      key: 'active', card: 'actions',
      header: t('admin.tokens.active'),
      minWidth: 100,
      render: (tk) =>
        tk.revoked_at ? (
          <Badge>{t('admin.tokens.statusRevoked')}</Badge>
        ) : (
          <Switch
            checked={tokenState(tk) === 'on'}
            disabled={busyId === tk.id}
            label={t(tk.disabled_at === null ? 'admin.tokens.turnOff' : 'admin.tokens.turnOn', { name: tk.name })}
            onChange={(next) => toggle(tk, next)}
          />
        ),
    },
  ];

  return (
    <SplitView panel={panel} onClose={side.close}>
      <header className="cb-head">
        <div>
          <h1 tabIndex={-1}>{t('nav.tokens')}</h1>
          <p>{t('admin.tokens.description')}</p>
        </div>
        <div className="cb-head__end">
          {filtered && (
            <Button variant="ghost" onClick={() => { setSearch(''); setState('all'); setSessions(false); }}>
              <X size={15} aria-hidden /> {t('admin.clearFilters')}
            </Button>
          )}
          {layout.resetButton}
          <Button variant="primary" onClick={side.startCreating}>
            <Plus size={15} aria-hidden /> {t('admin.tokens.new')}
          </Button>
        </div>
      </header>

      <div className="cb-toolbar">
        <FilterBar
          search={
            <label className="cb-search cb-search--grow">
              <Search size={15} aria-hidden />
              <input type="search" value={search} onChange={(e) => setSearch(e.target.value)} placeholder={t('admin.tokens.search')} aria-label={t('admin.tokens.search')} />
            </label>
          }
          active={(state !== 'all' ? 1 : 0) + (sessions ? 1 : 0)}
          onClear={() => { setState('all'); setSessions(false); }}
          sheetClassName="cb-phonefilters"
        >
          <Filter label={t('admin.status')} value={state} onChange={(v) => setState(v as TokenState | 'all')}>
            <option value="all">{t('admin.all')}</option>
            {STATES.map((s) => (
              <option key={s} value={s}>{t(STATE_LABEL[s])}</option>
            ))}
          </Filter>
          <label className="cb-check">
            <input type="checkbox" checked={sessions} onChange={(e) => setSessions(e.target.checked)} />
            {t('admin.tokens.showSessions')}
          </label>
        </FilterBar>
      </div>

      {loadFailed && <p role="alert" className="cb-error">{t('admin.loadError')}</p>}
      {actionError && <p role="alert" className="cb-error">{actionError}</p>}

      <Table
        className="cb-table"
        label={t('nav.tokens')}
        rows={shown}
        getRowKey={(tk) => tk.id}
        selectedKey={side.creating ? null : side.openId}
        onRowSelect={(tk) => {
          setActionError(undefined);
          side.toggle(tk.id);
        }}
        empty={tokens === null && !loadFailed ? <Skeleton rows={4} /> : t(loadFailed ? 'admin.loadError' : 'admin.tokens.empty')}
        sort={sort}
        onSortChange={setSort}
        columns={columns}
        {...layout.tableProps(columns.map((column) => column.key))}
      />
      <p className="cb-muted cb-legend">{t('admin.tokens.legend')}</p>
      {side.dialog}
    </SplitView>
  );
}
