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

/** `## Título {#english-anchor}`: a translated heading keeps the anchor of the original. */
const ANCHOR = /[ \t]*\{#([^\s{}]+)\}[ \t]*$/;

export function parts(markdown: string): Part[] {
  const found: { heading: string; level: number; lines: string[]; anchor?: string }[] = [];
  let fenced = false;
  let diagram = false;
  for (const line of markdown.split('\n')) {
    if (/^\s*```/.test(line)) {
      fenced = !fenced;
      diagram = fenced && /```diagram\s*$/.test(line);
      continue;
    }
    const heading = fenced ? null : /^(#{1,6})\s+(.+?)\s*$/.exec(line);
    if (heading) found.push({ heading: plain(heading[2]!.replace(ANCHOR, '')), level: heading[1]!.length, lines: [], anchor: ANCHOR.exec(heading[2]!)?.[1] });
    else if (!/^\s*\|?[\s:|-]+\|?\s*$/.test(line)) {
      // A diagram is searched by its words, without the marks that draw it.
      const words = diagram ? line.replace(/↓|::|[;|]/g, ' ').replace(/\s+/g, ' ').trim() : line.trim();
      found.at(-1)?.lines.push(fenced ? words : plain(line));
    }
  }
  const ids = headingIds(found.map((part) => part.heading));
  return found.map(({ heading, level, lines, anchor }, i) => ({ id: anchor ?? ids[i]!, heading, level, text: lines.filter(Boolean).join(' ') }));
}

/** A page as it is drawn, without its anchor marks, and the parts it is made of. */
export function readPage(source: string): { markdown: string; parts: Part[] } {
  let fenced = false;
  const markdown = source
    .split('\n')
    .map((line) => {
      if (/^\s*```/.test(line)) fenced = !fenced;
      return !fenced && /^#{1,6}\s/.test(line) ? line.replace(ANCHOR, '') : line;
    })
    .join('\n');
  return { markdown, parts: parts(source) };
}
