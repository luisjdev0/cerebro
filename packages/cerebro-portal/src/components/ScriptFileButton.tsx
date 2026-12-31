// A button that asks for a .sh file and hands over its name and text, checked.
import { useRef, type ReactNode } from 'react';
import { useTranslation } from 'react-i18next';
import { Button } from 'tabdeck-ui';
import { scriptFileProblem } from '../lib/schedules';

export function ScriptFileButton({ label, icon, primary, disabled, expectName, onFile, onProblem }: {
  label: string;
  icon?: ReactNode;
  primary?: boolean;
  disabled?: boolean;
  /** Replacing a script: its own name stays, so only the content of the file is checked. */
  expectName?: string;
  onFile: (name: string, content: string) => void;
  onProblem: (message: string | undefined) => void;
}) {
  const { t } = useTranslation();
  const input = useRef<HTMLInputElement>(null);
  const read = async (file: File) => {
    onProblem(undefined);
    let content: string;
    try {
      content = await file.text();
    } catch {
      return onProblem(t('scripts.errors.unreadable'));
    }
    const name = expectName ?? file.name;
    const problem = scriptFileProblem(name, content);
    if (problem) return onProblem(`${file.name}: ${t(`scripts.errors.${problem}`)}`);
    onFile(name, content);
  };
  return (
    <>
      <Button variant={primary ? 'primary' : 'secondary'} disabled={disabled} onClick={() => input.current?.click()}>
        {icon} {label}
      </Button>
      <input
        ref={input}
        type="file"
        accept=".sh"
        hidden
        onChange={(e) => {
          const file = e.target.files?.[0];
          e.target.value = ''; // let the same file be chosen again
          if (file) void read(file);
        }}
      />
    </>
  );
}
