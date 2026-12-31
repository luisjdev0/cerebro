import { useCallback, useEffect, useState, type FormEvent, type ReactNode, useRef } from 'react';
import { LogOut } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { Button } from 'tabdeck-ui';
import { Table, type TableColumn } from 'tabdeck-ui/data';
import { LevelPill, Tags } from '../components/adminUi';
import { useDateTime, useShortDate } from '../components/dates';
import { Skeleton } from '../components/listParts';
import { Confirm, Facts, useUnsaved } from '../components/parts';
import { SplitView } from '../components/SplitView';
import { changePassword, closeOtherSessions, closeSession, listSessions, timeLeft, updateEmail, useAccount, type AccountSession, type Profile } from '../lib/account';
import { MIN_PASSWORD_LENGTH } from '../lib/admin';
import { ApiError } from '../lib/api';
import { useAuth } from '../lib/auth';
import { LANGS, useLocale } from '../lib/i18n';
import { setLangPreference, setThemePreference, setWeekStart, useLangPreference, useThemePreference, useWeekStart, type LangPreference, type ThemePreference, type WeekStart } from '../lib/preferences';
import { useIntent } from '../lib/intents';

function Section({ title, hint, children }: { title: string; hint: string; children: ReactNode }) {
  return (
    <section className="cb-account__section">
      <div>
        <h2>{title}</h2>
        <p>{hint}</p>
      </div>
      <div className="cb-account__body">{children}</div>
    </section>
  );
}

function ProfileSection({ profile }: { profile: Profile }) {
  const { t } = useTranslation();
  const date = useShortDate();
  const { setProfile } = useAccount();
  const saved = profile.email ?? '';
  const [email, setEmail] = useState(saved);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<'saved' | 'emailTaken' | 'emailInvalid' | 'failed'>();
  const changed = !profile.master && email.trim() !== saved;
  useUnsaved('account-email', changed);

  const save = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setNotice(undefined);
    try {
      const next = await updateEmail(email.trim());
      setProfile(next);
      setEmail(next.email ?? '');
      setNotice('saved');
    } catch (err) {
      const status = err instanceof ApiError ? err.status : 0;
      setNotice(status === 409 ? 'emailTaken' : status === 422 ? 'emailInvalid' : 'failed');
    } finally {
      setBusy(false);
    }
  };

  return (
    <Section title={t('account.profile')} hint={t('account.profileHint')}>
      <form className="cb-form" onSubmit={(e) => void save(e)} noValidate>
        <label className="cb-field">
          <span>{t('admin.users.name')}</span>
          <input className="cb-input" readOnly value={profile.name} />
          <small>{t(profile.master ? 'account.master' : 'account.nameHint')}</small>
        </label>
        {!profile.master && (
          <label className="cb-field">
            <span>{t('admin.users.email')}</span>
            <input type="email" autoComplete="email" maxLength={254} className="cb-input" value={email} onChange={(e) => setEmail(e.target.value)} />
          </label>
        )}
        <Facts
          rows={[
            [t('admin.users.levelCol'), <LevelPill level={profile.access_level} />],
            ...(profile.master
              ? []
              : ([
                  [t('admin.users.groups'), <Tags items={profile.groups} />],
                  [t('account.since'), profile.created_at ? date(profile.created_at) : '—'],
                ] as [string, ReactNode][])),
          ]}
        />
        {notice && (
          <p role={notice === 'saved' ? 'status' : 'alert'} className={notice === 'saved' ? 'cb-muted' : 'cb-error'}>
            {t(notice === 'saved' ? 'admin.saved' : `account.${notice}`)}
          </p>
        )}
        {!profile.master && (
          <Button variant="primary" type="submit" className="cb-start" disabled={busy || !changed}>
            {busy ? t('admin.saving') : t('admin.save')}
          </Button>
        )}
      </form>
    </Section>
  );
}

function PasswordSection({ profile }: { profile: Profile }) {
  const { t } = useTranslation();
  const { endAfterPasswordChange } = useAuth();
  const currentInput = useRef<HTMLInputElement>(null);
  // After the search has given the focus back.
  useIntent('account', () => setTimeout(() => currentInput.current?.focus()));
  const [form, setForm] = useState({ current: '', next: '', again: '' });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<'wrongPassword' | 'tooMany' | 'failed'>();
  useUnsaved('account-password', Object.values(form).some(Boolean));
  const tooShort = form.next !== '' && form.next.length < MIN_PASSWORD_LENGTH;
  const mismatch = form.again !== '' && form.again !== form.next;
  const ready = form.current !== '' && form.next.length >= MIN_PASSWORD_LENGTH && form.again === form.next;

  if (profile.master) {
    return (
      <Section title={t('account.password')} hint={t('account.passwordHint')}>
        <p className="cb-muted">{t('account.masterPassword')}</p>
      </Section>
    );
  }

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (!ready) return;
    setBusy(true);
    setError(undefined);
    try {
      await changePassword(profile.name, form.current, form.next);
      // Every session is closed now, this one included.
      endAfterPasswordChange();
    } catch (err) {
      const status = err instanceof ApiError ? err.status : 0;
      setError(status === 403 ? 'wrongPassword' : status === 429 ? 'tooMany' : 'failed');
      setBusy(false);
    }
  };

  const field = (key: keyof typeof form, label: string, hint?: string, problem?: string) => (
    <label className="cb-field">
      <span>{label}</span>
      <input
        type="password"
        ref={key === 'current' ? currentInput : undefined}
        autoComplete={key === 'current' ? 'current-password' : 'new-password'}
        maxLength={256}
        className="cb-input"
        aria-invalid={problem ? true : undefined}
        value={form[key]}
        onChange={(e) => {
          setForm({ ...form, [key]: e.target.value });
          setError(undefined);
        }}
      />
      {problem ? <small className="cb-error">{problem}</small> : hint && <small>{hint}</small>}
    </label>
  );

  return (
    <Section title={t('account.password')} hint={t('account.passwordHint')}>
      <form className="cb-form" onSubmit={(e) => void submit(e)}>
        {/* So password managers know whose password this is. */}
        <input type="text" autoComplete="username" value={profile.name} readOnly hidden />
        {field('current', t('account.currentPassword'))}
        {field('next', t('account.newPassword'), t('account.minLength', { min: MIN_PASSWORD_LENGTH }), tooShort ? t('account.minLength', { min: MIN_PASSWORD_LENGTH }) : undefined)}
        {field('again', t('account.repeatPassword'), undefined, mismatch ? t('account.mismatch') : undefined)}
        {error && <p role="alert" className="cb-error">{t(`account.${error}`)}</p>}
        <Button variant="primary" type="submit" className="cb-start" disabled={busy || !ready}>
          {t('account.changePassword')}
        </Button>
      </form>
    </Section>
  );
}

function SessionsSection({ active }: { active: boolean }) {
  const { t } = useTranslation();
  const { lang } = useLocale();
  const dateTime = useDateTime();
  const [sessions, setSessions] = useState<AccountSession[] | null>(null);
  const [error, setError] = useState<'load' | 'close'>();
  // The session to close, or every other one; `null` is nothing asked.
  const [asking, setAsking] = useState<AccountSession | 'others' | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(
    () =>
      listSessions().then(
        (list) => {
          setSessions(list);
          setError((current) => (current === 'load' ? undefined : current));
        },
        () => setError('load'),
      ),
    [],
  );
  // Asked again every time the tab is shown: sessions come and go elsewhere.
  useEffect(() => {
    if (active) void load();
  }, [active, load]);

  const list = useRef<HTMLDivElement>(null);
  // The account menu leads here. Waits for the tab to be painted.
  useIntent('sessions', () => setTimeout(() => list.current?.closest('section')?.scrollIntoView({ block: 'start', behavior: 'smooth' })));
  const origin = (s: AccountSession) => (s.origin ? t(`account.origin.${s.origin}`) : '—');
  const others = sessions?.filter((s) => !s.current).length ?? 0;

  const confirm = async () => {
    if (!asking) return;
    setBusy(true);
    setError(undefined);
    try {
      await (asking === 'others' ? closeOtherSessions() : closeSession(asking.id));
    } catch (err) {
      // Already gone is what was asked for.
      if (!(err instanceof ApiError && err.status === 404)) setError('close');
    }
    await load();
    setBusy(false);
    setAsking(null);
  };

  const columns: TableColumn<AccountSession>[] = [
    { key: 'origin', header: t('account.from'), flexible: true, render: (s) => <b className="cb-strong">{origin(s)}</b> },
    {
      key: 'status', card: 'badge',
      header: t('admin.status'),
      render: (s) => (s.current ? <span className="cb-pill" data-status="completed">{t('account.thisSession')}</span> : <span className="cb-muted">{t('account.open')}</span>),
    },
    { key: 'started', card: 'meta', header: t('account.started'), render: (s) => <span className="cb-muted">{dateTime(s.created_at)}</span> },
    { key: 'expires', card: 'meta', header: t('account.expires'), render: (s) => <span className="cb-muted">{s.expires_at ? t('account.expiresIn', { time: timeLeft(s.expires_at, lang) }) : t('account.never')}</span> },
    {
      key: 'close', card: 'actions',
      header: <span className="sr-only">{t('account.close')}</span>,
      label: t('account.close'),
      render: (s) =>
        s.current ? null : (
          <button type="button" className="cb-link" aria-label={t('account.closeOf', { from: origin(s), date: dateTime(s.created_at) })} onClick={() => setAsking(s)}>
            {t('account.close')}
          </button>
        ),
    },
  ];

  return (
    <Section title={t('account.sessions')} hint={t('account.sessionsHint')}>
      <div ref={list} hidden />
      {error && <p role="alert" className="cb-error">{t(error === 'load' ? 'account.sessionsError' : 'account.closeError')}</p>}
      <Table
        className="cb-sessions"
        label={t('account.sessions')}
        rows={sessions ?? []}
        getRowKey={(s) => s.id}
        empty={sessions === null && !error ? <Skeleton rows={2} /> : t(error ? 'account.sessionsError' : 'account.noSessions')}
        columns={columns}
      />
      <button type="button" className="cb-outline cb-start" disabled={others === 0} onClick={() => setAsking('others')}>
        {t('account.closeOthers')}
      </button>
      <Confirm
        open={asking !== null}
        onOpenChange={(open) => !open && !busy && setAsking(null)}
        title={asking === 'others' ? t('account.closeOthersTitle') : t('account.closeTitle')}
        description={asking === 'others' ? t('account.closeOthersDesc') : t('account.closeDesc')}
        confirmLabel={asking === 'others' ? t('account.closeOthers') : t('account.closeConfirm')}
        cancelLabel={t('admin.cancel')}
        icon={LogOut}
        isPending={busy}
        onConfirm={() => void confirm()}
      />
    </Section>
  );
}

function Choice<T extends string>({ label, value, options, onChange }: { label: string; value: T; options: { value: T; label: string; lang?: string }[]; onChange: (value: T) => void }) {
  return (
    <div className="cb-account__choice">
      <span>{label}</span>
      <div className="cb-seg" role="group" aria-label={label}>
        {options.map((o) => (
          <button key={o.value} type="button" lang={o.lang} aria-pressed={value === o.value} onClick={() => onChange(o.value)}>
            {o.label}
          </button>
        ))}
      </div>
    </div>
  );
}

function PreferencesSection() {
  const { t } = useTranslation();
  const theme = useThemePreference();
  const language = useLangPreference();
  const weekStart = useWeekStart();
  return (
    <Section title={t('account.preferences')} hint={t('account.preferencesHint')}>
      <Choice<ThemePreference>
        label={t('theme')}
        value={theme}
        onChange={setThemePreference}
        options={(['system', 'light', 'dark'] as const).map((value) => ({ value, label: t(`account.themes.${value}`) }))}
      />
      <Choice<LangPreference>
        label={t('language')}
        value={language}
        onChange={setLangPreference}
        options={[
          { value: 'system', label: t('account.themes.system') },
          // Each language by its own name.
          ...[...LANGS].reverse().map(({ code, label }) => ({ value: code as LangPreference, label, lang: code })),
        ]}
      />
      <Choice<WeekStart>
        label={t('account.weekStart')}
        value={weekStart}
        onChange={setWeekStart}
        options={(['monday', 'sunday'] as const).map((value) => ({ value, label: t(`account.weekDays.${value}`) }))}
      />
    </Section>
  );
}

/** Self-service: the signed-in person's profile, password, sessions and preferences. */
export function Account({ active }: { active: boolean }) {
  const { t } = useTranslation();
  const { session } = useAuth();
  const { profile, failed, signOut } = useAccount();
  const level = profile?.access_level ?? session?.access_level ?? '';

  return (
    <SplitView panel={null} onClose={() => {}}>
      <header className="cb-head">
        <div>
          <h1 tabIndex={-1}>{t('account.title')}</h1>
          <p>
            {session?.name} · {t(`admin.level.${level}`, { defaultValue: level })}
          </p>
        </div>
        <Button variant="secondary" onClick={signOut}>
          {t('account.signOut')}
        </Button>
      </header>
      <div className="cb-account">
        {failed && !profile && <p role="alert" className="cb-error">{t('admin.loadError')}</p>}
        {!failed && !profile && <Skeleton rows={4} />}
        {profile && (
          <>
            <ProfileSection profile={profile} />
            <PasswordSection profile={profile} />
          </>
        )}
        <SessionsSection active={active} />
        <PreferencesSection />
      </div>
    </SplitView>
  );
}
