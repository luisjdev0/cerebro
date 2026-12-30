import { describe, expect, it } from 'vitest';
import docsHtml from '../../docs.html?raw';
import indexHtml from '../../index.html?raw';
import caddyfile from '../../../../gateway/Caddyfile?raw';
import docsApi from '../../../cerebro-docs/src/cerebro_docs/api.py?raw';
import en from './content.en';
import es from './content.es';
import { loadContent, readContent } from './content';
import { parseDiagram } from './diagram';
import { MOVED, PAGES, pageById, parsePath, SECTIONS } from './manifest';
import { EMPTY_STATE, fromShellState, parseState, toShellState, visit } from './state';
import { parts, readPage } from './text';

const CONTENT = { en: readContent(en), es: readContent(es) };
const LANGUAGES = ['en', 'es'] as const;

describe('manifest', () => {
  it('has a file for every page in every language, each with a title', () => {
    for (const lang of LANGUAGES) {
      expect(Object.keys(CONTENT[lang].markdown).sort(), lang).toEqual(PAGES.map((page) => page.id).sort());
      for (const page of PAGES) expect(CONTENT[lang].titles[page.id], `${lang} ${page.id}`).toBeTruthy();
    }
  });

  // The anchors are what the address carries, so they are shared: a translated heading states the
  // anchor of the English one.
  it('has the same headings, levels and anchors in every language', () => {
    const shape = (lang: 'en' | 'es', id: string) => CONTENT[lang].searchable.filter(({ page }) => page.id === id).map(({ part }) => `${part.level} #${part.id}`);
    for (const page of PAGES) expect(shape('es', page.id), page.id).toEqual(shape('en', page.id));
  });

  it('links only to pages and headings that exist', () => {
    for (const lang of LANGUAGES) {
      const { markdown, anchors } = CONTENT[lang];
      for (const [id, text] of Object.entries(markdown)) {
        for (const [, target] of text.matchAll(/\]\(([^)\s]+)\)/g)) {
          if (/^(https?:|mailto:)/.test(target!)) continue;
          const [path, anchor] = target!.split('#');
          const page = path ? path.replace(/^\/docs\//, '') : id;
          expect(pageById(page), `${lang} ${id} links to ${target}`).toBeDefined();
          if (anchor) expect(anchors[page], `${lang} ${id} links to ${target}`).toContain(anchor);
        }
      }
    }
  });

  it('sends an old address to a page that exists', () => {
    for (const [from, to] of Object.entries(MOVED)) {
      expect(pageById(from), from).toBeUndefined();
      expect(pageById(to), to).toBeDefined();
      expect(parsePath(`/docs/${from}`)).toEqual({ kind: 'moved', to });
    }
  });

  it('has the same diagrams in every language', () => {
    const shape = (lang: 'en' | 'es', id: string) =>
      [...CONTENT[lang].markdown[id]!.matchAll(/^```diagram\n([\s\S]*?)^```$/gm)].map(([, source]) =>
        parseDiagram(source!).map((step) => (step.kind === 'arrow' ? '↓' : step.boxes.map((box) => (box.detail ? 2 : 1)))),
      );
    for (const page of PAGES) expect(shape('es', page.id), page.id).toEqual(shape('en', page.id));
  });

  it('reads an address', () => {
    expect(parsePath('/docs')).toEqual({ kind: 'home' });
    expect(parsePath('/docs/')).toEqual({ kind: 'home' });
    expect(parsePath('/docs/concepts/memory/')).toMatchObject({ kind: 'page', page: { id: 'concepts/memory' } });
    expect(parsePath('/docs/concepts')).toMatchObject({ kind: 'section', section: { id: 'concepts' } });
    expect(parsePath('/docs/api')).toMatchObject({ kind: 'section', section: { id: 'api' } });
    expect(parsePath('/docs/api/memory/create_memory')).toMatchObject({ kind: 'page', page: { section: 'api' } });
    expect(parsePath('/docs/api/other/create_memory')).toEqual({ kind: 'missing' });
    expect(parsePath('/docs/server')).toMatchObject({ kind: 'section', section: { id: 'server' } });
    for (const path of ['/docs/concepts/nothing', '/docs/nothing', '/documents']) {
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
  });

  it('takes the anchor a heading states and hides the mark', () => {
    const page = readPage('# Título {#title}\n\n## Igual {#same}\n\n```\n# {#kept}\n```\n');
    expect(page.markdown).toBe('# Título\n\n## Igual\n\n```\n# {#kept}\n```\n');
    expect(page.parts.map(({ id, heading }) => [id, heading])).toEqual([
      ['title', 'Título'],
      ['same', 'Igual'],
    ]);
  });

  it('finds words of the text in each language', async () => {
    for (const lang of LANGUAGES) {
      const { searchable } = await loadContent(lang);
      const found = searchable.filter(({ part }) => part.text.includes('secret://')).map(({ page }) => page.id);
      expect(found, lang).toContain('concepts/memory');
    }
  });
});

describe('diagram', () => {
  it('reads rows, labels, details and arrows', () => {
    expect(parseDiagram('Data :: PostgreSQL; a; b | Redis\n\n↓ down\nAlone')).toEqual([
      { kind: 'row', label: 'Data', boxes: [{ name: 'PostgreSQL', detail: 'a; b' }, { name: 'Redis' }] },
      { kind: 'arrow', text: 'down' },
      { kind: 'row', boxes: [{ name: 'Alone' }] },
    ]);
  });
});

describe('site state', () => {
  it('keeps only well formed, existing tabs', () => {
    expect(parseState('nonsense')).toEqual(EMPTY_STATE);
    expect(parseState('{"tabs":["concepts/memory","concepts/memory","gone",3],"categoryId":"nothing","sidebarWidth":220,"asideHidden":true}')).toEqual({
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

  it('takes back what the shell adds, and never selects a section that does not exist', () => {
    const state = visit(EMPTY_STATE, 'concepts/memory');
    const next = toShellState(state, 'concepts/memory');
    const change = fromShellState(state, {
      ...(next as Required<typeof next>),
      tabs: [...next.tabs!, { id: 'tab-9', view: { type: 'panel', id: 'getting-started/install' } }],
      activeTabId: 'tab-9',
      categoryId: 'nothing',
    });
    expect(change.active).toBe('getting-started/install');
    expect(change.state.tabs).toEqual(['concepts/memory', 'getting-started/install']);
    expect(change.state.categoryId).toBe('concepts');
  });
});

describe('previous and next', () => {
  const tabs = ['concepts/memory', 'concepts/contexts', 'concepts/roles'];
  const state = { tabs, categoryId: 'concepts' as const };

  it('takes the place of the tab it comes from', () => {
    expect(visit(state, 'concepts/documents', { swap: 'concepts/contexts' }).tabs).toEqual(['concepts/memory', 'concepts/documents', 'concepts/roles']);
  });

  it('only switches to a page that is already open', () => {
    expect(visit(state, 'concepts/roles', { swap: 'concepts/contexts' }).tabs).toEqual(tabs);
  });

  it('opens a closed page where it was', () => {
    expect(visit({ ...state, tabs: ['concepts/memory'] }, 'concepts/roles', { at: 0 }).tabs).toEqual(['concepts/roles', 'concepts/memory']);
  });
});

describe('docs.html', () => {
  it('paints the theme before the bundle as index.html does', () => {
    const script = (html: string) => /<script>[\s\S]*?<\/script>/.exec(html)![0];
    expect(script(docsHtml)).toBe(script(indexHtml));
  });
});
