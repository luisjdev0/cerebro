import { describe, expect, it } from 'vitest';
import { highlight } from './highlight';

const of = (code: string, lang: string, kind: string) => highlight(code, lang).filter(([k]) => k === kind).map(([, text]) => text);

describe('highlight', () => {
  it('never changes the text', () => {
    const samples: [string, string][] = [
      ['{"a": "b", "n": -1.5, "x": null}', 'json'],
      ['# note\ncurl -fsSL https://example.com/x.sh | sh\nAPI_TOKEN="a b" docker compose up -d', 'bash'],
      ['- id: a\n  checkpoint:\n    prompt: "Ready?"  # ask', 'yaml'],
      ['anything at all', ''],
    ];
    for (const [code, lang] of samples) expect(highlight(code, lang).map(([, t]) => t).join('')).toBe(code);
  });
  it('tells keys from values in JSON', () => {
    expect(of('{"name": "cerebro"}', 'json', 'key')).toEqual(['"name"']);
    expect(of('{"name": "cerebro"}', 'json', 'string')).toEqual(['"cerebro"']);
  });
  it('marks commands, flags, addresses and comments in a shell', () => {
    const code = '# install\ncurl -fsSL https://example.com/i.sh | sh';
    expect(of(code, 'bash', 'comment')).toEqual(['# install']);
    expect(of(code, 'bash', 'key')).toEqual(['curl', 'sh']);
    expect(of(code, 'bash', 'flag')).toEqual(['-fsSL', '|']);
    expect(of(code, 'bash', 'string')).toEqual(['https://example.com/i.sh']);
  });
});
