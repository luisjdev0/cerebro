// Headings of a rendered document: their anchors, the table of contents made from them and which
// of them is being read.

/** GitHub-style heading slug, so `[x](#texto-y-énfasis)` matches the heading "Texto y énfasis". */
export function headingSlug(text: string): string {
  return text.trim().toLowerCase().replace(/[^\p{L}\p{N}\p{M}_\- ]/gu, '').replace(/ /g, '-');
}

/** One id per heading, in order. Repeats get -1, -2… as on GitHub, skipping ids already taken. */
export function headingIds(texts: string[]): string[] {
  const taken = new Set<string>();
  const next = new Map<string, number>();
  return texts.map((text) => {
    const base = headingSlug(text) || 'section';
    let n = next.get(base) ?? 0;
    let id = n ? `${base}-${n}` : base;
    while (taken.has(id)) id = `${base}-${++n}`;
    next.set(base, n + 1);
    taken.add(id);
    return id;
  });
}

export type Heading = { id: string; text: string; level: number };

/**
 * What the table of contents lists. A single top heading that opens the document is its title, not
 * a section; below that, up to three levels are kept.
 */
export function tocEntries(headings: Heading[]): Heading[] {
  const [first, ...rest] = headings.filter((h) => h.text.trim());
  if (!first) return [];
  const list = first.level === 1 && rest.every((h) => h.level > 1) ? rest : [first, ...rest];
  const top = Math.min(...list.map((h) => h.level));
  return list.filter((h) => h.level < top + 3);
}

/**
 * The index of the section being read: the last heading at or above the reading line. `tops` are
 * the headings' distances from that line, in order. At the end of the page the last one wins, since
 * a short closing section never reaches the line.
 */
export function activeHeading(tops: number[], atEnd: boolean): number {
  if (tops.length === 0) return -1;
  if (atEnd) return tops.length - 1;
  let active = 0;
  tops.forEach((top, i) => {
    if (top <= 1) active = i;
  });
  return active;
}

/** Whether the markdown opens with its own title (`# …` or an underlined one). */
export const startsWithTitle = (markdown: string): boolean => /^\s*(#(?!#)[ \t]+\S|[^\n]+\n=+[ \t]*(\n|$))/.test(markdown);
