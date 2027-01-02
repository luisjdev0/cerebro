import { Menu } from '@base-ui/react/menu';
import { BookOpen, Check, Monitor, Moon, Sun } from 'lucide-react';
import type { ReactNode } from 'react';
import { useTranslation } from 'react-i18next';
import { LANGS, useLocale } from '../lib/i18n';
import { setLangPreference, setThemePreference, useLangPreference, useThemePreference, type LangPreference, type ThemePreference } from '../lib/preferences';
import { EsFlag, UsFlag } from './flags';

type Option<T extends string> = { value: T; label: string; icon: ReactNode; lang?: string };

/** An icon button of the top bar that opens a list of exclusive choices. */
function ChoiceMenu<T extends string>({ label, trigger, value, options, onChange }: { label: string; trigger: ReactNode; value: T; options: Option<T>[]; onChange: (value: T) => void }) {
  const current = options.find((o) => o.value === value)?.label;
  return (
    <Menu.Root modal={false}>
      <Menu.Trigger
        aria-label={`${label}: ${current}`}
        title={label}
        className="flex size-8 cursor-pointer items-center justify-center rounded-lg text-muted-foreground hover:bg-[var(--td-selection)] hover:text-foreground focus-visible:outline-2 focus-visible:outline-[var(--td-focus)] data-[popup-open]:bg-[var(--td-selection)] data-[popup-open]:text-foreground"
      >
        {trigger}
      </Menu.Trigger>
      <Menu.Portal>
        <Menu.Positioner align="end" sideOffset={6} className="z-50">
          <Menu.Popup className="min-w-44 rounded-xl border bg-popover p-1.5 text-sm text-popover-foreground shadow-lg outline-none">
            <Menu.RadioGroup value={value} onValueChange={(next) => onChange(next as T)}>
              {options.map((o) => (
                <Menu.RadioItem
                  key={o.value}
                  value={o.value}
                  lang={o.lang}
                  closeOnClick
                  className="flex cursor-pointer items-center gap-2.5 rounded-lg px-2.5 py-1.5 outline-none select-none data-[highlighted]:bg-accent data-[highlighted]:text-accent-foreground"
                >
                  <span className="flex w-[18px] justify-center" aria-hidden>
                    {o.icon}
                  </span>
                  {o.label}
                  <Menu.RadioItemIndicator className="ml-auto pl-2">
                    <Check className="size-4" />
                  </Menu.RadioItemIndicator>
                </Menu.RadioItem>
              ))}
            </Menu.RadioGroup>
          </Menu.Popup>
        </Menu.Positioner>
      </Menu.Portal>
    </Menu.Root>
  );
}

const ICON = 'size-[17px]';
const THEME_ICONS = { light: Sun, dark: Moon, system: Monitor };
const FLAGS = { en: UsFlag, es: EsFlag };

/** The documentation, theme and language, at the end of the shell's top bar. The
 *  documentation site itself passes `docsLink={false}`. */
export function TopBarControls({ docsLink = true }: { docsLink?: boolean }) {
  const { t } = useTranslation();
  const theme = useThemePreference();
  const langPreference = useLangPreference();
  const { lang } = useLocale();
  const ThemeIcon = THEME_ICONS[theme];
  const Flag = FLAGS[lang];
  return (
    <>
      {/* A plain link: the documentation is another page of the build. In a new tab, to read it next to the work. */}
      {docsLink && <a
        href="/docs"
        target="_blank"
        rel="noreferrer"
        title={t('login.docs')}
        aria-label={t('login.docs')}
        className="flex h-8 items-center gap-1.5 rounded-lg px-2 text-[13px] font-semibold text-muted-foreground hover:bg-[var(--td-selection)] hover:text-foreground focus-visible:outline-2 focus-visible:outline-[var(--td-focus)]"
      >
        <BookOpen className={ICON} aria-hidden />
        <span className="hidden sm:inline">{t('login.docs')}</span>
      </a>}
      <ChoiceMenu<ThemePreference>
        label={t('theme')}
        trigger={<ThemeIcon className={ICON} aria-hidden />}
        value={theme}
        onChange={setThemePreference}
        options={(['light', 'dark', 'system'] as const).map((value) => {
          const Icon = THEME_ICONS[value];
          return { value, label: t(`themes.${value}`), icon: <Icon className="size-4" /> };
        })}
      />
      <ChoiceMenu<LangPreference>
        label={t('language')}
        trigger={<Flag />}
        value={langPreference}
        onChange={setLangPreference}
        options={[
          ...LANGS.map(({ code, label }) => {
            const Option = FLAGS[code];
            return { value: code as LangPreference, label, lang: code, icon: <Option /> };
          }),
          { value: 'system', label: t('systemLanguage'), icon: <Monitor className="size-4" /> },
        ]}
      />
    </>
  );
}
