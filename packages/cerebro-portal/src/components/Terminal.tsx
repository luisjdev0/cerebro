import { useRef, useState, type KeyboardEvent } from 'react';
import { Check, Copy } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { copyText } from '../lib/clipboard';

const TABS = [
  { id: 'windows', label: 'CLI · Windows' },
  { id: 'linux', label: 'CLI · Linux' },
  { id: 'mcp', label: 'MCP' },
] as const;
type Tab = (typeof TABS)[number]['id'];
const detectTab = (): Tab => (/windows/i.test(navigator.userAgent) ? 'windows' : 'linux');

// Syntax colors: command, address or quoted value, flag or operator, plain text.
const TOKEN = { k: 'font-semibold text-[#93c5fd]', u: 'text-[#fde68a]', p: 'whitespace-nowrap text-[#c4b5fd]', t: '' };
type Token = [keyof typeof TOKEN, string];
type Command = { prompt?: string; tokens: Token[] };

function Line({ prompt, tokens }: Command) {
  const { t } = useTranslation();
  const [copied, setCopied] = useState(false);
  const code = tokens.map(([, text]) => text).join('');
  const copy = async () => {
    if (!(await copyText(code))) return; // the text stays selectable
    setCopied(true);
    setTimeout(() => setCopied(false), 1500);
  };
  return (
    <div className="flex items-center gap-2.5">
      {prompt && (
        <span className="self-start text-[#60a5fa] select-none" aria-hidden>
          {prompt}
        </span>
      )}
      <code className="min-w-0 flex-1 font-[inherit] [overflow-wrap:anywhere] select-all">
        {tokens.map(([kind, text], i) => (
          <span key={i} className={TOKEN[kind]}>
            {text}
          </span>
        ))}
      </code>
      <button
        type="button"
        onClick={() => void copy()}
        aria-label={t('login.copy')}
        title={copied ? t('login.copied') : t('login.copy')}
        className="shrink-0 cursor-pointer rounded p-1 text-[#8ea3c4] transition-colors hover:bg-white/10 hover:text-white focus-visible:outline-2 focus-visible:outline-[#60a5fa]"
      >
        {copied ? <Check className="size-[15px]" /> : <Copy className="size-[15px]" />}
      </button>
    </div>
  );
}

const Comment = ({ children }: { children: string }) => <p className="text-[0.9em] text-[#8ea3c4]"># {children}</p>;

/** Terminal-styled card: how to install and sign in the CLI (per OS), or connect over MCP. */
export function Terminal({ origin }: { origin: string }) {
  const { t } = useTranslation();
  const [tab, setTab] = useState<Tab>(detectTab);
  const tabs = useRef<(HTMLButtonElement | null)[]>([]);

  const onKeyDown = (e: KeyboardEvent) => {
    const step = e.key === 'ArrowRight' ? 1 : e.key === 'ArrowLeft' ? -1 : 0;
    if (!step) return;
    e.preventDefault();
    const next = (TABS.findIndex((x) => x.id === tab) + step + TABS.length) % TABS.length;
    setTab(TABS[next].id);
    tabs.current[next]?.focus();
  };

  const prompt = tab === 'windows' ? '>' : '$';
  const install: Token[] =
    tab === 'windows'
      ? [['k', 'irm '], ['u', `${origin}/install/install.ps1`], ['t', ' '], ['p', '|'], ['t', ' '], ['k', 'iex']]
      : [['k', 'curl '], ['p', '-fsSL'], ['t', ' '], ['u', `${origin}/install/install.sh`], ['t', ' '], ['p', '|'], ['t', ' '], ['k', 'sh']];

  return (
    <div className="overflow-hidden rounded-[14px] border border-[#3b82f6] bg-[#1b2744] text-[11.5px] text-[#f8fafc] shadow-[0_18px_50px_#2563eb45] sm:text-[13.5px] lg:max-xl:text-[12px]">
      <div className="flex items-center gap-[7px] border-b border-[#33466f] bg-[#243457] px-2 py-[7px] sm:px-3.5 sm:py-[9px]">
        <div className="hidden gap-[7px] sm:flex" aria-hidden>
          <span className="size-[11px] rounded-full bg-[#f87171]" />
          <span className="size-[11px] rounded-full bg-[#fbbf24]" />
          <span className="size-[11px] rounded-full bg-[#34d399]" />
        </div>
        <div role="tablist" onKeyDown={onKeyDown} className="flex gap-1 text-[11px] font-semibold sm:ml-auto sm:text-xs">
          {TABS.map((x, i) => (
            <button
              key={x.id}
              ref={(el) => {
                tabs.current[i] = el;
              }}
              type="button"
              role="tab"
              id={`terminal-tab-${x.id}`}
              aria-controls="terminal-panel"
              aria-selected={tab === x.id}
              tabIndex={tab === x.id ? 0 : -1}
              onClick={() => setTab(x.id)}
              className={`cursor-pointer rounded-[7px] px-[7px] py-1 transition-colors focus-visible:outline-2 focus-visible:outline-[#93c5fd] sm:px-[11px] sm:py-[5px] ${
                tab === x.id ? 'bg-[#2563eb] text-white' : 'text-[#94a3b8] hover:text-white'
              }`}
            >
              {x.label}
            </button>
          ))}
        </div>
      </div>
      <div role="tabpanel" id="terminal-panel" aria-labelledby={`terminal-tab-${tab}`} className="p-3 font-['IBM_Plex_Mono',monospace] leading-[2.1] sm:px-[18px] sm:pt-4 sm:pb-[18px] lg:[@media(max-height:820px)]:py-3 lg:[@media(max-height:820px)]:leading-[1.8]">
        {tab === 'mcp' ? (
          <>
            <Comment>{t('login.mcpClaudeCode')}</Comment>
            <Line
              prompt="$"
              tokens={[['k', 'claude mcp add '], ['p', '--transport'], ['t', ' http cerebro '], ['u', `${origin}/mcp`], ['t', ' '], ['p', '--header'], ['t', ' '], ['u', '"Authorization: Bearer <token>"']]}
            />
            <Comment>{t('login.mcpConnectors')}</Comment>
            <Line tokens={[['u', `${origin}/mcp`]]} />
          </>
        ) : (
          <>
            <Comment>{t('login.cliComment')}</Comment>
            <Line prompt={prompt} tokens={install} />
            <Line prompt={prompt} tokens={[['k', 'cerebro login '], ['p', '--url'], ['t', ' '], ['u', origin]]} />
          </>
        )}
      </div>
    </div>
  );
}
