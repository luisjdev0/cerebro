// The documentation site: public, with the portal's shell and no session. It must not import anything
// that calls the APIs (lib/api, lib/auth) or a screen of the portal.
import { useEffect, useMemo, useRef, useState, useSyncExternalStore } from 'react';
import { AppShell, TabdeckProvider, useShell, type AppCommand, type NavCategory, type ShellState } from 'tabdeck-ui';
import { ArrowUpRight, ExternalLink } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { Navigate, useLocation, useNavigate } from 'react-router-dom';
import { TopBarControls } from '../components/TopBarControls';
import { useLocale } from '../lib/i18n';
import { getPaintedTheme } from '../lib/preferences';
import { subscribeTheme, THEME } from '../lib/theme';
import { useContent } from './content';
import { DocPage } from './DocPage';
import { DocsHome } from './DocsHome';
import { HOME_URL, pageById, pageUrl, parsePath, sectionById, SECTIONS } from './manifest';
import { cardId, closeTab, fromShellState, parseState, STATE_KEY, toShellState, visit, type TabHint } from './state';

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
  return (
    <div className="cb-flush">
      <DocPage id={id} active={state.activeTabId === tabId} side={side} onStep={onStep} />
    </div>
  );
}

export function DocsApp() {
  const { t } = useTranslation();
  const { lang } = useLocale();
  const content = useContent(lang);
  const theme = useSyncExternalStore(subscribeTheme, getPaintedTheme);
  const location = useLocation();
  const navigate = useNavigate();
  const route = parsePath(location.pathname);
  const active = route.kind === 'page' ? route.page.id : null;
  const [side, setSide] = useState<HTMLDivElement | null>(null);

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

  useEffect(() => {
    document.title = active ? `${content.titles[active] ?? ''} · cerebro docs` : 'cerebro docs';
  }, [active, content]);

  const navigation = useMemo<NavCategory[]>(
    () =>
      SECTIONS.map((section) => ({
        id: section.id,
        label: t(`site.section.${section.id}`),
        icon: section.href ? <ArrowUpRight className="cb-extmark" size={14} /> : undefined,
        panels: section.groups.flatMap((group) =>
          group.slugs.map((slug, i) => {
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
      })),
    [t, lang, content], // eslint-disable-line react-hooks/exhaustive-deps
  );

  // The shell's search finds sections and titles; these add the headings and the text.
  const commands = useMemo<AppCommand[]>(
    () =>
      content.searchable.filter(({ part }) => part.level > 1 || part.text).map(({ page, part }) => {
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
    [t, lang, navigate, content], // eslint-disable-line react-hooks/exhaustive-deps
  );

  // Tabdeck's own words for the two areas of the sidebar and the search.
  const locales = useMemo(
    () => ({
      [lang]: {
        'shell.categories': t('site.sections'),
        'shell.panels': t('site.pages'),
        'search.open': t('site.search'),
        'search.label': t('site.search'),
        'search.goTo': t('site.searchPages'),
        'search.actions': t('site.searchContent'),
      },
    }),
    [t, lang],
  );

  if (route.kind === 'section') {
    const first = route.section.groups[0]?.slugs[0];
    if (first) return <Navigate to={pageUrl(`${route.section.id}/${first}`)} replace />;
    window.location.replace(route.section.href!);
    return null;
  }

  const onStateChange = (next: ShellState) => {
    // A section that is a link leaves the site.
    const href = next.categoryId !== shell.categoryId ? sectionById(next.categoryId ?? '')?.href : undefined;
    if (href) window.location.assign(href);
    const change = fromShellState(shell, next);
    setStored((current) => ({ ...current, shell: change.state }));
    if (change.active !== active) navigate(change.active ? pageUrl(change.active) : HOME_URL);
  };

  return (
    <TabdeckProvider mode={theme} locale={lang} theme={THEME} locales={locales}>
      <AppShell
        className="cb-docs"
        navigation={navigation}
        state={toShellState(shell, active)}
        onStateChange={onStateChange}
        renderView={({ card, tabId }) => {
          const id = card.id.replace(/#page$/, '');
          return pageById(id) ? <PageView id={id} tabId={tabId} side={side} onStep={step} /> : null;
        }}
        home={<DocsHome missing={route.kind === 'missing'} />}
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
            <TopBarControls />
          </>
        }
        commands={commands}
        aside={active ? <div ref={setSide} className="cb-docaside" /> : undefined}
        asideLabel={t('site.onThisPage')}
      />
    </TabdeckProvider>
  );
}
