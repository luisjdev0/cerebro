// The column layout a person gave a table: order and widths, as kept in the browser.
export type ColumnLayout = { order: string[]; widths: Record<string, number> };

export const DEFAULT_LAYOUT: ColumnLayout = { order: [], widths: {} };

/** Reads what was saved, keeping only what is well formed: a corrupt value never breaks a table. */
export function parseColumns(raw: string | null): ColumnLayout {
  try {
    const { order, widths } = (JSON.parse(raw ?? 'null') ?? {}) as { order?: unknown; widths?: unknown };
    return {
      order: Array.isArray(order) ? order.filter((key): key is string => typeof key === 'string') : [],
      widths:
        widths && typeof widths === 'object' && !Array.isArray(widths)
          ? Object.fromEntries(Object.entries(widths).filter((e): e is [string, number] => typeof e[1] === 'number' && Number.isFinite(e[1]) && e[1] > 0))
          : {},
    };
  } catch {
    return DEFAULT_LAYOUT;
  }
}

/** Columns moved back to where they were declared are not a customisation. */
export const ownOrder = (order: string[], declared: string[]) => (order.join() === declared.join() ? [] : order);

export const isCustomised = ({ order, widths }: ColumnLayout) => order.length > 0 || Object.keys(widths).length > 0;
