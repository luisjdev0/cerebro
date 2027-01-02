// The layout of the Memory and Documents screens: the page and, docked at its side, the panel of what is selected.
// Where there is no room to dock it, the same panel is drawn over the page.
import { createContext, useCallback, useContext, useEffect, useId, useRef, useState, useSyncExternalStore, type KeyboardEvent, type PointerEvent as RPointerEvent, type ReactNode } from 'react';
import { ArrowLeft, X } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { Sheet, usePhone } from 'tabdeck-ui';
import { Credits } from './Credits';

const WIDTH_KEY = 'cerebro.sidePanelWidth';
const MIN_W = 320;
const DEFAULT_W = 380;
/** Below this width of the whole screen, docking a panel would squeeze the page. */
const DOCK_FROM = 860;

function loadWidth(): number {
  try {
    const n = Number(localStorage.getItem(WIDTH_KEY));
    return Number.isFinite(n) && n >= MIN_W ? n : DEFAULT_W;
  } catch {
    return DEFAULT_W;
  }
}

// One width for every docked panel, also for those of tabs that stay mounted out of sight.
let sharedWidth: number | null = null;
const listeners = new Set<() => void>();
const readWidth = () => (sharedWidth ??= loadWidth());
const subscribeWidth = (listener: () => void) => {
  listeners.add(listener);
  return () => void listeners.delete(listener);
};
function storeWidth(w: number) {
  sharedWidth = w;
  listeners.forEach((listener) => listener());
  try {
    localStorage.setItem(WIDTH_KEY, String(w));
  } catch {
    /* the width just will not be remembered */
  }
}

/**
 * What every panel docked at the end of a screen shares: its width (remembered), its limits, the handle
 * that changes it and when the screen is too narrow to dock (`overlay`, no handle then).
 * `root` is the element that holds the screen and the panel.
 */
export function useSidePanel(root: HTMLElement | null) {
  const { t } = useTranslation();
  const [total, setTotal] = useState(() => window.innerWidth);
  const stored = useSyncExternalStore(subscribeWidth, readWidth);
  const drag = useRef<{ x: number; w: number; dir: number } | null>(null);
  const overlay = total < DOCK_FROM;
  const max = Math.max(MIN_W, Math.min(720, total - 440));
  const width = Math.min(stored, max);

  useEffect(() => {
    if (!root) return;
    // A tab out of sight measures nothing: it keeps the layout it had.
    const observer = new ResizeObserver(() => root.clientWidth && setTotal(root.clientWidth));
    observer.observe(root);
    return () => observer.disconnect();
  }, [root]);

  const save = useCallback((w: number) => storeWidth(Math.max(MIN_W, Math.min(max, w))), [max]);
  const rtl = () => getComputedStyle(root!).direction === 'rtl';
  const reset = () => storeWidth(DEFAULT_W);
  const onKeyDown = (e: KeyboardEvent) => {
    if (e.key === 'Enter') {
      e.preventDefault();
      reset();
      return;
    }
    if (e.key !== 'ArrowLeft' && e.key !== 'ArrowRight') return;
    e.preventDefault();
    save(width + ((e.key === 'ArrowLeft') !== rtl() ? 24 : -24));
  };
  const onPointerDown = (e: RPointerEvent<HTMLDivElement>) => {
    if (e.button !== 0) return;
    drag.current = { x: e.clientX, w: width, dir: rtl() ? -1 : 1 };
    e.currentTarget.setPointerCapture(e.pointerId);
  };
  const onPointerMove = (e: RPointerEvent<HTMLDivElement>) => {
    const d = drag.current;
    // A click, and so a double click, must not change the size.
    if (d && e.clientX !== d.x) save(d.w + (d.x - e.clientX) * d.dir);
  };

  const resizer = overlay ? null : (
    <div
      role="separator"
      aria-orientation="vertical"
      aria-label={t('ui.resizePanel')}
      aria-valuenow={width}
      aria-valuemin={MIN_W}
      aria-valuemax={max}
      tabIndex={0}
      className="cb-resizer"
      onPointerDown={onPointerDown}
      onPointerMove={onPointerMove}
      onPointerUp={() => (drag.current = null)}
      onPointerCancel={() => (drag.current = null)}
      onKeyDown={onKeyDown}
      onDoubleClick={reset}
    />
  );
  return { overlay, width, resizer };
}

const FOCUSABLE = 'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex="0"]';

/** For when what opened the panel no longer exists (deleted, forgotten). Runs after the panel closes. */
export const focusHeading = () => void setTimeout(() => document.querySelector<HTMLElement>('.cb-head h1')?.focus());

export type Panel = {
  /** Changes when the panel shows something else: focus moves into it again. */
  key: string;
  label: string;
  content: ReactNode;
  /** A form: on a phone it takes the whole screen instead of coming up as a sheet. */
  form?: boolean;
  /** What the phone's Back button does to a form. It keeps what was typed. */
  onBack?: () => void;
  /** It is named by the address, so the router already answers to Back. */
  url?: boolean;
};

/** Set in a panel that fills a phone screen: its header offers going back instead of closing. */
const PhoneBack = createContext<(() => void) | null>(null);

export function SplitView({ panel, onClose, children }: { panel: Panel | null; onClose: () => void; children: ReactNode }) {
  const [root, setRoot] = useState<HTMLDivElement | null>(null);
  const mainRef = useRef<HTMLDivElement>(null);
  const panelRef = useRef<HTMLElement>(null);
  const opener = useRef<HTMLElement | null>(null);
  const phone = usePhone();
  const side = useSidePanel(root);
  const { width } = side;
  const overlay = side.overlay || phone;
  const resizer = phone ? null : side.resizer;
  const key = panel?.key;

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
    // On a phone focusing a field would open the keyboard over the panel that just came up.
    if (el && !el.querySelector('[data-autofocus]:focus')) ((!phone && el.querySelector<HTMLElement>('[data-autofocus]')) || el).focus();
  }, [key]);

  const onKeyDown = (e: KeyboardEvent<HTMLElement>) => {
    const target = e.target as HTMLElement;
    // Dialogs are portalled elsewhere but their events still bubble here.
    if (!panel || e.defaultPrevented || !e.currentTarget.contains(target)) return;
    if (e.key === 'Escape') {
      // Escape on the open list of a drop-down only closes that list.
      if (target instanceof HTMLOptionElement) return;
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
    <div ref={setRoot} className="cb-split" data-overlay={overlay || undefined}>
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
      {panel && phone && (
        <Sheet
          key={panel.form ? 'screen' : 'sheet'}
          mode={panel.form ? 'screen' : 'sheet'}
          label={panel.label}
          onClose={onClose}
          onBack={panel.url ? false : (panel.onBack ?? onClose)}
          initialFocus={panelRef}
        >
          <div ref={panelRef as React.RefObject<HTMLDivElement>} className="cb-split cb-drawer cb-phonepanel" tabIndex={-1}>
            <PhoneBack.Provider value={panel.form ? (panel.onBack ?? onClose) : null}>{panel.content}</PhoneBack.Provider>
          </div>
        </Sheet>
      )}
      {panel && !phone && (
        <aside
          ref={panelRef}
          className="cb-drawer"
          aria-label={panel.label}
          role={overlay ? 'dialog' : undefined}
          aria-modal={overlay || undefined}
          tabIndex={-1}
          style={overlay ? undefined : { width }}
          onKeyDown={onKeyDown}
        >
          {resizer}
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
  const back = useContext(PhoneBack);
  return (
    <>
      <header className="cb-drawer__head" data-td-sheet-drag>
        {back && (
          <button type="button" className="cb-icon" aria-label={t('ui.back')} title={t('ui.back')} onClick={back}>
            <ArrowLeft size={18} className="rtl:-scale-x-100" aria-hidden />
          </button>
        )}
        {heading ?? <h2 id={id}>{title}</h2>}
        {!back && (
          <button type="button" className="cb-icon" aria-label={t('ui.closePanel')} title={t('ui.closePanel')} onClick={onClose}>
            <X size={16} aria-hidden />
          </button>
        )}
      </header>
      <div className="cb-drawer__body">{children}</div>
      {footer && <footer className="cb-drawer__foot">{footer}</footer>}
    </>
  );
}
