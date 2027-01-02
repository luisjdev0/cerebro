// One page in its tab. Its headings are listed in the shell's side panel while it is the active one.
import { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { ArrowLeft, ArrowRight, Download } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { useLocation, useNavigate } from 'react-router-dom';
import { useLocale } from '../lib/i18n';
import { Credits } from '../components/Credits';
import { Markdown } from '../components/Markdown';
import { activeHeading, tocEntries, type Heading } from '../lib/outline';
import { CHANGELOG_PAGE } from './changelog';
import { useContent } from './content';
import { DIAGRAM_DRAWN, Mermaid } from './Mermaid';
import { PAGES, pageUrl } from './manifest';

const BLOCKS = { mermaid: (source: string) => <Mermaid source={source} /> };

const smooth = (): ScrollBehavior => (matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth');

function PageLink({ id, title, back, onGo }: { id: string; title: string; back?: boolean; onGo: () => void }) {
  const { t } = useTranslation();
  return (
    <a
      className={back ? 'cb-pagelink' : 'cb-pagelink cb-pagelink--next'}
      href={pageUrl(id)}
      onClick={(e) => {
        if (e.button !== 0 || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return;
        e.preventDefault();
        onGo();
      }}
    >
      <small>{t(back ? 'site.previous' : 'site.next')}</small>
      <span>
        {back && <ArrowLeft size={14} aria-hidden />}
        {title}
        {!back && <ArrowRight size={14} aria-hidden />}
      </span>
    </a>
  );
}

/**
 * Where the reader is, as a heading and how far into its section: it survives a change of language,
 * where the same sections have other lengths.
 */
type Place = { section: number; into: number };

/** Where each section of the page starts, in scroll pixels: the top, one per heading and the end. */
function sections(box: HTMLElement): number[] {
  const top = box.getBoundingClientRect().top - box.scrollTop;
  const headings = [...box.querySelectorAll('.md :is(h1, h2, h3, h4, h5, h6)')];
  return [0, ...headings.map((h) => h.getBoundingClientRect().top - top), box.scrollHeight];
}

export function DocPage({ id, active, side, onStep }: { id: string; active: boolean; side: HTMLElement | null; onStep: (from: string, to: string) => void }) {
  const { t } = useTranslation();
  const { lang } = useLocale();
  const content = useContent(lang);
  const markdown = content.markdown[id] ?? '';
  const navigate = useNavigate();
  const location = useLocation();
  const [headings, setHeadings] = useState<Heading[]>([]);
  const [current, setCurrent] = useState(0);
  const scroller = useRef<HTMLDivElement>(null);
  const place = useRef<Place>({ section: 0, into: 0 });
  // The history entry whose anchor was already followed: a change of language must not follow it again.
  const followed = useRef<string>(undefined);
  // A section picked in the list stays marked until the person scrolls again.
  const picked = useRef(false);
  // The anchor last gone to, until the person scrolls: diagrams drawn above it move it.
  const aimed = useRef<string>(undefined);
  // The changelog repeats Added, Fixed… under every version: its index lists only the versions.
  const toc = tocEntries(headings).filter((h) => id !== CHANGELOG_PAGE || h.level <= 2);
  const at = PAGES.findIndex((page) => page.id === id);
  // The legal pages are outside the reading order.
  const previous = at < 0 ? undefined : PAGES[at - 1];
  const next = at < 0 ? undefined : PAGES[at + 1];

  const find = (anchor: string) => scroller.current?.querySelector<HTMLElement>(`[id="${CSS.escape(anchor)}"]`);
  const spy = () => {
    const box = scroller.current;
    if (!box || picked.current) return;
    const line = box.getBoundingClientRect().top + 24;
    const tops = toc.map((h) => (find(h.id)?.getBoundingClientRect().top ?? Infinity) - line);
    setCurrent(activeHeading(tops, box.scrollTop > 0 && box.scrollTop + box.clientHeight >= box.scrollHeight - 2));
  };
  const jump = (anchor: string, behavior: ScrollBehavior = smooth()) => {
    const target = find(anchor);
    if (!target) return;
    picked.current = true;
    aimed.current = anchor;
    setCurrent(Math.max(0, toc.findIndex((h) => h.id === anchor)));
    target.scrollIntoView({ behavior, block: 'start' });
  };
  const release = () => {
    picked.current = false;
    aimed.current = undefined;
  };

  const keepPlace = () => {
    const box = scroller.current!;
    const starts = sections(box);
    // The last entry is the end of the page, not a section.
    const section = Math.max(0, starts.slice(0, -1).filter((start) => start <= box.scrollTop + 1).length - 1);
    const length = starts[section + 1]! - starts[section]!;
    place.current = { section, into: length > 0 ? (box.scrollTop - starts[section]!) / length : 0 };
  };
  // A diagram takes its height after the page is drawn: put the reader back where they were.
  useEffect(() => {
    const box = scroller.current;
    if (!active || !box) return undefined;
    const settle = () => {
      if (aimed.current) return find(aimed.current)?.scrollIntoView({ block: 'start' });
      const starts = sections(box);
      const { section, into } = place.current;
      if (section < starts.length - 1) box.scrollTop = starts[section]! + into * (starts[section + 1]! - starts[section]!);
    };
    box.addEventListener(DIAGRAM_DRAWN, settle);
    return () => box.removeEventListener(DIAGRAM_DRAWN, settle);
  }, [active]);
  // A hidden tab loses its scroll position, and another language moves it: put the reader back.
  useLayoutEffect(() => {
    const box = scroller.current;
    if (!active || !box) return;
    const starts = sections(box);
    const { section, into } = place.current;
    if (section < starts.length - 1) box.scrollTop = starts[section]! + into * (starts[section + 1]! - starts[section]!);
  }, [active, markdown]);
  // An address with an anchor goes to its heading (a link, a search result, a reload).
  useEffect(() => {
    if (!active || !headings.length || followed.current === location.key) return;
    followed.current = location.key;
    if (!location.hash) return;
    let anchor = location.hash.slice(1);
    try {
      anchor = decodeURIComponent(anchor);
    } catch {
      /* keep the raw fragment */
    }
    jump(anchor, 'auto');
  }, [location.key, headings, active]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(spy, [headings, active]); // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <div
      ref={scroller}
      className="cb-docpage"
      onScroll={() => {
        if (!active || !scroller.current) return;
        keepPlace();
        spy();
      }}
      onWheel={release}
      onTouchStart={release}
      onPointerDown={release}
      onKeyDown={release}
    >
      <article className="cb-docpage__column">
        <Markdown anchors={content.anchors[id]} onHeadings={setHeadings} onSiteLink={navigate} copyCode blocks={BLOCKS}>
          {markdown}
        </Markdown>
        {id === 'api/overview' && (
          // Generated with the rest of the API description: scripts/generate_postman.py.
          <a className="cb-download" href="/cerebro.postman_collection.json" download>
            <Download size={15} aria-hidden />
            {t('site.api.collection')}
          </a>
        )}
        <nav className="cb-pager-links" aria-label={t('site.pager')}>
          {previous && <PageLink id={previous.id} title={content.titles[previous.id] ?? ''} back onGo={() => onStep(id, previous.id)} />}
          {next && <PageLink id={next.id} title={content.titles[next.id] ?? ''} onGo={() => onStep(id, next.id)} />}
        </nav>
        <Credits className="cb-credits" />
      </article>
      {active &&
        side &&
        createPortal(
          <nav className="cb-docside__scroll" aria-label={t('site.onThisPage')}>
            <section>
              <h3>{t('site.onThisPage')}</h3>
              <div className="cb-toc">
                {toc.map((h, i) => (
                  <button
                    key={h.id}
                    type="button"
                    aria-current={i === current ? 'location' : undefined}
                    style={{ paddingInlineStart: 8 + 12 * (h.level - Math.min(...toc.map((x) => x.level))) }}
                    onClick={() => jump(h.id)}
                  >
                    {h.text}
                  </button>
                ))}
              </div>
            </section>
          </nav>,
          side,
        )}
    </div>
  );
}
