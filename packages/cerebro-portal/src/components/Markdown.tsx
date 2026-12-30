import { useLayoutEffect, useMemo, useRef, type ReactNode } from 'react';
import ReactMarkdown, { type Components } from 'react-markdown';
import remarkGfm from 'remark-gfm';
import { headingIds, type Heading } from '../lib/outline';
import { CopyButton } from './MarkdownView';

type Node = { type: string; value?: string; children?: Node[] };
const textOf = (node: unknown): string => {
  const n = node as Node | undefined;
  return n?.type === 'text' ? (n.value ?? '') : (n?.children ?? []).map(textOf).join('');
};

/** The language a code block states, from the class of its `code` element. */
const languageOf = (pre: unknown): string | undefined => {
  const code = (pre as { children?: { properties?: { className?: string[] } }[] } | undefined)?.children?.[0];
  return code?.properties?.className?.find((name) => name.startsWith('language-'))?.slice('language-'.length);
};

/** Renders a document's markdown with the portal's own typography (see `.md` in index.css).
 *  Raw HTML in the source is not rendered (react-markdown escapes it). External links open in a
 *  new tab; `#anchor` links scroll to the heading inside this document instead of navigating. */
export function Markdown({ children, anchors, onHeadings, onSiteLink, copyCode, blocks }: {
  children: string;
  /** The anchor of each heading, in order, instead of one made from its words. Pass a stable array. */
  anchors?: string[];
  /** Takes over the links that are paths of this site (`/docs/...`), instead of a new browser tab. */
  onSiteLink?: (href: string) => void;
  /** Puts a copy button on every code block. */
  copyCode?: boolean;
  /** Draws the code blocks of these languages with a component, instead of showing their text. */
  blocks?: Record<string, (source: string) => ReactNode>;
  /** The headings as drawn, with their anchors. Pass a stable function, such as a state setter. */
  onHeadings?: (headings: Heading[]) => void;
}) {
  const ref = useRef<HTMLDivElement>(null);

  // Give every heading an id, so anchors have a target.
  useLayoutEffect(() => {
    const elements = [...(ref.current?.querySelectorAll<HTMLElement>('h1,h2,h3,h4,h5,h6') ?? [])];
    const texts = elements.map((h) => h.textContent ?? '');
    const made = headingIds(texts);
    const ids = made.map((id, i) => anchors?.[i] ?? id);
    elements.forEach((h, i) => (h.id = ids[i]!));
    onHeadings?.(elements.map((h, i) => ({ id: ids[i]!, text: texts[i]!, level: Number(h.tagName[1]) })));
  }, [children, anchors, onHeadings]);

  // Kept the same from one render to the next: a new `pre` would mount every block again, and a block
  // drawn by a component would lose its state.
  const siteLink = useRef(onSiteLink);
  siteLink.current = onSiteLink;
  const components = useMemo<Components>(() => {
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
    return {
      ...(copyCode || blocks
        ? {
            pre: ({ node, ...props }) => {
              const draw = blocks?.[languageOf(node) ?? ''];
              if (draw) return draw(textOf(node));
              if (!copyCode) return <pre {...props} />;
              return (
                <div className="md-code">
                  <pre {...props} />
                  <CopyButton text={textOf(node).replace(/\n$/, '')} />
                </div>
              );
            },
          }
        : {}),
      a: ({ node: _n, href, ...props }) =>
        siteLink.current && href && /^\/docs(\/|#|$)/.test(href) ? (
          // A real link, so it can still be opened in another browser tab.
          <a
            {...props}
            href={href}
            onClick={(e) => {
              if (e.button !== 0 || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return;
              e.preventDefault();
              siteLink.current?.(href);
            }}
          />
        ) : href?.startsWith('#') ? (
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
    };
  }, [copyCode, blocks]);

  return (
    <div className="md" ref={ref}>
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        components={components}
      >
        {children}
      </ReactMarkdown>
    </div>
  );
}
