import { BookOpen } from 'lucide-react';
import { useState, type FormEvent, type InputHTMLAttributes } from 'react';
import { Navigate, useLocation } from 'react-router-dom';
import { ArrowRight, Eye, EyeOff, FileText, Lock, User, Workflow, type LucideIcon } from 'lucide-react';
import { AuthLoadingState } from '@alquimias/ixchel';
import { useTranslation } from 'react-i18next';
import '@fontsource/ibm-plex-sans/400.css';
import '@fontsource/ibm-plex-sans/500.css';
import '@fontsource/ibm-plex-sans/600.css';
import '@fontsource/ibm-plex-sans/700.css';
import '@fontsource/ibm-plex-mono/400.css';
import '@fontsource/ibm-plex-mono/600.css';
import { Credits } from '../components/Credits';
import { PreferenceSelectors } from '../components/PreferenceSelectors';
import { Terminal } from '../components/Terminal';
import { useAuth } from '../lib/auth';
import { CANVAS, useCanvasScale } from '../lib/canvas';
import { ApiError } from '../lib/api';

// Kept as a key, not as a translated string, so a visible error follows a language change.
type PasswordError = 'enterPassword' | 'invalid' | 'tooMany' | 'offline';

type FieldProps = InputHTMLAttributes<HTMLInputElement> & { id: string; label: string; icon: LucideIcon; error?: string; onValue: (v: string) => void };

function Field({ id, label, icon: Icon, error, onValue, type, ...input }: FieldProps) {
  const { t } = useTranslation();
  const [revealed, setRevealed] = useState(false);
  const password = type === 'password';
  return (
    <div className="mb-[18px]">
      <label htmlFor={id} className="mb-[7px] block text-[13px] leading-[1.3] font-semibold">
        {label}
      </label>
      <div
        className={`flex h-12 items-center gap-[11px] rounded-xl border bg-white px-3.5 transition-shadow focus-within:ring-4 dark:bg-[#020617] ${
          error
            ? 'border-[#dc2626] focus-within:ring-[#dc262622] dark:border-[#f87171] dark:focus-within:ring-[#f8717133]'
            : 'border-[#cbd5e1] focus-within:border-[#2563eb] focus-within:ring-[#2563eb22] dark:border-[#24324d] dark:focus-within:border-[#3b82f6] dark:focus-within:ring-[#3b82f633]'
        }`}
      >
        <Icon className="size-[18px] shrink-0 text-[#94a3b8] dark:text-[#64748b]" strokeWidth={1.8} aria-hidden />
        <input
          {...input}
          id={id}
          type={password && revealed ? 'text' : type}
          onChange={(e) => onValue(e.target.value)}
          aria-invalid={!!error}
          aria-describedby={error ? `${id}-error` : undefined}
          className="h-full min-w-0 flex-1 bg-transparent text-base outline-none placeholder:text-[#94a3b8] sm:text-sm dark:placeholder:text-[#64748b]"
        />
        {password && (
          <button
            type="button"
            onClick={() => setRevealed((r) => !r)}
            aria-label={t(revealed ? 'login.hidePassword' : 'login.showPassword')}
            title={t(revealed ? 'login.hidePassword' : 'login.showPassword')}
            className="-mr-1 shrink-0 cursor-pointer rounded-md p-1 text-[#94a3b8] hover:text-[#2563eb] focus-visible:outline-2 focus-visible:outline-[#2563eb] dark:text-[#64748b] dark:hover:text-[#60a5fa]"
          >
            {revealed ? <EyeOff className="size-[18px]" strokeWidth={1.8} /> : <Eye className="size-[18px]" strokeWidth={1.8} />}
          </button>
        )}
      </div>
      {error && (
        <p id={`${id}-error`} role="alert" className="mt-1.5 text-[13px] font-medium text-[#dc2626] dark:text-[#f87171]">
          {error}
        </p>
      )}
    </div>
  );
}

/** The mosaic of the logo, as the faint decoration of the hero. */
function Mosaic({ className }: { className: string }) {
  const tiles = [[0, 0], [1, 0], [2, 0], [0, 1], [0, 2], [1, 2], [2, 2]];
  return (
    <svg viewBox="0 0 288 288" fill="#60a5fa" className={className} aria-hidden>
      {tiles.map(([x, y]) => (
        <rect key={`${x}${y}`} x={x * 100} y={y * 100} width="88" height="88" rx="20" />
      ))}
      <circle cx="144" cy="144" r="44" fill="#fff" />
    </svg>
  );
}

// The memory icon echoes the logo, which no icon set has.
function MemoryIcon() {
  return (
    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden>
      <rect x="4" y="4" width="7" height="7" rx="1.5" />
      <rect x="13" y="4" width="7" height="7" rx="1.5" />
      <rect x="4" y="13" width="7" height="7" rx="1.5" />
      <circle cx="16.5" cy="16.5" r="3.5" />
    </svg>
  );
}

const CELL = 'rounded-[18px] border border-[#e2e8f0] bg-white dark:border-[#1e293b] dark:bg-[#0b1222]';
const MUTED = 'text-[#64748b] dark:text-[#8b9bb4]';
// Laptop screens too small for the canvas get tighter vertical spacing (`short` is in index.css).
const SHORT = { form: 'short:py-6', hero: 'short:py-6', card: 'short:p-5', icon: 'short:mb-2.5' };

export function Login() {
  const { t } = useTranslation();
  const { session, login, sessionEnded, passwordChanged } = useAuth();
  const location = useLocation();
  const from = (location.state as { from?: unknown } | null)?.from;
  // Only an in-app path: anything else (or a login loop) falls back to the home page.
  const returnTo = typeof from === 'string' && from.startsWith('/') && !from.startsWith('//') && !from.startsWith('/login') ? from : '/';
  const [name, setName] = useState('');
  const [password, setPassword] = useState('');
  const [nameMissing, setNameMissing] = useState(false);
  const [passwordError, setPasswordError] = useState<PasswordError>();
  const [busy, setBusy] = useState(false);
  // On a big enough window the screen is one 1600x900 composition scaled to fit and centred, so it
  // keeps the same proportions everywhere; smaller windows get the fluid layout.
  const scale = useCanvasScale();
  const canvas = scale !== null;
  if (session) return <Navigate to={returnTo} replace />;

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (!name.trim()) return setNameMissing(true);
    if (!password) return setPasswordError('enterPassword');
    setBusy(true);
    try {
      await login(name.trim(), password);
    } catch (err) {
      // Generic message on purpose: the API answers 401 for every bad-credential case.
      if (err instanceof ApiError && err.status === 429) setPasswordError('tooMany');
      else if (err instanceof ApiError && err.status === 0) setPasswordError('offline');
      else setPasswordError('invalid');
      setBusy(false);
    }
  };

  // The gateway serves the portal and the installers from the same origin, so the
  // address the browser used is the one the CLI must log in to.
  const origin = window.location.origin;

  const features = [
    { icon: <MemoryIcon />, title: t('nav.memory'), text: t('login.featMemory') },
    { icon: <FileText className="size-5" strokeWidth={1.8} />, title: t('nav.documents'), text: t('login.featDocs') },
    { icon: <Workflow className="size-5" strokeWidth={1.8} />, title: t('nav.workflows'), text: t('login.featFlows') },
  ];

  return (
    <div className={`min-h-svh ${canvas ? 'flex items-center justify-center overflow-hidden' : ''} bg-[#f8fafc] font-['IBM_Plex_Sans',sans-serif] text-[#0f172a] dark:bg-[#020617] dark:text-[#cdd6e2] dark:[color-scheme:dark]`}>
      <div
        data-canvas={canvas ? '' : undefined}
        style={canvas ? { zoom: scale, ...CANVAS } : undefined}
        className={`flex flex-col gap-3 p-3 lg:grid lg:grid-rows-[64px_minmax(min-content,1fr)_minmax(min-content,200px)_30px] lg:gap-3.5 lg:p-5 ${
          canvas ? 'shrink-0 lg:grid-cols-[520px_repeat(3,minmax(0,1fr))]' : 'min-h-svh lg:grid-cols-[clamp(380px,32.5vw,520px)_repeat(3,minmax(0,1fr))]'
        }`}
      >
        <header className="col-span-full flex items-center justify-between gap-2 px-0.5 py-1 max-sm:flex-wrap lg:px-2.5 lg:py-0">
          <div className="flex items-center gap-2 text-[19px] font-bold tracking-[-0.4px] sm:gap-3 sm:text-2xl">
            <img src="/logo.svg" alt="" className="size-[34px] sm:size-10" />
            {t('appName')}
          </div>
          <div className="flex items-center gap-3 max-sm:contents">
            {/* A plain link: the documentation is another page of the build. */}
            <a
              href="/docs"
              aria-label={t('login.docs')}
              className="flex items-center gap-1.5 rounded-[7px] px-2 py-1 max-sm:size-11 max-sm:justify-center text-[13px] font-semibold text-[#64748b] hover:text-[#0f172a] focus-visible:outline-2 focus-visible:outline-[#2563eb] dark:text-[#8b9bb4] dark:hover:text-white"
            >
              <BookOpen className="size-4" aria-hidden />
              <span className="hidden sm:inline">{t('login.docs')}</span>
            </a>
            <PreferenceSelectors />
          </div>
        </header>

        <main className={`${CELL} flex flex-col justify-center px-5 py-[26px] lg:row-span-2 lg:row-start-2 lg:py-10 ${canvas ? 'lg:px-14' : 'lg:px-[clamp(32px,3.5vw,56px)]'} ${SHORT.form}`}>
          <div className="mx-auto w-full max-w-md">
            {busy ? (
              <AuthLoadingState title={t('login.connecting')} description={t('login.checking')} />
            ) : (
              <>
                <h1 className="font-[inherit] text-[26px] font-bold tracking-[-0.6px] lg:text-[32px]">{t('login.title')}</h1>
                <p className={`mt-2 mb-[22px] text-sm lg:mb-8 ${MUTED}`}>{t('login.lead')}</p>
                {(sessionEnded || passwordChanged) && (
                  <p role="status" className="mb-[18px] rounded-xl border border-[#f59e0b66] bg-[#f59e0b1a] px-3.5 py-2.5 text-sm">
                    {t(passwordChanged ? 'login.passwordChanged' : 'login.sessionEnded')}
                  </p>
                )}
                <form onSubmit={(e) => void submit(e)} noValidate>
                  <Field
                    id="login-username"
                    label={t('login.username')}
                    icon={User}
                    type="text"
                    value={name}
                    onValue={(v) => {
                      setName(v);
                      setNameMissing(false);
                    }}
                    error={nameMissing ? t('login.enterUsername') : undefined}
                    placeholder={t('login.usernamePlaceholder')}
                    autoComplete="username"
                    // Focused on load; after a rejected attempt the password gets it instead.
                    autoFocus={!passwordError}
                    autoCapitalize="none"
                    spellCheck={false}
                  />
                  <Field
                    id="login-password"
                    label={t('login.password')}
                    icon={Lock}
                    type="password"
                    value={password}
                    onValue={(v) => {
                      setPassword(v);
                      setPasswordError(undefined);
                    }}
                    error={passwordError && t(`login.${passwordError}`)}
                    placeholder={t('login.passwordPlaceholder')}
                    autoComplete="current-password"
                    autoFocus={!!passwordError}
                  />
                  <button
                    type="submit"
                    className="flex h-[50px] w-full cursor-pointer items-center justify-center gap-2.5 rounded-xl bg-[#2563eb] text-[15px] font-semibold text-white transition-colors hover:bg-[#1d4ed8] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#2563eb]"
                  >
                    {t('login.submit')}
                    <ArrowRight className="size-[18px]" strokeWidth={1.8} aria-hidden />
                  </button>
                </form>
              </>
            )}
          </div>
        </main>

        <section className={`relative flex min-w-0 flex-col rounded-[18px] bg-[#0f172a] px-[18px] py-[26px] text-[#f8fafc] lg:col-span-3 lg:overflow-hidden lg:px-7 lg:py-10 xl:px-12 dark:border dark:border-[#1e2b4d] dark:bg-[#111c36] ${SHORT.hero}`}>
          {/* The mosaic never runs over the text: on the canvas it starts where the capped text block
              ends; in the fluid layout it only gets the space the text leaves free. */}
          {canvas && <Mosaic className="pointer-events-none absolute top-10 -right-[54px] w-[344px] opacity-[0.13]" />}
          <div className="relative flex gap-6">
            {/* The cap also wraps the longer English headline, clear of the mosaic. */}
            <div className={canvas ? 'max-w-[684px]' : 'max-w-[690px] min-w-0'}>
              <p className="text-[10px] font-bold tracking-[0.14em] text-[#60a5fa] uppercase lg:text-xs">{t('login.eyebrow')}</p>
              <h2
                className={`mt-3 mb-2.5 font-[inherit] text-[30px] leading-[1.15] font-bold text-balance lg:mt-3.5 lg:leading-[1.3] lg:tracking-[-1.2px] ${
                  canvas ? 'lg:text-[46px]' : 'lg:text-[clamp(34px,2.9vw,46px)]'
                }`}
              >
                {t('login.tagline')}
              </h2>
              <p className="text-sm leading-[1.65] text-[#94a3b8] lg:text-base">{t('login.taglineBody')}</p>
            </div>
            {!canvas && (
              <div className="@container relative hidden min-w-0 flex-1 lg:block">
                <Mosaic className="pointer-events-none absolute top-0 left-0 w-[min(380px,calc(100cqw+40px))] max-w-none opacity-[0.13] @max-[140px]:hidden" />
              </div>
            )}
          </div>
          <div className="relative mt-[22px] w-full max-w-[720px] lg:mt-auto lg:pt-6">
            <Terminal origin={origin} />
          </div>
        </section>

        {features.map((f) => (
          <div key={f.title} className={`${CELL} flex gap-3.5 p-[18px] lg:block lg:px-7 lg:py-[26px] ${SHORT.card}`}>
            <div className={`flex size-10 shrink-0 items-center justify-center rounded-[11px] bg-[#2563eb1a] text-[#2563eb] lg:mb-[18px] dark:bg-[#3b82f626] dark:text-[#60a5fa] ${SHORT.icon}`}>{f.icon}</div>
            <div>
              <h3 className="mb-1 font-[inherit] text-[15px] font-bold lg:mb-2 lg:text-[17px]">{f.title}</h3>
              <p className={`text-[13px] leading-[1.6] lg:text-sm ${MUTED}`}>{f.text}</p>
            </div>
          </div>
        ))}

        <Credits variant="login" className="col-span-full pt-1.5 pb-2.5 lg:p-0" />
      </div>
    </div>
  );
}
