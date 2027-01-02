import { useTranslation } from 'react-i18next';

const LINKS = {
  author: 'https://github.com/luisjdev0',
  license: 'https://github.com/luisjdev0/cerebro/blob/main/LICENSE',
  repo: 'https://github.com/luisjdev0/cerebro',
  release: `https://github.com/luisjdev0/cerebro/releases/tag/v${__CEREBRO_VERSION__}`,
};

/** Creator + license line. `login` is the footer of the sign-in screen; `compact` is the discreet
 *  one shown at the bottom of every screen inside the portal. */
export function Credits({ variant = 'compact', className = '' }: { variant?: 'login' | 'compact'; className?: string }) {
  const { t } = useTranslation();
  const compact = variant === 'compact';
  const link = 'hover:underline focus-visible:underline';
  const separator = compact && <span aria-hidden>·</span>;
  return (
    <footer
      className={`flex flex-wrap items-center justify-center ${compact ? 'gap-x-2 gap-y-1 text-[11px] text-muted-foreground opacity-70 hover:opacity-100' : 'gap-x-4 gap-y-1 text-xs text-[#64748b] dark:text-[#94a3b8]'} ${className}`}
    >
      <span>
        {t('login.createdBy')}{' '}
        <a href={LINKS.author} target="_blank" rel="noreferrer" className={`${compact ? '' : 'font-bold'} ${link}`}>
          luisjdev
        </a>
      </span>
      {separator}
      <a href={LINKS.license} target="_blank" rel="noreferrer" className={link}>
        {t('login.license')}
      </a>
      {separator}
      <a href={LINKS.repo} target="_blank" rel="noreferrer" className={link}>
        GitHub
      </a>
      {!compact && (
        <a href={LINKS.release} target="_blank" rel="noreferrer" className={link}>
          cerebro v{__CEREBRO_VERSION__}
        </a>
      )}
    </footer>
  );
}
