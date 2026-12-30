import { describe, expect, it } from 'vitest';
import { mermaidConfig } from './mermaidConfig';

describe('mermaidConfig', () => {
  const config = mermaidConfig({ securityLevel: 'loose', theme: 'dark' });

  it('keeps the strict level whatever the caller passes', () => {
    expect(config.securityLevel).toBe('strict');
    expect(config.theme).toBe('dark');
  });

  it('stops a diagram directive from changing styles or the sanitizer', () => {
    expect(config.secure).toEqual(expect.arrayContaining(['secure', 'securityLevel', 'themeCSS', 'dompurifyConfig']));
  });

  it('allows only text formatting in labels', () => {
    const allowed = config.dompurifyConfig?.ALLOWED_TAGS ?? [];
    expect(allowed).toEqual(expect.arrayContaining(['b', 'br']));
    for (const tag of ['a', 'button', 'form', 'img', 'input', 'style']) expect(allowed).not.toContain(tag);
    expect(config.dompurifyConfig?.ALLOWED_ATTR).toEqual(['class']);
  });
});
