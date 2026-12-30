// A ```mermaid block of a page. The library is large, so it is only fetched when a page with a diagram
// is drawn. The diagram keeps a readable size: what does not fit is scrolled or zoomed, not shrunk.
import { useEffect, useLayoutEffect, useRef, useState, useSyncExternalStore } from 'react';
import { Focus, Maximize, Minimize, ZoomIn, ZoomOut } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import type { MermaidConfig } from 'mermaid';
import { mermaidConfig } from '../lib/mermaidConfig';
import { getPaintedTheme } from '../lib/preferences';
import { subscribeTheme } from '../lib/theme';

type Drawing = { svg: string; width: number; height: number };

/** Dispatched once a diagram takes its place, so that the page can correct its scroll position. */
export const DIAGRAM_DRAWN = 'cb:diagram';

const MIN = 0.3;
const MAX = 2.5;
/** A diagram wider than the page starts no smaller than this, and scrolls. */
const READABLE = 0.75;

const COLORS = {
  light: { bg: '#f8fafc', surface: '#ffffff', alt: '#f1f5f9', text: '#0f172a', muted: '#475569', line: '#64748b', border: '#94a3b8', accent: '#dbeafe' },
  dark: { bg: '#0f172a', surface: '#16213a', alt: '#1b2842', text: '#e2e8f0', muted: '#cbd5e1', line: '#94a3b8', border: '#475569', accent: '#1e3a8a' },
};

const config = (theme: 'light' | 'dark'): MermaidConfig => {
  const c = COLORS[theme];
  const fontFamily = "'IBM Plex Sans', system-ui, sans-serif";
  // Mermaid keeps one configuration for the whole portal, so this one goes through the shared settings too.
  return mermaidConfig({
    theme: 'base',
    fontFamily,
    themeVariables: {
      darkMode: theme === 'dark',
      fontFamily,
      fontSize: '14px',
      background: c.bg,
      primaryColor: c.surface,
      primaryTextColor: c.text,
      primaryBorderColor: c.border,
      secondaryColor: c.accent,
      secondaryTextColor: c.text,
      secondaryBorderColor: c.border,
      tertiaryColor: c.alt,
      tertiaryTextColor: c.text,
      tertiaryBorderColor: c.border,
      lineColor: c.line,
      textColor: c.text,
      mainBkg: c.surface,
      nodeBorder: c.border,
      clusterBkg: c.alt,
      clusterBorder: c.border,
      titleColor: c.text,
      edgeLabelBackground: c.bg,
      // Sequence diagrams.
      actorBkg: c.surface,
      actorBorder: c.border,
      actorTextColor: c.text,
      actorLineColor: c.line,
      signalColor: c.line,
      signalTextColor: c.text,
      labelBoxBkgColor: c.alt,
      labelBoxBorderColor: c.border,
      labelTextColor: c.text,
      loopTextColor: c.text,
      noteBkgColor: c.accent,
      noteTextColor: c.text,
      noteBorderColor: c.border,
      activationBkgColor: c.alt,
      activationBorderColor: c.border,
      // State diagrams.
      labelColor: c.text,
      altBackground: c.alt,
      transitionColor: c.line,
      transitionLabelColor: c.text,
      stateLabelColor: c.text,
      // Rows of the entity diagrams.
      attributeBackgroundColorOdd: c.surface,
      attributeBackgroundColorEven: c.alt,
      rowOdd: c.surface,
      rowEven: c.alt,
    },
    flowchart: { useMaxWidth: false, htmlLabels: true },
    sequence: { useMaxWidth: false, mirrorActors: false, wrap: true, width: 130, actorMargin: 30 },
    state: { useMaxWidth: false },
    er: { useMaxWidth: false },
  });
};

// A diagram already drawn is not drawn again: a page keeps its height when it is shown a second time.
const drawn = new Map<string, Drawing>();
// The library keeps one configuration, so diagrams are drawn one at a time.
let queue: Promise<unknown> = Promise.resolve();
let counter = 0;

function draw(source: string, theme: 'light' | 'dark'): Promise<Drawing> {
  const next = queue.then(async () => {
    const known = drawn.get(`${theme}\n${source}`);
    if (known) return known;
    const [{ default: mermaid }] = await Promise.all([import('mermaid'), document.fonts.ready]);
    mermaid.initialize(config(theme));
    const { svg } = await mermaid.render(`cb-mermaid-${++counter}`, source);
    const box = /viewBox="[-\d.]+ [-\d.]+ ([\d.]+) ([\d.]+)"/.exec(svg);
    const drawing = { svg, width: Number(box?.[1] ?? 800), height: Number(box?.[2] ?? 400) };
    drawn.set(`${theme}\n${source}`, drawing);
    return drawing;
  });
  queue = next.catch(() => undefined);
  return next;
}

export function Mermaid({ source }: { source: string }) {
  const { t } = useTranslation();
  const theme = useSyncExternalStore(subscribeTheme, getPaintedTheme);
  const [drawing, setDrawing] = useState<Drawing | null>(() => drawn.get(`${theme}\n${source}`) ?? null);
  const [failed, setFailed] = useState(false);
  // null until the reader zooms: the scale then follows the width of the page.
  const [chosen, setChosen] = useState<number | null>(null);
  const [width, setWidth] = useState(0);
  const [full, setFull] = useState(false);
  const figure = useRef<HTMLElement>(null);
  const box = useRef<HTMLDivElement>(null);
  const drag = useRef<{ x: number; y: number; left: number; top: number } | null>(null);

  useEffect(() => {
    let cancelled = false;
    setFailed(false);
    draw(source, theme).then(
      (result) => !cancelled && setDrawing(result),
      (error) => {
        console.error('diagram', error);
        if (!cancelled) setFailed(true);
      },
    );
    return () => {
      cancelled = true;
    };
  }, [source, theme]);

  // A hidden tab measures nothing: the width is taken when the page is shown.
  useLayoutEffect(() => {
    const element = box.current;
    if (!element) return undefined;
    const measure = () => element.clientWidth && setWidth(element.clientWidth);
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(element);
    return () => observer.disconnect();
  }, [failed]);

  useEffect(() => {
    const change = () => {
      setFull(document.fullscreenElement === figure.current);
      setChosen(null);
    };
    document.addEventListener('fullscreenchange', change);
    return () => document.removeEventListener('fullscreenchange', change);
  }, []);

  const fit = drawing && width ? (width - 24) / drawing.width : 1;
  const scale = chosen ?? Math.min(1, Math.max(fit, READABLE));
  const zoom = (factor: number) => setChosen(Math.min(MAX, Math.max(MIN, scale * factor)));

  useLayoutEffect(() => {
    if (drawing && width) figure.current?.dispatchEvent(new CustomEvent(DIAGRAM_DRAWN, { bubbles: true }));
  }, [drawing, width]);

  if (failed)
    return (
      <div className="cb-mermaid cb-mermaid--error" role="alert">
        <p>{t('flows.diagram.error')}</p>
        <pre>{source}</pre>
      </div>
    );

  const button = (label: string, onClick: () => void, icon: React.ReactNode) => (
    <button type="button" title={label} aria-label={label} onClick={onClick}>
      {icon}
    </button>
  );

  return (
    <figure ref={figure} className="cb-mermaid">
      <div className="cb-mermaid__tools">
        {button(t('flows.diagram.zoomOut'), () => zoom(0.8), <ZoomOut size={15} />)}
        <span>{Math.round(scale * 100)}%</span>
        {button(t('flows.diagram.zoomIn'), () => zoom(1.25), <ZoomIn size={15} />)}
        {button(t('flows.diagram.fit'), () => setChosen(Math.min(1, fit)), <Focus size={15} />)}
        {button(
          t(full ? 'flows.diagram.exitFullscreen' : 'flows.diagram.fullscreen'),
          () => void (full ? document.exitFullscreen() : figure.current?.requestFullscreen()),
          full ? <Minimize size={15} /> : <Maximize size={15} />,
        )}
      </div>
      <div
        ref={box}
        className="cb-mermaid__box"
        tabIndex={0}
        // The mouse drags the diagram; touch scrolls it natively.
        onPointerDown={(e) => {
          if (e.pointerType !== 'mouse' || e.button !== 0) return;
          drag.current = { x: e.clientX, y: e.clientY, left: e.currentTarget.scrollLeft, top: e.currentTarget.scrollTop };
          e.currentTarget.setPointerCapture(e.pointerId);
        }}
        onPointerMove={(e) => {
          if (!drag.current) return;
          e.currentTarget.scrollLeft = drag.current.left - (e.clientX - drag.current.x);
          e.currentTarget.scrollTop = drag.current.top - (e.clientY - drag.current.y);
        }}
        onPointerUp={() => (drag.current = null)}
        onPointerCancel={() => (drag.current = null)}
      >
        {drawing ? (
          <div
            className="cb-mermaid__drawing"
            style={{ width: drawing.width * scale, height: drawing.height * scale }}
            // Drawn by the library from the text of the page, with its strict security level.
            dangerouslySetInnerHTML={{ __html: drawing.svg }}
          />
        ) : (
          <div className="cb-mermaid__wait" />
        )}
      </div>
    </figure>
  );
}
