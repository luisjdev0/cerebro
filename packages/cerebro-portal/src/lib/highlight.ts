// Just enough coloring for the documentation's code blocks, without a highlighting library.
// Joined back together, the tokens are always the input.
export type TokenKind = 'key' | 'string' | 'number' | 'flag' | 'comment' | 'plain';
export type CodeToken = [TokenKind, string];

type Rule = [TokenKind, RegExp];
const STRING = /"(?:[^"\\\n]|\\.)*"|'[^'\n]*'/y;
const URL = /https?:\/\/[^\s"'<>|]+/y;
const NUMBER = /-?\b\d+(?:\.\d+)?\b/y;
const HASH = /(?<![^\s])#[^\n]*/y;
const WORD = /[\w./-]+/y;

const RULES: Record<'json' | 'yaml' | 'shell', Rule[]> = {
  json: [['key', /"(?:[^"\\\n]|\\.)*"(?=\s*:)/y], ['string', STRING], ['number', NUMBER], ['flag', /\b(?:true|false|null)\b/y], ['plain', WORD]],
  yaml: [['comment', HASH], ['key', /[\w.-]+(?=:(?:\s|$))/my], ['string', STRING], ['string', URL], ['flag', /\b(?:true|false|null)\b/y], ['plain', /[^\s#"':]+/y]],
  shell: [
    ['comment', HASH],
    ['string', STRING],
    ['string', URL],
    ['flag', /(?<![^\s])--?[A-Za-z][\w-]*/y],
    ['flag', /[|&\\]+/y],
    // The command: the first word of a line, or of what follows a pipe.
    ['key', /(?<=(?:^|[|&;]\s*))[A-Za-z][\w.-]*(?![\w.=-])/my],
    ['key', /[A-Z][A-Z0-9_]*(?==)/y],
    ['plain', WORD],
  ],
};

const LANGS: Record<string, keyof typeof RULES> = {
  json: 'json', yaml: 'yaml', yml: 'yaml', bash: 'shell', sh: 'shell', shell: 'shell', console: 'shell', powershell: 'shell', env: 'shell', caddy: 'yaml',
};

export function highlight(code: string, lang: string): CodeToken[] {
  const rules = RULES[LANGS[lang.toLowerCase()]!];
  if (!rules) return [['plain', code]];
  const tokens: CodeToken[] = [];
  const push = (kind: TokenKind, text: string) => {
    const last = tokens[tokens.length - 1];
    if (last && last[0] === kind) last[1] += text;
    else tokens.push([kind, text]);
  };
  let at = 0;
  while (at < code.length) {
    const found = rules.find(([, re]) => {
      re.lastIndex = at;
      return re.test(code);
    });
    if (found) {
      push(found[0], code.slice(at, found[1].lastIndex));
      at = found[1].lastIndex;
    } else {
      push('plain', code[at]!);
      at += 1;
    }
  }
  return tokens;
}
