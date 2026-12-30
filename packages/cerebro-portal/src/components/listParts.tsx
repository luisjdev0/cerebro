// What the list screens share: filter chips, the pager, and what they remember.
import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from 'react';
import { useTranslation } from 'react-i18next';
import { Button } from 'tabdeck-ui';
import type { DataView } from 'tabdeck-ui/data';
import { getOpen, setOpen } from '../lib/drafts';

export const PAGE_SIZES = [10, 20, 50, 100];

export function Filter({ label, value, disabled, onChange, children }: {
  label: string;
  value: string;
  disabled?: boolean;
  onChange: (value: string) => void;
  children: ReactNode;
}) {
  return (
    <label className="cb-chip">
      <span>{label}</span>
      <select value={value} disabled={disabled} onChange={(e) => onChange(e.target.value)}>
        {children}
      </select>
    </label>
  );
}

export function useDebounced<T>(value: T, ms = 350): T {
  const [v, setV] = useState(value);
  useEffect(() => {
    const h = setTimeout(() => setV(value), ms);
    return () => clearTimeout(h);
  }, [value, ms]);
  return v;
}

function read(key: string): string | null {
  try {
    return localStorage.getItem(key);
  } catch {
    return null;
  }
}
function write(key: string, value: string) {
  try {
    localStorage.setItem(key, value);
  } catch {
    /* not remembered */
  }
}

/** Rows per page, remembered per browser. */
export function usePageSize(storageKey: string) {
  const [size, setSize] = useState(() => {
    const n = Number(read(storageKey));
    return PAGE_SIZES.includes(n) ? n : 10;
  });
  return [size, (n: number) => { write(storageKey, String(n)); setSize(n); }] as const;
}

/** Cards or table, remembered per browser. */
export function useDataView(storageKey: string) {
  const [view, setView] = useState<DataView>(() => (read(storageKey) === 'table' ? 'table' : 'cards'));
  return [view, (next: DataView) => { write(storageKey, next); setView(next); }] as const;
}

export function Pager({ barRef, summary, paged, page, pages, pageSize, onPageSize, onPage }: {
  barRef: React.Ref<HTMLDivElement>;
  summary: string;
  /** Search results are not paged. */
  paged: boolean;
  page: number;
  pages: number;
  pageSize: number;
  onPageSize: (n: number) => void;
  onPage: (page: number) => void;
}) {
  const { t } = useTranslation();
  return (
    <div ref={barRef} className="cb-pager">
      <span className="cb-push">{summary}</span>
      {paged && (
        <>
          <Filter label={t('ui.pageSize')} value={String(pageSize)} onChange={(v) => onPageSize(Number(v))}>
            {PAGE_SIZES.map((n) => (
              <option key={n} value={n}>{n}</option>
            ))}
          </Filter>
          <Button disabled={page <= 1} onClick={() => onPage(page - 1)}>{t('ui.previous')}</Button>
          <span>{t('ui.page', { page, pages })}</span>
          <Button disabled={page >= pages} onClick={() => onPage(page + 1)}>{t('ui.next')}</Button>
        </>
      )}
    </div>
  );
}

/** Placeholder rows of a table that has nothing to show yet. */
export const Skeleton = ({ rows }: { rows: number }) => (
  <span className="cb-skeleton" role="status" aria-label="…">
    {Array.from({ length: rows }, (_, i) => <i key={i} />)}
  </span>
);

/** What a list was showing when it was left (for a document's or a flow's tab), if anything. */
export function useLeftList<T>(screen: string) {
  return useState(() => getOpen<T & { scroll: number }>(screen))[0];
}

/**
 * Remembers on the way out what a list is showing, its scroll position included, and puts the
 * position back once the rows have arrived. The returned ref goes around the `SplitView`.
 */
export function useKeptList<T extends object>(screen: string, latest: T, scrollFrom: number, loading: boolean) {
  const root = useRef<HTMLDivElement>(null);
  const scroll = useRef(scrollFrom);
  const kept = useRef(latest);
  kept.current = latest;
  useLayoutEffect(() => {
    const box = root.current?.querySelector<HTMLElement>('.cb-main');
    const onScroll = () => (scroll.current = box!.scrollTop);
    box?.addEventListener('scroll', onScroll);
    return () => {
      box?.removeEventListener('scroll', onScroll);
      setOpen(screen, { ...kept.current, scroll: scroll.current });
    };
  }, [screen]);
  const restored = useRef(false);
  useLayoutEffect(() => {
    if (loading || restored.current) return;
    restored.current = true;
    const box = root.current?.querySelector<HTMLElement>('.cb-main');
    if (box && scroll.current) box.scrollTop = scroll.current;
  }, [loading]);
  return root;
}
