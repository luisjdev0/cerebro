// What is read out of a page's Markdown: its title and, for the search, the text under each heading.
import { headingIds } from '../lib/outline';

/** The words of a line of Markdown, without its marks. */
const plain = (line: string): string =>
  line
    .replace(/!?\[([^\]]*)\]\([^)]*\)/g, '$1')
    .replace(/`|\*\*|\*(?=\S)|(?<=\S)\*/g, '')
    .replace(/^\s*(>|[-+]|\d+\.)\s+/, '')
    .replace(/\|/g, ' ')
    .replace(/\s+/g, ' ')
    .trim();

/** A heading and the text under it. `id` is the anchor the renderer gives that heading. */
export type Part = { id: string; heading: string; level: number; text: string };

export function parts(markdown: string): Part[] {
  const found: { heading: string; level: number; lines: string[] }[] = [];
  let fenced = false;
  for (const line of markdown.split('\n')) {
    if (/^\s*```/.test(line)) {
      fenced = !fenced;
      continue;
    }
    const heading = fenced ? null : /^(#{1,6})\s+(.+?)\s*$/.exec(line);
    if (heading) found.push({ heading: plain(heading[2]!), level: heading[1]!.length, lines: [] });
    else if (!/^\s*\|?[\s:|-]+\|?\s*$/.test(line)) found.at(-1)?.lines.push(fenced ? line.trim() : plain(line));
  }
  const ids = headingIds(found.map((part) => part.heading));
  return found.map(({ heading, level, lines }, i) => ({ id: ids[i]!, heading, level, text: lines.filter(Boolean).join(' ') }));
}

export const titleOf = (markdown: string): string => parts(markdown).find((part) => part.level === 1)?.heading ?? '';
