// The layout of the Memory screens: the page and, docked at its side, the panel of what is selected.
// Where there is no room to dock it, the same panel is drawn over the page.
import { useEffect, useId, useRef, useState, type KeyboardEvent, type PointerEvent as RPointerEvent, type ReactNode } from 'react';
import { X } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { Credits } from './Credits';

const WIDTH_KEY = 'cerebro.sidePanelWidth';
const MIN_W = 320;
const DEFAULT_W = 380;
/** Below this width of the whole screen, docking the panel would squeeze the page. */
const DOCK_FROM = 860;

function loadWidth(): number {
  try {
    const n = Number(localStorage.getItem(WIDTH_KEY));
    return Number.isFinite(n) && n >= MIN_W ? n : DEFAULT_W;
  } catch {
    return DEFAULT_W;
  }
}

const FOCUSABLE = 'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex="0"]';

/** For when what opened the panel no longer exists (deleted, forgotten). Runs after the panel closes. */
export const focusHeading = () => void setTimeout(() => document.querySelector<HTMLElement>('.cb-head h1')?.focus());

export type Panel = {
  /** Changes when the panel shows something else: focus moves into it again. */
  key: string;
  label: string;
  content: ReactNode;
};

export function SplitView({ panel, onClose, children }: { panel: Panel | null; onClose: () => void; children: ReactNode }) {
  const { t } = useTranslation();
  const rootRef = useRef<HTMLDivElement>(null);
  const mainRef = useRef<HTMLDivElement>(null);
  const panelRef = useRef<HTMLElement>(null);
  const opener = useRef<HTMLElement | null>(null);
  const [total, setTotal] = useState(() => window.innerWidth);
  const [width, setWidth] = useState(loadWidth);
  const drag = useRef<{ x: number; w: number; dir: number } | null>(null);
  const overlay = total < DOCK_FROM;
  const max = Math.max(MIN_W, Math.min(720, total - 440));
  const shown = Math.min(width, max);
  const key = panel?.key;

  useEffect(() => {
    const el = rootRef.current!;
    const observer = new ResizeObserver(() => setTotal(el.clientWidth));
    observer.observe(el);
    return () => observer.disconnect();
  }, []);

  // Focus goes into the panel when it opens and back to what opened it when it closes.
  const wasOpen = useRef(false);
  useEffect(() => {
    if (key === undefined) {
      if (!wasOpen.current) return;
      wasOpen.current = false;
      const back = opener.current?.isConnected ? opener.current : mainRef.current?.querySelector<HTMLElement>('h1');
      back?.focus();
      return;
    }
    wasOpen.current = true;
    const el = panelRef.current;
    if (el && !el.querySelector('[data-autofocus]:focus')) (el.querySelector<HTMLElement>('[data-autofocus]') ?? el).focus();
  }, [key]);

  const save = (w: number) => {
    const next = Math.max(MIN_W, Math.min(max, w));
    setWidth(next);
    try {
      localStorage.setItem(WIDTH_KEY, String(next));
    } catch {
      /* the width just will not be remembered */
    }
  };
  const rtl = () => getComputedStyle(rootRef.current!).direction === 'rtl';
  const onSeparatorKey = (e: KeyboardEvent) => {
    if (e.key !== 'ArrowLeft' && e.key !== 'ArrowRight') return;
    e.preventDefault();
    save(shown + ((e.key === 'ArrowLeft') !== rtl() ? 24 : -24));
  };
  const onPointerDown = (e: RPointerEvent<HTMLDivElement>) => {
    drag.current = { x: e.clientX, w: shown, dir: rtl() ? -1 : 1 };
    e.currentTarget.setPointerCapture(e.pointerId);
  };
  const onPointerMove = (e: RPointerEvent<HTMLDivElement>) => {
    const d = drag.current;
    if (d) save(d.w + (d.x - e.clientX) * d.dir);
  };

  const onKeyDown = (e: KeyboardEvent<HTMLElement>) => {
    const target = e.target as HTMLElement;
    // Dialogs are portalled elsewhere but their events still bubble here.
    if (!panel || e.defaultPrevented || !e.currentTarget.contains(target)) return;
    if (e.key === 'Escape') {
      // Escape in a filled search field only clears it.
      if (target instanceof HTMLInputElement && target.type === 'search' && target.value) return;
      e.preventDefault();
      onClose();
    } else if (e.key === 'Tab' && overlay && panelRef.current?.contains(target)) {
      const items = [...panelRef.current.querySelectorAll<HTMLElement>(FOCUSABLE)];
      const edge = e.shiftKey ? items[0] : items[items.length - 1];
      if (target === edge || target === panelRef.current) {
        e.preventDefault();
        (e.shiftKey ? items[items.length - 1] : items[0])?.focus();
      }
    }
  };

  return (
    <div ref={rootRef} className="cb-split" data-overlay={overlay || undefined}>
      <div
        ref={mainRef}
        className="cb-main"
        inert={overlay && panel !== null}
        onFocus={(e) => (opener.current = e.target as HTMLElement)}
        onKeyDown={onKeyDown}
      >
        <div className="cb-page">
          {children}
          <Credits className="cb-credits" />
        </div>
      </div>
      {panel && (
        <aside
          ref={panelRef}
          className="cb-drawer"
          aria-label={panel.label}
          role={overlay ? 'dialog' : undefined}
          aria-modal={overlay || undefined}
          tabIndex={-1}
          style={overlay ? undefined : { width: shown }}
          onKeyDown={onKeyDown}
        >
          {!overlay && (
            <div
              role="separator"
              aria-orientation="vertical"
              aria-label={t('memory.panel.resize')}
              aria-valuenow={shown}
              aria-valuemin={MIN_W}
              aria-valuemax={max}
              tabIndex={0}
              className="cb-resizer"
              onPointerDown={onPointerDown}
              onPointerMove={onPointerMove}
              onPointerUp={() => (drag.current = null)}
              onPointerCancel={() => (drag.current = null)}
              onKeyDown={onSeparatorKey}
            />
          )}
          {panel.content}
        </aside>
      )}
    </div>
  );
}

/** Header, scrolling body and footer of a panel. */
export function PanelFrame({ title, heading, onClose, footer, children }: {
  /** Plain heading; or `heading` for something richer above the body. */
  title?: string;
  heading?: ReactNode;
  onClose: () => void;
  footer?: ReactNode;
  children: ReactNode;
}) {
  const { t } = useTranslation();
  const id = useId();
  return (
    <>
      <header className="cb-drawer__head">
        {heading ?? <h2 id={id}>{title}</h2>}
        <button type="button" className="cb-icon" aria-label={t('memory.panel.close')} title={t('memory.panel.close')} onClick={onClose}>
          <X size={16} aria-hidden />
        </button>
      </header>
      <div className="cb-drawer__body">{children}</div>
      {footer && <footer className="cb-drawer__foot">{footer}</footer>}
    </>
  );
}
