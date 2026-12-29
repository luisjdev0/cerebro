import { useCallback, useEffect, useMemo, useState, useSyncExternalStore, type ComponentType } from 'react';
import { flushSync } from 'react-dom';
import { Brain, DatabaseBackup, FileText, Folder, KeyRound, Library, List, ScrollText, ShieldCheck, Users, Workflow, type LucideIcon } from 'lucide-react';
import { LogOut } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { Navigate, useLocation, useNavigate } from 'react-router-dom';
import { AppShell, TabdeckProvider, useShell, type NavCategory, type ShellState } from 'tabdeck-ui';
import { useAuth } from '../lib/auth';
import { useLocale } from '../lib/i18n';
import { clearDrafts, hasDrafts } from '../lib/drafts';
import { getPaintedTheme, subscribePaint } from '../lib/preferences';
import { allowedPanels, cardId, CATEGORIES, categoryOf, fromShellState, panelFromPath, parseShell, shellStorageKey, toShellState, urlFor, visit, type CategoryId, type PanelId } from '../lib/shell';
import { Access } from '../pages/Access';
import { ApiTokens } from '../pages/ApiTokens';
import { Backup } from '../pages/Backup';
import { Contexts } from '../pages/Contexts';
import { Dashboard } from '../pages/Dashboard';
import { Documents } from '../pages/Documents';
import { Logs } from '../pages/Logs';
import { Records } from '../pages/Records';
import { Workflows } from '../pages/Workflows';
import { Credits } from './Credits';
import { Confirm } from './memoryParts';
import { TopBarControls } from './TopBarControls';

// A `flush` page lays itself out to the edges of the view and draws its own footer.
const PANEL_UI: Record<PanelId, { label: string; icon: LucideIcon; page: ComponentType; flush?: boolean }> = {
  contexts: { label: 'nav.contexts', icon: Folder, page: Contexts, flush: true },
  memory: { label: 'nav.records', icon: List, page: Records, flush: true },
  documents: { label: 'nav.documents', icon: FileText, page: Documents },
  workflows: { label: 'nav.workflows', icon: Workflow, page: Workflows },
  users: { label: 'nav.admin', icon: Users, page: Access },
  tokens: { label: 'nav.tokens', icon: KeyRound, page: ApiTokens },
  logs: { label: 'nav.logs', icon: ScrollText, page: Logs },
  backup: { label: 'nav.backup', icon: DatabaseBackup, page: Backup },
};
const CATEGORY_UI: Record<CategoryId, { label: string; icon: LucideIcon }> = {
  memory: { label: 'nav.memory', icon: Brain },
  knowledge: { label: 'nav.knowledge', icon: Library },
  admin: { label: 'nav.administration', icon: ShieldCheck },
};

// Page backgrounds and text of Ixchel, so the pages blend into the shell.
const THEME = {
  // The series are shades of the brand blue, ending on slate.
  light: { background: '#f8fafc', text: '#0f172a', accent: '#2563eb', series1: '#2563eb', series2: '#60a5fa', series3: '#1e3a8a', series4: '#93c5fd', series5: '#94a3b8' },
  dark: { background: '#0f172a', text: '#cdd6e2', accent: '#60a5fa', series1: '#3b82f6', series2: '#93c5fd', series3: '#1d4ed8', series4: '#dbeafe', series5: '#64748b' },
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

// Changes in the same frame as the theme class on <html>, so the cross-fade covers the shell too.
const subscribeTheme = (notify: () => void) => subscribePaint(() => flushSync(notify));

/** The signed-in portal. Keyed by user in App, so nothing of one user's tabs reaches another. */
export function Shell() {
  const { t } = useTranslation();
  const { lang } = useLocale();
  const theme = useSyncExternalStore(subscribeTheme, getPaintedTheme);
  const { session, logout, canSee, isAdmin } = useAuth();
  const location = useLocation();
  const navigate = useNavigate();
  const panel = panelFromPath(location.pathname);
  const allowed = allowedPanels(canSee, isAdmin);
  const denied = panel !== null && !allowed.includes(panel);
  const key = shellStorageKey(session?.name ?? '');
  const route = location.pathname + location.search;

  const [stored, setStored] = useState(() => ({
    shell: visit(parseShell(read(key)), denied ? null : panel, location.search, true),
    route,
    pathname: location.pathname,
  }));
  // Followed during render (not in an effect), so the tabs never lag one frame behind the URL.
  if (stored.route !== route) {
    const shell = visit(stored.shell, denied ? null : panel, location.search, stored.pathname !== location.pathname);
    setStored({ shell, route, pathname: location.pathname });
  }
  const { shell } = stored;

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
            .filter((id) => categoryOf(id) === category)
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
  const [leaving, setLeaving] = useState(false);

  if (denied) return <Navigate to="/" replace />;

  const onStateChange = (next: ShellState) => {
    const change = fromShellState(shell, next);
    setStored((current) => ({ ...current, shell: change.shell }));
    // The router is not using transitions (main.tsx): the tabs and the URL change in one render.
    if (change.active !== panel) navigate(urlFor(change.shell, change.active));
  };

  return (
    <TabdeckProvider mode={theme} locale={lang} theme={THEME}>
      <AppShell
        navigation={navigation}
        state={toShellState(shell, panel)}
        onStateChange={onStateChange}
        renderView={({ tabId, panel: view }) => <TabContent tabId={tabId} page={PANEL_UI[view.id as PanelId].page} flush={PANEL_UI[view.id as PanelId].flush} />}
        home={<TabContent tabId={null} page={Dashboard} />}
        brand={
          <span className="flex items-center gap-2 text-[15px]">
            <img src="/logo.svg" alt="" className="size-6" />
            {t('appName')}
          </span>
        }
        actions={<TopBarControls />}
        session={
          session && {
            name: session.name,
            detail: t(`admin.level.${session.access_level}`, { defaultValue: session.access_level }),
            onSignOut: () => (hasDrafts() ? setLeaving(true) : void logout()),
          }
        }
      />
      <Confirm
        open={leaving}
        onOpenChange={setLeaving}
        title={t('memory.panel.discardTitle')}
        description={t('memory.panel.discardDesc')}
        confirmLabel={t('memory.panel.discard')}
        cancelLabel={t('memory.panel.keep')}
        icon={LogOut}
        onConfirm={() => void logout()}
      />
    </TabdeckProvider>
  );
}
