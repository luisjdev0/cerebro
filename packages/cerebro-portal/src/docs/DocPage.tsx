// One page in its tab. Its headings are listed in the shell's side panel while it is the active one.
import { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { ArrowLeft, ArrowRight } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { useLocation, useNavigate } from 'react-router-dom';
import { Credits } from '../components/Credits';
import { Markdown } from '../components/Markdown';
import { activeHeading, tocEntries, type Heading } from '../lib/outline';
import { CONTENT, TITLES } from './content';
import { PAGES, pageUrl } from './manifest';

const smooth = (): ScrollBehavior => (matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth');

function PageLink({ id, back }: { id: string; back?: boolean }) {
  const { t } = useTranslation();
  const navigate = useNavigate();
  return (
    <a
      className={back ? 'cb-pagelink' : 'cb-pagelink cb-pagelink--next'}
      href={pageUrl(id)}
      onClick={(e) => {
        if (e.button !== 0 || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return;
        e.preventDefault();
        navigate(pageUrl(id));
      }}
    >
      <small>{t(back ? 'site.previous' : 'site.next')}</small>
      <span>
        {back && <ArrowLeft size={14} aria-hidden />}
        {TITLES[id]}
        {!back && <ArrowRight size={14} aria-hidden />}
      </span>
    </a>
  );
}

export function DocPage({ id, active, side }: { id: string; active: boolean; side: HTMLElement | null }) {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const location = useLocation();
  const [headings, setHeadings] = useState<Heading[]>([]);
  const [current, setCurrent] = useState(0);
  const scroller = useRef<HTMLDivElement>(null);
  const position = useRef(0);
  // A section picked in the list stays marked until the person scrolls again.
  const picked = useRef(false);
  const toc = tocEntries(headings);
  const at = PAGES.findIndex((page) => page.id === id);
  const previous = PAGES[at - 1];
  const next = PAGES[at + 1];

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
    setCurrent(Math.max(0, toc.findIndex((h) => h.id === anchor)));
    target.scrollIntoView({ behavior, block: 'start' });
  };
  const release = () => {
    picked.current = false;
  };

  // A hidden tab loses its scroll position: put it back when it is shown.
  useLayoutEffect(() => {
    if (active && scroller.current) scroller.current.scrollTop = position.current;
  }, [active]);
  // An address with an anchor goes to its heading (a link, a search result, a reload).
  useEffect(() => {
    if (!active || !headings.length || !location.hash) return;
    let anchor = location.hash.slice(1);
    try {
      anchor = decodeURIComponent(anchor);
    } catch {
      /* keep the raw fragment */
    }
    jump(anchor, 'auto');
  }, [location.key, headings]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(spy, [headings, active]); // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <div
      ref={scroller}
      className="cb-docpage"
      onScroll={() => {
        if (!active || !scroller.current) return;
        position.current = scroller.current.scrollTop;
        spy();
      }}
      onWheel={release}
      onTouchStart={release}
      onPointerDown={release}
      onKeyDown={release}
    >
      <article className="cb-docpage__column">
        <Markdown onHeadings={setHeadings} onSiteLink={navigate} copyCode>
          {CONTENT[id] ?? ''}
        </Markdown>
        <nav className="cb-pager-links" aria-label={t('site.pager')}>
          {previous && <PageLink id={previous.id} back />}
          {next && <PageLink id={next.id} />}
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
