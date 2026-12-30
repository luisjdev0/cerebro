import { highlight } from '../lib/highlight';
import { CopyButton } from './MarkdownView';

/** A block of code in the dress of the sign-in screen's terminal, the same in both themes. */
export function CodeBlock({ code, lang = '' }: { code: string; lang?: string }) {
  return (
    <div className="cb-code">
      <div className="cb-code__bar">
        <span className="cb-code__dots" aria-hidden>
          <i />
          <i />
          <i />
        </span>
        <span className="cb-code__lang">{lang}</span>
        <CopyButton text={code} />
      </div>
      <pre tabIndex={0}>
        <code>
          {highlight(code, lang).map(([kind, text], i) => (
            <span key={i} className={`cb-code__${kind}`}>
              {text}
            </span>
          ))}
        </code>
      </pre>
    </div>
  );
}
