import { Monitor, Moon, Sun } from 'lucide-react';
import type { ReactNode } from 'react';
import { useTranslation } from 'react-i18next';
import { LANGS } from '../lib/i18n';
import { EsFlag, UsFlag } from './flags';
import { setLangPreference, setThemePreference, useLangPreference, useThemePreference } from '../lib/preferences';

type Option = { key: string; label: string; content: ReactNode; selected: boolean; select: () => void };

function Segmented({ label, options }: { label: string; options: Option[] }) {
  return (
    <div role="group" aria-label={label} className="flex rounded-[10px] border border-[#e2e8f0] bg-white p-[3px] text-xs font-semibold dark:border-[#1e293b] dark:bg-[#0b1222]">
      {options.map((o) => (
        <button
          key={o.key}
          type="button"
          aria-label={o.label}
          title={o.label}
          aria-pressed={o.selected}
          onClick={o.select}
          className={`flex h-[26px] min-w-7 max-sm:h-10 max-sm:min-w-11 cursor-pointer items-center justify-center rounded-[7px] px-[7px] transition-colors focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-[#2563eb] sm:min-w-8 sm:px-2 ${
            o.selected ? 'bg-[#0f172a] text-white dark:bg-[#2563eb]' : 'text-[#64748b] hover:text-[#0f172a] dark:text-[#8b9bb4] dark:hover:text-white'
          }`}
        >
          {o.content}
        </button>
      ))}
    </div>
  );
}

const ICON = 'size-[15px]';
const FLAGS = { en: UsFlag, es: EsFlag };

/** Theme (light, dark, system) and language (flags, system) selectors of the sign-in screen. */
export function PreferenceSelectors() {
  const { t } = useTranslation();
  const theme = useThemePreference();
  const lang = useLangPreference();
  const themes = [
    { value: 'light', icon: Sun },
    { value: 'dark', icon: Moon },
    { value: 'system', icon: Monitor },
  ] as const;
  return (
    <div className="flex gap-[5px] max-sm:w-full max-sm:justify-between sm:gap-2">
      <Segmented
        label={t('theme')}
        options={themes.map(({ value, icon: Icon }) => ({
          key: value,
          label: t(`themes.${value}`),
          content: <Icon className={ICON} aria-hidden />,
          selected: theme === value,
          select: () => setThemePreference(value),
        }))}
      />
      <Segmented
        label={t('language')}
        options={[
          ...LANGS.map(({ code }) => {
            const Flag = FLAGS[code];
            return {
              key: code,
              label: t(`languages.${code}`),
              content: <Flag />,
              selected: lang === code,
              select: () => setLangPreference(code),
            };
          }),
          {
            key: 'system',
            label: t('systemLanguage'),
            content: <Monitor className={ICON} aria-hidden />,
            selected: lang === 'system',
            select: () => setLangPreference('system'),
          },
        ]}
      />
    </div>
  );
}
