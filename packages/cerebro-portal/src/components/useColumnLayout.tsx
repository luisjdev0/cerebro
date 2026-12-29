import { useState } from 'react';
import { RotateCcw } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { DEFAULT_LAYOUT, isCustomised, ownOrder, parseColumns, type ColumnLayout } from '../lib/columns';

function load(key: string): ColumnLayout {
  try {
    return parseColumns(localStorage.getItem(key));
  } catch {
    return DEFAULT_LAYOUT;
  }
}

/** Resizable, movable columns remembered per browser: the Table props and the button that undoes it. */
export function useColumnLayout(storageKey: string) {
  const { t } = useTranslation();
  const [layout, setLayout] = useState(() => load(storageKey));

  const save = (change: (current: ColumnLayout) => ColumnLayout) =>
    setLayout((current) => {
      const next = change(current);
      try {
        if (isCustomised(next)) localStorage.setItem(storageKey, JSON.stringify(next));
        else localStorage.removeItem(storageKey);
      } catch {
        /* not remembered */
      }
      return next;
    });

  return {
    /** `declared`: the column keys in their original order. */
    tableProps: (declared: string[]) => ({
      resizableColumns: true,
      columnWidths: layout.widths,
      onColumnWidthsChange: (widths: ColumnLayout['widths']) => save((l) => ({ ...l, widths })),
      reorderableColumns: true,
      columnOrder: layout.order,
      onColumnOrderChange: (order: string[]) => save((l) => ({ ...l, order: ownOrder(order, declared) })),
    }),
    resetButton: isCustomised(layout) && (
      <button type="button" className="cb-link cb-reset" onClick={() => save(() => DEFAULT_LAYOUT)}>
        <RotateCcw size={13} aria-hidden /> {t('memory.columns.reset')}
      </button>
    ),
  };
}
