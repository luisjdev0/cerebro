import { useLocale } from '../lib/i18n';

/** Formats an ISO timestamp as a short date + time in the current language. */
export function useDateTime() {
  const { lang } = useLocale();
  const f = new Intl.DateTimeFormat(lang, { dateStyle: 'medium', timeStyle: 'short' });
  return (iso: string) => f.format(new Date(iso));
}
export function useShortDate() {
  const { lang } = useLocale();
  const f = new Intl.DateTimeFormat(lang, { dateStyle: 'medium' });
  return (iso: string) => f.format(new Date(iso));
}
