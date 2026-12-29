import i18n from 'i18next';
import { initReactI18next, useTranslation } from 'react-i18next';
import { en } from '../locales/en';
import { es } from '../locales/es';
import { getLang, setLangPreference, subscribePreferences, type Lang } from './preferences';

export type { Lang };
export const LANGS: { code: Lang; label: string }[] = [
  { code: 'en', label: 'English' },
  { code: 'es', label: 'Español' },
];

// Which language applies is decided by ./preferences; i18next only follows it.
void i18n.use(initReactI18next).init({
  resources: { en: { translation: en }, es: { translation: es } },
  lng: getLang(),
  supportedLngs: ['en', 'es'],
  fallbackLng: 'en',
  interpolation: { escapeValue: false },
});

const setDocumentLang = (lng: string) => {
  if (typeof document !== 'undefined') document.documentElement.lang = lng;
};
i18n.on('languageChanged', setDocumentLang);
setDocumentLang(getLang());
subscribePreferences(() => {
  if (i18n.language !== getLang()) void i18n.changeLanguage(getLang());
});

/** Current language (always 'en' | 'es') plus locale-aware date helpers. */
export function useLocale() {
  const { i18n: inst } = useTranslation();
  const lang: Lang = inst.resolvedLanguage === 'es' ? 'es' : 'en';
  return {
    lang,
    setLang: (l: Lang) => setLangPreference(l),
    formatDate: (iso: string) => new Intl.DateTimeFormat(lang, { dateStyle: 'medium', timeZone: 'UTC' }).format(new Date(iso + 'T00:00:00Z')),
    months: Array.from({ length: 12 }, (_, m) => new Intl.DateTimeFormat(lang, { month: 'short', timeZone: 'UTC' }).format(new Date(Date.UTC(2024, m, 1)))),
  };
}
