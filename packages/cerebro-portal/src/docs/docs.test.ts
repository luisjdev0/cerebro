import { describe, expect, it } from 'vitest';
import docsHtml from '../../docs.html?raw';
import indexHtml from '../../index.html?raw';
import caddyfile from '../../../../gateway/Caddyfile?raw';
import docsApi from '../../../cerebro-docs/src/cerebro_docs/api.py?raw';
import { CONTENT, SEARCHABLE, TITLES } from './content';
import { PAGES, pageById, parsePath, SECTIONS } from './manifest';
import { EMPTY_STATE, fromShellState, parseState, toShellState, visit } from './state';
import { parts, titleOf } from './text';

describe('manifest', () => {
  it('lists exactly the Markdown files there are, each with a title', () => {
    expect(Object.keys(CONTENT).sort()).toEqual(PAGES.map((page) => page.id).sort());
    for (const page of PAGES) expect(TITLES[page.id], page.id).toBeTruthy();
  });

  it('links only to pages and headings that exist', () => {
    for (const [id, markdown] of Object.entries(CONTENT)) {
      for (const [, path, anchor] of markdown.matchAll(/\]\(\/docs\/([^)#]+)(?:#([^)]+))?\)/g)) {
        expect(pageById(path!), `${id} links to ${path}`).toBeDefined();
        if (anchor) expect(parts(CONTENT[path!]!).map((part) => part.id), `${id} links to ${path}#${anchor}`).toContain(anchor);
      }
    }
  });

  it('reads an address', () => {
    expect(parsePath('/docs')).toEqual({ kind: 'home' });
    expect(parsePath('/docs/')).toEqual({ kind: 'home' });
    expect(parsePath('/docs/concepts/memory/')).toMatchObject({ kind: 'page', page: { id: 'concepts/memory' } });
    expect(parsePath('/docs/concepts')).toMatchObject({ kind: 'section', section: { id: 'concepts' } });
    expect(parsePath('/docs/api')).toMatchObject({ kind: 'section', section: { href: '/api/' } });
    for (const path of ['/docs/server', '/docs/concepts/nothing', '/docs/nothing', '/documents']) {
      expect(parsePath(path), path).toEqual({ kind: 'missing' });
    }
  });
});

// The gateway serves the site and the legacy alias of the docs API under the same /docs.
describe('gateway routes under /docs', () => {
  const apiRoots = [...new Set([...docsApi.matchAll(/@app\.(?:get|post|put|patch|delete)\(\s*"\/([^/"]+)/g)].map((m) => m[1]!)), 'openapi.json'];
  const matcher = /@docs_api path (.+)/.exec(caddyfile)![1]!.split(/\s+/);

  it('sends every top-level route of the docs API to it', () => {
    expect(apiRoots.length).toBeGreaterThan(5);
    for (const root of apiRoots) expect(matcher, root).toContain(`/docs/${root}`);
  });

  it('has no section under a name of the API', () => {
    for (const section of SECTIONS) expect(apiRoots).not.toContain(section.id);
  });
});

describe('page text', () => {
  const markdown = '# The `title`\n\nIntro with a [link](/docs/x).\n\n## Same\n\n```\n# not a heading\n```\n\n## Same\n\n| a | b |\n|---|---|\n| **bold** | flow_next |\n';

  it('splits a page by its headings, with the anchors the renderer gives them', () => {
    expect(parts(markdown)).toEqual([
      { id: 'the-title', heading: 'The title', level: 1, text: 'Intro with a link.' },
      { id: 'same', heading: 'Same', level: 2, text: '# not a heading' },
      { id: 'same-1', heading: 'Same', level: 2, text: 'a b bold flow_next' },
    ]);
    expect(titleOf(markdown)).toBe('The title');
  });

  it('finds words of the text', () => {
    const found = SEARCHABLE.filter(({ part }) => part.text.includes('secret://')).map(({ page }) => page.id);
    expect(found).toContain('concepts/memory');
  });
});

describe('site state', () => {
  it('keeps only well formed, existing tabs', () => {
    expect(parseState('nonsense')).toEqual(EMPTY_STATE);
    expect(parseState('{"tabs":["concepts/memory","concepts/memory","gone",3],"categoryId":"server","sidebarWidth":220,"asideHidden":true}')).toEqual({
      tabs: ['concepts/memory'],
      categoryId: null,
      sidebarWidth: 220,
      asideHidden: true,
    });
  });

  it('opens one tab per page and selects its section', () => {
    const once = visit(EMPTY_STATE, 'concepts/memory');
    expect(once).toEqual({ tabs: ['concepts/memory'], categoryId: 'concepts' });
    expect(visit(once, 'concepts/memory').tabs).toEqual(['concepts/memory']);
    expect(visit(once, null)).toBe(once);
  });

  it('takes back what the shell adds, and never selects a section without pages', () => {
    const state = visit(EMPTY_STATE, 'concepts/memory');
    const next = toShellState(state, 'concepts/memory');
    const change = fromShellState(state, {
      ...(next as Required<typeof next>),
      tabs: [...next.tabs!, { id: 'tab-9', view: { type: 'panel', id: 'getting-started/install' } }],
      activeTabId: 'tab-9',
      categoryId: 'cli',
    });
    expect(change.active).toBe('getting-started/install');
    expect(change.state.tabs).toEqual(['concepts/memory', 'getting-started/install']);
    expect(change.state.categoryId).toBe('concepts');
  });
});

describe('docs.html', () => {
  it('paints the theme before the bundle as index.html does', () => {
    const script = (html: string) => /<script>[\s\S]*?<\/script>/.exec(html)![0];
    expect(script(docsHtml)).toBe(script(indexHtml));
  });
});
