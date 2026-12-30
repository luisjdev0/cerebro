// The documentation site: public, with the portal's shell and no session. It must not import anything
// that calls the APIs (lib/api, lib/auth) or a screen of the portal.
import { useEffect, useMemo, useState, useSyncExternalStore, type CSSProperties } from 'react';
import { AppShell, TabdeckProvider, useShell, type AppCommand, type NavCategory, type ShellState } from 'tabdeck-ui';
import { ArrowUpRight, ExternalLink } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { Navigate, useLocation, useNavigate } from 'react-router-dom';
import { TopBarControls } from '../components/TopBarControls';
import { useLocale } from '../lib/i18n';
import { getPaintedTheme } from '../lib/preferences';
import { subscribeTheme, THEME } from '../lib/theme';
import { SEARCHABLE, TITLES } from './content';
import { DocPage } from './DocPage';
import { DocsHome } from './DocsHome';
import { HOME_URL, isSoon, pageById, pageUrl, parsePath, sectionById, SECTIONS } from './manifest';
import { cardId, fromShellState, parseState, STATE_KEY, toShellState, visit } from './state';

const read = (): string | null => {
  try {
    return localStorage.getItem(STATE_KEY);
  } catch {
    return null;
  }
};

/** Only the pages that were shown are mounted; each keeps its place while its tab is open. */
function PageView({ id, tabId, side }: { id: string; tabId: string; side: HTMLElement | null }) {
  const { state } = useShell();
  return (
    <div className="cb-flush">
      <DocPage id={id} active={state.activeTabId === tabId} side={side} />
    </div>
  );
}

export function DocsApp() {
  const { t } = useTranslation();
  const { lang } = useLocale();
  const theme = useSyncExternalStore(subscribeTheme, getPaintedTheme);
  const location = useLocation();
  const navigate = useNavigate();
  const route = parsePath(location.pathname);
  const active = route.kind === 'page' ? route.page.id : null;
  const [side, setSide] = useState<HTMLDivElement | null>(null);

  const [stored, setStored] = useState(() => ({ shell: visit(parseState(read()), active), path: location.pathname }));
  // Followed during render (not in an effect), so the tabs never lag one frame behind the address.
  if (stored.path !== location.pathname) setStored({ shell: visit(stored.shell, active), path: location.pathname });
  const { shell } = stored;

  useEffect(() => {
    try {
      localStorage.setItem(STATE_KEY, JSON.stringify(shell));
    } catch {
      /* storage unavailable: the tabs last until the next reload */
    }
  }, [shell]);

  useEffect(() => {
    document.title = active ? `${TITLES[active]} · cerebro docs` : 'cerebro docs';
  }, [active]);

  // The shell has no notion of a section that cannot be opened: it is marked on its button.
  useEffect(() => {
    const buttons = document.querySelectorAll<HTMLElement>('.td-sidebar__area--categories .td-item');
    buttons.forEach((button, i) => {
      const soon = SECTIONS[i] && isSoon(SECTIONS[i]);
      if (!soon) return;
      button.setAttribute('aria-disabled', 'true');
      button.title = t('ui.comingSoon');
    });
  });

  const navigation = useMemo<NavCategory[]>(
    () =>
      SECTIONS.map((section) => ({
        id: section.id,
        label: t(`site.section.${section.id}`),
        icon: isSoon(section) ? <i className="cb-soonmark" /> : section.href ? <ArrowUpRight className="cb-extmark" size={14} /> : undefined,
        panels: section.groups.flatMap((group) =>
          group.slugs.map((slug, i) => {
            const id = `${section.id}/${slug}`;
            return {
              id,
              label: TITLES[id]!,
              // The first page of a group carries its heading (see docs.css).
              icon: group.id && i === 0 ? <i className="cb-groupmark" data-group={t(`site.group.${group.id}`)} /> : undefined,
              cards: [{ id: cardId(id), label: TITLES[id]!, hideHeader: true }],
            };
          }),
        ),
      })),
    [t, lang], // eslint-disable-line react-hooks/exhaustive-deps
  );

  // The shell's search finds sections and titles; these add the headings and the text.
  const commands = useMemo<AppCommand[]>(
    () =>
      SEARCHABLE.filter(({ part }) => part.level > 1 || part.text).map(({ page, part }) => {
        const title = TITLES[page.id]!;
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
    [t, lang, navigate], // eslint-disable-line react-hooks/exhaustive-deps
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
        style={{ '--cb-soon': JSON.stringify(t('ui.comingSoon')) } as CSSProperties}
        navigation={navigation}
        state={toShellState(shell, active)}
        onStateChange={onStateChange}
        renderView={({ card, tabId }) => {
          const id = card.id.replace(/#page$/, '');
          return pageById(id) ? <PageView id={id} tabId={tabId} side={side} /> : null;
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
