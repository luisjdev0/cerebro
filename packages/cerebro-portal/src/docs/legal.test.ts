import { describe, expect, it } from 'vitest';
import docsHtml from '../../docs.html?raw';
import nginx from '../../nginx.conf?raw';
import caddyfile from '../../../../gateway/Caddyfile?raw';
import template from '../../../../gateway/legal/page.html?raw';
import { readContent } from './content';
import { loadLegal } from './legal';
import { pageById, parsePath, PAGES } from './manifest';

const server = (files: Record<string, string>) => async (url: string) =>
  url in files ? new Response(files[url], { headers: { 'content-type': 'text/markdown' } }) : new Response('', { status: 404 });

describe('legal pages', () => {
  it('reads only the pages that have a file, in the language asked or in English', async () => {
    const get = server({ '/legal-pages/about.md': '# About', '/legal-pages/privacy.md': '# Privacy', '/legal-pages/privacy.es.md': '# Privacidad' });
    expect(await loadLegal('es', get)).toEqual({ 'legal/about': '# About', 'legal/privacy': '# Privacidad' });
    expect(await loadLegal('en', get)).toEqual({ 'legal/about': '# About', 'legal/privacy': '# Privacy' });
    expect(await loadLegal('en', server({}))).toEqual({});
  });

  it('does not take the app\'s own page for one', async () => {
    const get = async () => new Response('<!doctype html>', { headers: { 'content-type': 'text/html' } });
    expect(await loadLegal('en', get)).toEqual({});
  });

  it('adds them to the content, outside the reading order', () => {
    const content = readContent({}, { 'legal/privacy': '# Privacy\n\n## Data\n\nText.' });
    expect(content.titles['legal/privacy']).toBe('Privacy');
    expect(content.searchable.map(({ part }) => part.id)).toEqual(['privacy', 'data']);
    expect(parsePath('/docs/legal/privacy')).toEqual({ kind: 'page', page: pageById('legal/privacy') });
    expect(PAGES.some((page) => page.section === 'legal')).toBe(false);
  });

  it('is served by nginx under these names only', () => {
    expect(nginx).toContain('(about|privacy)(\\.es)?\\.md');
    expect(nginx).toContain('alias /srv/legal/$legal_file;');
  });

  // The gateway writes the text into the site's page: what it replaces has to be there, and the headers
  // it sets have to be the ones the portal's server sends with the rest of the site.
  it('can be written into the site page by the gateway, under the same headers', () => {
    expect(docsHtml).toContain('<div id="root"></div>');
    expect(docsHtml).toContain('<html lang="en">');
    expect(docsHtml).toContain('<title>cerebro docs</title>');
    expect(template).toContain('httpInclude "/docs"');
    for (const name of ['Content-Security-Policy', 'X-Content-Type-Options', 'X-Frame-Options', 'Referrer-Policy']) {
      const value = new RegExp(`add_header ${name} ("[^"]*")`).exec(nginx)![1];
      expect(caddyfile, name).toContain(`${name} ${value}`);
    }
  });
});
