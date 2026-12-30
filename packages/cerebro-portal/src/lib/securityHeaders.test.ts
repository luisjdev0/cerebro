import { describe, expect, it } from 'vitest';
import nginx from '../../nginx.conf?raw';
import { isRemote } from '../components/Markdown';

describe('nginx.conf', () => {
  const csp = /add_header Content-Security-Policy "([^"]+)" always;/.exec(nginx)![1]!;
  const directives = Object.fromEntries(csp.split(';').map((d) => d.trim().split(/\s+/)).map(([name, ...values]) => [name, values.join(' ')]));

  it('only runs scripts of this origin and allows no other one', () => {
    expect(directives['default-src']).toBe("'self'");
    expect(directives['script-src']).toBe("'self'");
    expect(directives['connect-src']).toBe("'self'");
    expect(directives['img-src']).toBe("'self' data: blob:");
    expect(directives['object-src']).toBe("'none'");
    expect(directives['frame-ancestors']).toBe("'none'");
    expect(csp).not.toMatch(/https?:|\*|unsafe-eval/);
  });

  it('sends the other headers on every response', () => {
    for (const header of ['X-Content-Type-Options "nosniff"', 'X-Frame-Options "DENY"', 'Referrer-Policy "no-referrer"'])
      expect(nginx).toContain(`add_header ${header} always;`);
    // An add_header inside a location would replace all of them there.
    expect(nginx.match(/^\s{4,}add_header/gm)).toBeNull();
  });
});

describe('isRemote', () => {
  const origin = 'https://cerebro.example.com';

  it.each(['https://evil.example/p.png', 'http://cerebro.example.com/p.png', '//evil.example/p.png', '\\\\evil.example/p.png', 'ftp://x/y'])(
    'treats %s as another origin',
    (src) => expect(isRemote(src, origin)).toBe(true),
  );

  it.each(['/logo.svg', 'img/a.png', 'https://cerebro.example.com/a.png', 'data:image/png;base64,AA==', 'blob:https://x/1'])(
    'keeps %s',
    (src) => expect(isRemote(src, origin)).toBe(false),
  );
});
