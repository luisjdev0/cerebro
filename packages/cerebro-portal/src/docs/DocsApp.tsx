// The documentation site: public, with the portal's shell and no session. It must not import anything
// of the portal's signed-in side (lib/api, lib/auth) or one of its screens. The API reference (api/)
// reads the public OpenAPI documents, and calls the APIs only with a token the reader types there.
import { useEffect, useMemo, useRef, useState, useSyncExternalStore, type ReactNode } from 'react';
import { AppShell, TabdeckProvider, useShell, type AppCommand, type NavCategory, type NavPanel, type ShellState } from 'tabdeck-ui';
import { ChevronDown, ChevronRight, ExternalLink } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { Navigate, useLocation, useNavigate } from 'react-router-dom';
import { TopBarControls } from '../components/TopBarControls';
import { useLocale } from '../lib/i18n';
import { getPaintedTheme } from '../lib/preferences';
import { subscribeTheme, THEME } from '../lib/theme';
import { EndpointPage } from './api/EndpointPage';
import { loadSpec, useApi, type ServiceState } from './api/store';
import { useContent } from './content';
import { DocPage } from './DocPage';
import { DocsHome } from './DocsHome';
import { HOME_URL, isEndpoint, LEGAL, pageById, pageUrl, parsePath, SECTIONS } from './manifest';
import { cardId, closeTab, fromShellState, parseState, STATE_KEY, toggleService, toShellState, visit, type TabHint } from './state';

const read = (): string | null => {
  try {
    return localStorage.getItem(STATE_KEY);
  } catch {
    return null;
  }
};

/** Only the pages that were shown are mounted; each keeps its place while its tab is open. */
function PageView({ id, tabId, side, onStep }: { id: string; tabId: string; side: HTMLElement | null; onStep: (from: string, to: string) => void }) {
  const { state } = useShell();
  const active = state.activeTabId === tabId;
  return (
    <div className="cb-flush">
      {isEndpoint(id) ? <EndpointPage id={id} active={active} side={side} /> : <DocPage id={id} active={active} side={side} onStep={onStep} />}
    </div>
  );
}

/** The entry of the sidebar that lists or hides a service's endpoints. It is not a page. */
const TOGGLE = 'api/+';

/**
 * The API section of the sidebar: its overview, then each service and, under it, its endpoints by
 * resource. Every endpoint is in the tree (the shell needs it for tabs and search); docs.css hides
 * those of a closed service.
 */
function apiPanels(services: ServiceState[], wanted: string[], name: (service: string) => string): NavPanel[] {
  const panel = (id: string, label: string, icon: ReactNode): NavPanel => ({ id, label, icon, keepsMenu: id.startsWith(TOGGLE), cards: [{ id: cardId(id), label, hideHeader: true }] });
  const labels = services.flatMap((s) => s.endpoints.map((e) => `${e.method} ${e.path}`));
  const repeated = new Set(labels.filter((label, i) => labels.indexOf(label) !== i));
  const panels = services.flatMap((service) => {
    const header = panel(
      TOGGLE + service.id,
      name(service.id),
      <span className="cb-svc" data-toggle={service.id}>
        <ChevronRight size={14} className="cb-svc__closed" />
        <ChevronDown size={14} className="cb-svc__open" />
        <span className="cb-svc__count">{service.status === 'ready' ? service.endpoints.length : service.status === 'error' ? '!' : '…'}</span>
      </span>,
    );
    const endpoints = service.endpoints.map((e, i) => {
      // The same call exists in several services: the tab has to say which.
      const label = `${e.method} ${e.path}`;
      return panel(
        e.id,
        repeated.has(label) ? `${label} (${name(service.id)})` : label,
        <>
          {e.group !== service.endpoints[i - 1]?.group && <i className="cb-groupmark" data-group={e.group} />}
          <span className="cb-navmethod" data-service={service.id}>
            <span className={`cb-method cb-method--${e.method.toLowerCase()}`}>{e.method}</span>
            <span className="cb-navpath" title={e.path}>{e.path.replace(/\{\w+_id\}/g, '{id}')}</span>
          </span>
        </>,
      );
    });
    return [header, ...endpoints];
  });
  // Tabs of endpoints not read yet (or gone) need a panel too, or the shell would drop them.
  const known = new Set(panels.map((p) => p.id));
  const pending = wanted
    .filter((id) => isEndpoint(id) && !known.has(id))
    .map((id) => panel(id, id.split('/')[2]!, <span className="cb-navpending" />));
  return [...panels, ...pending];
}

export function DocsApp() {
  const { t } = useTranslation();
  const { lang } = useLocale();
  const content = useContent(lang);
  const theme = useSyncExternalStore(subscribeTheme, getPaintedTheme);
  const location = useLocation();
  const navigate = useNavigate();
  const route = parsePath(location.pathname);
  // A legal page exists only where its file does.
  const absent = route.kind === 'page' && route.page.section === LEGAL.id && !(route.page.id in content.markdown);
  const active = route.kind === 'page' && !absent ? route.page.id : null;
  const [side, setSide] = useState<HTMLDivElement | null>(null);

  const { services, byId } = useApi(lang);
  const apiPage = active && isEndpoint(active) ? active : null;

  const hint = location.state as TabHint | null;
  const [stored, setStored] = useState(() => ({ shell: visit(parseState(read()), active, hint), path: location.pathname }));
  // Followed during render (not in an effect), so the tabs never lag one frame behind the address.
  if (stored.path !== location.pathname) setStored({ shell: visit(stored.shell, active, hint), path: location.pathname });
  const { shell } = stored;
  // For the pages, which may keep the callback of an earlier render.
  const latest = useRef({ shell, location });
  latest.current = { shell, location };

  // "Previous" and "next" keep the tab: the new page takes its place, unless it is already open, and
  // then this one closes. Both history entries are told, so that back and forward do the same.
  const step = (from: string, to: string) => {
    const { shell: now, location: where } = latest.current;
    const here = where.pathname + where.hash;
    const at = now.tabs.indexOf(from);
    if (now.tabs.includes(to)) {
      setStored((current) => ({ ...current, shell: closeTab(current.shell, from) }));
      navigate(here, { replace: true, state: { at } satisfies TabHint });
      navigate(pageUrl(to));
    } else {
      navigate(here, { replace: true, state: { swap: to, at } satisfies TabHint });
      navigate(pageUrl(to), { state: { swap: from } satisfies TabHint });
    }
  };

  useEffect(() => {
    try {
      localStorage.setItem(STATE_KEY, JSON.stringify(shell));
    } catch {
      /* storage unavailable: the tabs last until the next reload */
    }
  }, [shell]);

  const title = active ? (byId.get(active)?.summary ?? content.titles[active] ?? '') : '';
  useEffect(() => {
    document.title = title ? `${title} · cerebro docs` : 'cerebro docs';
  }, [title]);

  const wanted = (apiPage && !shell.tabs.includes(apiPage) ? [...shell.tabs, apiPage] : shell.tabs).join(' ');
  const navigation = useMemo<NavCategory[]>(
    () =>
      [...SECTIONS, ...(LEGAL.groups[0]!.slugs.some((slug) => `legal/${slug}` in content.markdown) ? [LEGAL] : [])].map((section) => ({
        id: section.id,
        label: t(`site.section.${section.id}`),
        panels: [
          ...section.groups.flatMap((group) =>
            group.slugs.filter((slug) => section !== LEGAL || `legal/${slug}` in content.markdown).map((slug, i) => {
              const id = `${section.id}/${slug}`;
              const title = content.titles[id] ?? '';
              return {
                id,
                label: title,
                // The first page of a group carries its heading (see docs.css).
                icon: group.id && i === 0 ? <i className="cb-groupmark" data-group={t(`site.group.${group.id}`)} /> : undefined,
                cards: [{ id: cardId(id), label: title, hideHeader: true }],
              };
            }),
          ),
          ...(section.id === 'api' ? apiPanels(services, wanted.split(' '), (service) => t(`site.api.service.${service}`)) : []),
        ],
      })),
    [t, lang, content, services, wanted], // eslint-disable-line react-hooks/exhaustive-deps
  );

  // The shell's search finds sections and titles (of an endpoint: its method and path); these add the
  // headings and the text, and the endpoints by what they do.
  const commands = useMemo<AppCommand[]>(
    () => [
      ...content.searchable.filter(({ part }) => part.level > 1 || part.text).map(({ page, part }) => {
        const title = content.titles[page.id]!;
        const top = part.level === 1;
        return {
          id: `${page.id}#${part.id}`,
          // The title alone is already a result: the opening text is listed by its first sentence.
          label: top ? `${part.text.split(/(?<=\.)\s/)[0]!.slice(0, 90)}` : part.heading,
          path: `${t(`site.section.${page.section}`)} › ${title}`,
          keywords: [part.text],
          run: () => navigate(pageUrl(page.id) + (top ? '' : `#${part.id}`)),
        };
      }),
      ...services.flatMap((service) =>
        service.endpoints.map((e) => ({
          id: e.id,
          label: e.summary,
          path: `${t(`site.api.service.${service.id}`)} › ${e.method} ${e.path}`,
          keywords: [e.url, e.description],
          run: () => navigate(pageUrl(e.id)),
        })),
      ),
    ],
    [t, lang, navigate, content, services], // eslint-disable-line react-hooks/exhaustive-deps
  );

  // Tabdeck's own words for the two areas of the sidebar and the search.
  const locales = useMemo(
    () => ({
      [lang]: {
        'shell.categories': t('site.sections'),
        'shell.panels': t(shell.categoryId === 'api' ? 'site.api.endpoints' : 'site.pages'),
        'search.open': t('site.search'),
        'search.label': t('site.search'),
        'search.goTo': t('site.searchPages'),
        'search.actions': t('site.searchContent'),
        'menu.onePanel': t('site.menuOnePage'),
        'menu.panels': t('site.menuPages'),
      },
    }),
    [t, lang, shell.categoryId],
  );

  if (route.kind === 'moved') return <Navigate to={pageUrl(route.to) + location.hash} replace />;

  if (route.kind === 'section') {
    const first = route.section.groups[0]?.slugs[0];
    const slug = route.section === LEGAL ? LEGAL.groups[0]!.slugs.find((name) => `legal/${name}` in content.markdown) : first;
    if (slug) return <Navigate to={pageUrl(`${route.section.id}/${slug}`)} replace />;
  }

  const onStateChange = (next: ShellState) => {
    // Picking a service in the sidebar only opens or closes its list: no tab comes of it.
    const toggled = next.tabs.map((tab) => tab.view.id.replace(/#page$/, '')).find((id) => id.startsWith(TOGGLE));
    if (toggled) {
      const service = toggled.slice(TOGGLE.length);
      const failed = services.find((s) => s.id === service && s.status === 'error');
      if (failed) void loadSpec(failed.id);
      setStored((current) => ({ ...current, shell: toggleService(current.shell, service) }));
      return;
    }
    const change = fromShellState(shell, next);
    setStored((current) => ({ ...current, shell: change.state }));
    if (change.active !== active) navigate(change.active ? pageUrl(change.active) : HOME_URL);
  };

  const open = shell.openServices ?? [];
  return (
    <TabdeckProvider mode={theme} locale={lang} theme={THEME} locales={locales}>
      <AppShell
        className={['cb-docs', ...open.map((service) => `cb-open-${service}`)].join(' ')}
        navigation={navigation}
        state={toShellState(shell, active)}
        onStateChange={onStateChange}
        renderView={({ card, tabId }) => {
          const id = card.id.replace(/#page$/, '');
          return pageById(id) ? <PageView id={id} tabId={tabId} side={side} onStep={step} /> : null;
        }}
        home={<DocsHome missing={route.kind === 'missing' || route.kind === 'section' || absent} />}
        brand={
          <span className="flex items-center gap-2 text-[15px]">
            <img src="/logo.svg" alt="" className="size-6" />
            {t('appName')}
            <span className="cb-brandsub">{t('site.brand')}</span>
          </span>
        }
        actions={
          <>
            <a className="cb-toportal" href="/" title={t('site.goToPortal')} aria-label={t('site.goToPortal')}>
              <span>{t('site.goToPortal')}</span>
              <ExternalLink size={14} aria-hidden />
            </a>
            <TopBarControls docsLink={false} />
          </>
        }
        commands={commands}
        aside={active ? <div ref={setSide} className="cb-docaside" /> : undefined}
        asideLabel={t(apiPage ? 'site.api.try' : 'site.onThisPage')}
      />
    </TabdeckProvider>
  );
}
