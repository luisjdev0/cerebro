import { useEffect, useMemo, useRef, useState, useSyncExternalStore, type ComponentType } from 'react';
import { AlarmClock, Brain, CalendarDays, Link2, FileTerminal, MonitorSmartphone, DatabaseBackup, FileText, Folder, FolderOpen, History, KeyRound, List, ScrollText, ShieldCheck, Plug, ChartGantt, ChartNoAxesGantt, ListTodo, User, Users as UsersIcon, Workflow, type LucideIcon } from 'lucide-react';
import { LogOut, Undo2 } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { Navigate, useLocation, useNavigate } from 'react-router-dom';
import { AppShell, TabdeckProvider, useShell, type NavCategory, type ShellState } from 'tabdeck-ui';
import { AccountContext, getProfile, listSessions, type Profile } from '../lib/account';
import { useAuth } from '../lib/auth';
import { useLocale } from '../lib/i18n';
import { docDraftKey, DocTabsContext, type DocTabs } from '../lib/docTabs';
import { clearDrafts, dropDraft, hasDraft, hasDrafts } from '../lib/drafts';
import { getPaintedTheme } from '../lib/preferences';
import { subscribeTheme, THEME } from '../lib/theme';
import { activeTab, allowedPanels, cardId, CATEGORIES, categoryOf, closeDoc, docKeyOf, docTabId, fromShellState, itemFromUrl, kindOf, panelFromPath, PANEL_PATHS, parseShell, redirectFor, shellStorageKey, toShellState, UNLISTED, updateDoc, urlFor, visit, type UnlistedPanel, type CategoryId, type PanelId, type PortalShell } from '../lib/shell';
import { Account } from '../pages/Account';
import { ApiTokens } from '../pages/ApiTokens';
import { Backup } from '../pages/Backup';
import { Calendar } from '../pages/Calendar';
import { Connections } from '../pages/Connections';
import { Devices } from '../pages/Devices';
import { Categories } from '../pages/Categories';
import { Contexts } from '../pages/Contexts';
import { Dashboard } from '../pages/Dashboard';
import { Documents } from '../pages/Documents';
import { FlowCategories } from '../pages/FlowCategories';
import { Flows } from '../pages/Flows';
import { Groups } from '../pages/Groups';
import { Integrations } from '../pages/Integrations';
import { Logs } from '../pages/Logs';
import { MyTasks } from '../pages/MyTasks';
import { Projects } from '../pages/Projects';
import { Records } from '../pages/Records';
import { Runs } from '../pages/Runs';
import { Schedules } from '../pages/Schedules';
import { Scripts } from '../pages/Scripts';
import { Timeline } from '../pages/Timeline';
import { Users } from '../pages/Users';
import { ConnectTab } from './ConnectTab';
import { Credits } from './Credits';
import { EventTab } from './EventTab';
import { DocumentTab } from './DocumentTab';
import { NewDocumentTab } from './NewDocumentTab';
import { docUrl } from '../lib/documents';
import { FlowTab } from './FlowTab';
import { ProjectTab } from './ProjectTab';
import { ScheduleTab } from './ScheduleTab';
import { Confirm } from './parts';
import { TopBarControls } from './TopBarControls';
import { allowedActions } from '../lib/commands';
import { requestIntent, type Intent } from '../lib/intents';
import { setLangPreference, setThemePreference } from '../lib/preferences';
import { LANGS } from '../lib/i18n';

// A `flush` page lays itself out to the edges of the view and draws its own footer.
const PANEL_UI: Record<Exclude<PanelId, UnlistedPanel>, { label: string; icon: LucideIcon; page: ComponentType; flush?: boolean }> = {
  contexts: { label: 'nav.contexts', icon: Folder, page: Contexts, flush: true },
  memory: { label: 'nav.records', icon: List, page: Records, flush: true },
  categories: { label: 'nav.categories', icon: FolderOpen, page: Categories, flush: true },
  documents: { label: 'nav.documents', icon: List, page: Documents, flush: true },
  flowCategories: { label: 'nav.categories', icon: FolderOpen, page: FlowCategories, flush: true },
  workflows: { label: 'nav.workflows', icon: Workflow, page: Flows, flush: true },
  runs: { label: 'nav.runs', icon: History, page: Runs, flush: true },
  projects: { label: 'nav.projects', icon: Folder, page: Projects, flush: true },
  myTasks: { label: 'nav.myTasks', icon: ListTodo, page: MyTasks, flush: true },
  timeline: { label: 'nav.timeline', icon: ChartNoAxesGantt, page: Timeline, flush: true },
  calendar: { label: 'nav.calendar', icon: CalendarDays, page: Calendar, flush: true },
  connections: { label: 'nav.connections', icon: Link2, page: Connections, flush: true },
  devices: { label: 'nav.devices', icon: MonitorSmartphone, page: Devices, flush: true },
  schedules: { label: 'nav.schedules', icon: AlarmClock, page: Schedules, flush: true },
  scripts: { label: 'nav.scripts', icon: FileTerminal, page: Scripts, flush: true },
  users: { label: 'nav.users', icon: User, page: Users, flush: true },
  groups: { label: 'nav.groups', icon: UsersIcon, page: Groups, flush: true },
  tokens: { label: 'nav.tokens', icon: KeyRound, page: ApiTokens, flush: true },
  logs: { label: 'nav.logs', icon: ScrollText, page: Logs, flush: true },
  integrations: { label: 'nav.integrations', icon: Plug, page: Integrations, flush: true },
  backup: { label: 'nav.backup', icon: DatabaseBackup, page: Backup, flush: true },
};
const CATEGORY_UI: Record<CategoryId, { label: string; icon: LucideIcon }> = {
  memory: { label: 'nav.memory', icon: Brain },
  documents: { label: 'nav.documents', icon: FileText },
  flows: { label: 'nav.flows', icon: Workflow },
  planner: { label: 'nav.planner', icon: ChartGantt },
  calendar: { label: 'nav.calendar', icon: CalendarDays },
  schedules: { label: 'nav.schedules', icon: AlarmClock },
  admin: { label: 'nav.administration', icon: ShieldCheck },
};

const icon = (Icon: LucideIcon) => <Icon size={17} strokeWidth={1.8} />;

const read = (key: string): string | null => {
  try {
    return localStorage.getItem(key);
  } catch {
    return null;
  }
};

/** The content of a tab. Only the active one is mounted: the pages read their state from the URL. */
function TabContent({ tabId, page: Page, flush }: { tabId: string | null; page: ComponentType; flush?: boolean }) {
  const { state } = useShell();
  if (state.activeTabId !== tabId) return null;
  if (flush) {
    return (
      <div className="cb-flush">
        <Page />
      </div>
    );
  }
  return (
    <div className="flex flex-1 flex-col gap-4">
      <div className="flex-1 space-y-6 md:p-2">
        <Page />
      </div>
      <Credits />
    </div>
  );
}

/** The signed-in portal. Keyed by user in App, so nothing of one user's tabs reaches another. */
export function Shell() {
  const { t } = useTranslation();
  const { lang } = useLocale();
  const theme = useSyncExternalStore(subscribeTheme, getPaintedTheme);
  const { session, logout, canSee, isAdmin } = useAuth();
  const location = useLocation();
  const navigate = useNavigate();
  // An address of an earlier version: nothing is opened for it, only for where it leads.
  const redirect = redirectFor(location.pathname, location.search);
  const panel = redirect ? null : panelFromPath(location.pathname);
  const allowed = allowedPanels(canSee, isAdmin);
  const denied = panel !== null && !allowed.includes(panel);
  const key = shellStorageKey(session?.name ?? '');
  const route = location.pathname + location.search;

  // A new document tab is named by whoever opens it, until the document arrives.
  const title = (location.state as { docTitle?: string } | null)?.docTitle;
  // What the address shows: moving between documents or flows changes screen with the same path.
  const screen = `${location.pathname}?${itemFromUrl(panel, location.search)?.ref ?? ''}`;

  const [stored, setStored] = useState(() => ({
    shell: visit(parseShell(read(key)), denied ? null : panel, location.search, true, title),
    route,
    screen,
  }));
  // Followed during render (not in an effect), so the tabs never lag one frame behind the URL.
  if (stored.route !== route) {
    const shell = visit(stored.shell, denied ? null : panel, location.search, stored.screen !== screen, title);
    setStored({ shell, route, screen });
  }
  const { shell } = stored;
  const active = denied ? null : activeTab(shell, panel, location.search);
  // For what answers later (a request, a dialog), which must act on the tabs as they are then.
  const latest = useRef({ shell, active });
  latest.current = { shell, active };

  useEffect(() => {
    try {
      localStorage.setItem(key, JSON.stringify(shell));
    } catch {
      /* storage unavailable: the tabs last until the next reload */
    }
  }, [key, shell]);

  // The shell's search would open behind a sheet or dialog of a page: leave Ctrl+K / Cmd+K alone then.
  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (!(event.ctrlKey || event.metaKey) || event.key.toLowerCase() !== 'k') return;
      const dialogs = [...document.querySelectorAll('[role="dialog"], [role="alertdialog"]')];
      if (dialogs.some((dialog) => !dialog.closest('.td-shell'))) event.preventDefault();
    };
    window.addEventListener('keydown', onKeyDown, true);
    return () => window.removeEventListener('keydown', onKeyDown, true);
  }, []);

  const navigation = useMemo<NavCategory[]>(
    () =>
      CATEGORIES.map((category) => ({
          id: category,
          label: t(CATEGORY_UI[category].label),
          icon: icon(CATEGORY_UI[category].icon),
          panels: allowed
            .filter((id): id is Exclude<PanelId, UnlistedPanel> => categoryOf(id) === category && !(UNLISTED as readonly PanelId[]).includes(id))
            .map((id) => ({
              id,
              label: t(PANEL_UI[id].label),
              icon: icon(PANEL_UI[id].icon),
              cards: [{ id: cardId(id), label: t(PANEL_UI[id].label), icon: icon(PANEL_UI[id].icon), hideHeader: true }],
            })),
        }))
        .filter((category) => category.panels.length),
    // `allowed` is rebuilt on every render; its content is what matters.
    [t, lang, allowed.join()], // eslint-disable-line react-hooks/exhaustive-deps
  );

  // Unsaved forms live in memory: warn before a reload drops them, and forget them with the session.
  useEffect(() => {
    const onBeforeUnload = (event: BeforeUnloadEvent) => {
      if (hasDrafts()) event.preventDefault();
    };
    window.addEventListener('beforeunload', onBeforeUnload);
    return () => {
      window.removeEventListener('beforeunload', onBeforeUnload);
      clearDrafts();
    };
  }, []);
  // The avatar menu and the account page show what the session alone does not carry.
  const [profile, setProfile] = useState<Profile | null>(null);
  const [profileFailed, setProfileFailed] = useState(false);
  useEffect(() => {
    getProfile().then(setProfile, () => setProfileFailed(true));
  }, []);
  // How many, for the account menu: asked again each time it opens.
  const [openSessions, setOpenSessions] = useState<number>();
  const [leaving, setLeaving] = useState(false);
  const signOut = () => (hasDrafts() ? setLeaving(true) : void logout());
  const [closing, setClosing] = useState<string | null>(null);

  // The router is not using transitions (main.tsx): the tabs and the URL change in one render.
  const apply = (next: PortalShell) => {
    latest.current = { ...latest.current, shell: next };
    setStored((current) => ({ ...current, shell: next }));
  };
  const closeDocTab = (docKey: string) => {
    dropDraft(docDraftKey(docKey));
    const current = latest.current;
    const closed = closeDoc(current.shell, docKey);
    if (closed.shell === current.shell) return;
    apply(closed.shell);
    if (current.active === docTabId(docKey)) navigate(urlFor(closed.shell, closed.left), { replace: true });
  };
  // The tab of a new document gives way to what comes next: the document, or the list.
  const closeNewDocument = (to: string, docTitle?: string) => {
    const current = latest.current.shell;
    apply({ ...current, tabs: current.tabs.filter((tab) => tab !== 'newDocument') });
    navigate(to, { replace: true, state: docTitle ? { docTitle } : undefined });
  };
  const docTabs: DocTabs = {
    docs: shell.docs,
    close: closeDocTab,
    update: (docKey, changes) => {
      const current = latest.current;
      const result = updateDoc(current.shell, docKey, changes);
      if (result.shell === current.shell) return;
      apply(result.shell);
      const own = docTabId(docKey);
      if (current.active !== own) return;
      const url = urlFor(result.shell, result.duplicate ?? own);
      if (url !== urlFor(current.shell, own)) navigate(url, { replace: true });
    },
  };

  if (denied) return <Navigate to="/" replace />;
  if (redirect) return <Navigate to={redirect} replace />;

  // With no category at all (no modules) the account needs one of its own to be shown in.
  const views: NavCategory[] = navigation.length
    ? navigation
    : [{ id: 'account', label: t('account.title'), panels: [{ id: 'account', label: t('account.title'), cards: [] }] }];
  // A panel of a category that is not on screen, when there is one, so that nothing is marked.
  const shownCategory = shell.categoryId ?? views[0]!.id;
  const host = (views.find((category) => category.id !== shownCategory) ?? views[0]!).panels[0]!.id;
  const level = session ? t(`admin.level.${session.access_level}`, { defaultValue: session.access_level }) : '';

  const onStateChange = (next: ShellState) => {
    const change = fromShellState(shell, next, active);
    // A card opened from the Home was counted by the shell; the sidebar and the menu pick a panel.
    const opened = change.active !== active && change.active !== null && docKeyOf(change.active) === null ? cardId(change.active as PanelId) : null;
    if (opened && (next.usage?.[opened] ?? 0) === (shell.usage?.[opened] ?? 0)) {
      change.shell = { ...change.shell, usage: { ...change.shell.usage, [opened]: (shell.usage?.[opened] ?? 0) + 1 } };
    }
    // Closing a document with unsaved changes asks first; the tab stays until the answer.
    const unsaved = Object.keys(shell.docs).find((docKey) => !change.shell.docs[docKey] && hasDraft(docDraftKey(docKey)));
    if (unsaved) {
      setClosing(unsaved);
      return;
    }
    for (const docKey of Object.keys(shell.docs)) if (!change.shell.docs[docKey]) dropDraft(docDraftKey(docKey));
    apply(change.shell);
    if (change.active !== active) navigate(urlFor(change.shell, change.active));
  };

  const goToAccount = (intent: Intent) => {
    requestIntent(intent);
    navigate(PANEL_PATHS.account);
  };
  const words = (key: string) => t(`commands.words.${key}`).split(' ');
  const where = (id: PanelId) => {
    const category = categoryOf(id);
    if (id === 'account' || id === 'newDocument' || !category) return t('account.title');
    // Once, when the screen is named like its category.
    return [...new Set([t(CATEGORY_UI[category].label), t(PANEL_UI[id].label)])].join(' › ');
  };
  const commands = [
    ...allowedActions(allowed, profile?.master ?? false).map((action) => ({
      id: action.id,
      label: t(`commands.${action.id}`),
      category: categoryOf(action.panel) ?? undefined,
      path: where(action.panel),
      keywords: words(action.words),
      run: () => {
        requestIntent('intent' in action ? action.intent : action.panel);
        navigate(urlFor(latest.current.shell, action.panel));
      },
    })),
    ...(['light', 'dark', 'system'] as const).map((value) => ({
      id: `theme-${value}`,
      label: t(`themes.${value}`),
      path: t('commands.preferences'),
      keywords: words('theme'),
      run: () => setThemePreference(value),
    })),
    ...[...LANGS.map(({ code }) => code), 'system' as const].map((value) => ({
      id: `lang-${value}`,
      label: t(`commands.lang.${value}`),
      path: t('commands.preferences'),
      keywords: words('language'),
      run: () => setLangPreference(value),
    })),
    { id: 'account', label: t('account.title'), keywords: words('account'), run: () => navigate(PANEL_PATHS.account) },
    { id: 'signOut', label: t('commands.signOut'), keywords: words('signOut'), run: signOut },
  ];

  return (
    <TabdeckProvider mode={theme} locale={lang} theme={THEME}>
      <AccountContext.Provider value={{ profile, failed: profileFailed, setProfile, signOut }}>
      <DocTabsContext.Provider value={docTabs}>
      <AppShell
        navigation={views}
        className={active === 'account' ? 'cb-on-account' : undefined}
        state={toShellState(shell, active, { host, title: t('account.title'), newDocument: t('docs.form.newTitle') })}
        onStateChange={onStateChange}
        renderView={({ tabId, panel: view }) => {
          const ui = PANEL_UI[view.id as keyof typeof PANEL_UI];
          return <TabContent tabId={tabId} page={ui.page} flush={ui.flush} />;
        }}
        renderItem={({ id, tabId }) => {
          if (id === 'account') {
            return (
              <div className="cb-flush">
                <Account active={active === 'account'} />
              </div>
            );
          }
          if (id === 'newDocument') {
            if (active !== 'newDocument') return null;
            return (
              <div className="cb-flush">
                <NewDocumentTab
                  onClose={() => closeNewDocument(PANEL_PATHS.documents)}
                  onCreated={(d) => closeNewDocument(docUrl(d.category, d.slug), d.title)}
                />
              </div>
            );
          }
          const kind = kindOf(shell.docs[id] ?? {});
          if (kind === 'project') {
            // Only the one on view: it loads again when its tab is shown.
            if (docKeyOf(active ?? 'documents') !== id) return null;
            return (
              <div className="cb-flush">
                <ProjectTab docKey={id} />
              </div>
            );
          }
          if (kind === 'schedule') {
            // Stays mounted out of sight: what is being written is only here.
            if (!isAdmin) return null;
            return (
              <div className="cb-flush">
                <ScheduleTab docKey={id} />
              </div>
            );
          }
          if (kind === 'event' || kind === 'connection') {
            // Both stay mounted out of sight: what is being written is only here.
            if (!canSee('calendar')) return null;
            const Form = kind === 'event' ? EventTab : ConnectTab;
            return (
              <div className="cb-flush">
                <Form docKey={id} />
              </div>
            );
          }
          const Item = kind === 'flow' ? FlowTab : DocumentTab;
          return (
            <div className="cb-flush">
              <Item docKey={id} active={docKeyOf(active ?? 'documents') === id} tabId={tabId} />
            </div>
          );
        }}
        home={<TabContent tabId={null} page={Dashboard} />}
        brand={
          <span className="flex items-center gap-2 text-[15px]">
            <img src="/logo.svg" alt="" className="size-6" />
            {t('appName')}
          </span>
        }
        actions={<TopBarControls />}
        commands={commands}
        session={
          session && {
            name: session.name,
            detail: profile?.email ?? undefined,
            badge: (
              <span className="cb-pill" data-level={session.access_level}>
                {level}
              </span>
            ),
            profileLabel: t('account.title'),
            onProfile: () => navigate(PANEL_PATHS.account),
            onOpen: () => void listSessions().then((list) => setOpenSessions(list.length), () => setOpenSessions(undefined)),
            items: [
              // The master user's password lives in the server environment.
              ...(profile?.master
                ? []
                : [{ id: 'password', label: t('commands.changePassword'), icon: icon(KeyRound), run: () => goToAccount('account') }]),
              { id: 'sessions', label: t('account.menuSessions'), icon: icon(MonitorSmartphone), meta: openSessions, run: () => goToAccount('sessions') },
            ],
            onSignOut: signOut,
          }
        }
      />
      </DocTabsContext.Provider>
      </AccountContext.Provider>
      <Confirm
        open={closing !== null}
        onOpenChange={(open) => !open && setClosing(null)}
        title={t('ui.discardTitle')}
        description={t('ui.discardDesc')}
        confirmLabel={t('ui.discard')}
        cancelLabel={t('ui.keep')}
        icon={Undo2}
        onConfirm={() => {
          if (closing) closeDocTab(closing);
          setClosing(null);
        }}
      />
      <Confirm
        open={leaving}
        onOpenChange={setLeaving}
        title={t('ui.discardTitle')}
        description={t('ui.discardDesc')}
        confirmLabel={t('ui.discard')}
        cancelLabel={t('ui.keep')}
        icon={LogOut}
        onConfirm={() => void logout()}
      />
    </TabdeckProvider>
  );
}
