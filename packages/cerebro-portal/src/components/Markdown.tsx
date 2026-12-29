import { useLayoutEffect, useRef } from 'react';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import { headingIds, type Heading } from '../lib/outline';

/** Renders a document's markdown with the portal's own typography (see `.md` in index.css).
 *  Raw HTML in the source is not rendered (react-markdown escapes it). External links open in a
 *  new tab; `#anchor` links scroll to the heading inside this document instead of navigating. */
export function Markdown({ children, onHeadings }: {
  children: string;
  /** The headings as drawn, with their anchors. Pass a stable function, such as a state setter. */
  onHeadings?: (headings: Heading[]) => void;
}) {
  const ref = useRef<HTMLDivElement>(null);

  // Give every heading an id, so anchors have a target.
  useLayoutEffect(() => {
    const elements = [...(ref.current?.querySelectorAll<HTMLElement>('h1,h2,h3,h4,h5,h6') ?? [])];
    const texts = elements.map((h) => h.textContent ?? '');
    const ids = headingIds(texts);
    elements.forEach((h, i) => (h.id = ids[i]!));
    onHeadings?.(elements.map((h, i) => ({ id: ids[i]!, text: texts[i]!, level: Number(h.tagName[1]) })));
  }, [children, onHeadings]);

  const jump = (href: string) => {
    let id = href.slice(1);
    try {
      id = decodeURIComponent(id);
    } catch {
      /* keep the raw fragment */
    }
    const target = Array.from(ref.current?.querySelectorAll<HTMLElement>('[id]') ?? []).find((el) => el.id === id);
    target?.scrollIntoView({ behavior: 'smooth', block: 'start' });
  };

  return (
    <div className="md" ref={ref}>
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        components={{
          a: ({ node: _n, href, ...props }) =>
            href?.startsWith('#') ? (
              <a
                {...props}
                href={href}
                onClick={(e) => {
                  e.preventDefault();
                  jump(href);
                }}
              />
            ) : (
              <a {...props} href={href} target="_blank" rel="noreferrer noopener" />
            ),
        }}
      >
        {children}
      </ReactMarkdown>
    </div>
  );
}
