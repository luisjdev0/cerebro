import { useState, type FormEvent } from 'react';
import { KeyRound, Trash2 } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { Button } from 'tabdeck-ui';
import { createToken, MODULES, RESTRICTION_KEY, type AccessLevel, type AdminUser, type ApiToken } from '../lib/admin';
import { emptyScope, hasEmptyRestriction, packScope, SERVICE_LEVELS, tokenReach, tokenState, unpackScope } from '../lib/adminForms';
import { dropDraft } from '../lib/drafts';
import { LevelPill, Switch, useAdminError } from './adminUi';
import { useDateTime } from './dates';
import { CopyButton } from './MarkdownView';
import { Confirm, Facts, useDraft, useUnsaved } from './parts';
import { ScopeEditor } from './ScopeEditor';
import { PanelFrame } from './SplitView';

export const NEW_TOKEN = 'token-new';

type Kind = 'user' | 'service';

/** One token: switching it off and on, what it is and reaches, revoking it. */
export function TokenPanel({ token, owner, busy, error, onToggle, onRevoke, onClose }: {
  token: ApiToken;
  owner: AdminUser | null;
  busy: boolean;
  error?: string;
  onToggle: (active: boolean) => void;
  onRevoke: () => void;
  onClose: () => void;
}) {
  const { t } = useTranslation();
  const date = useDateTime();
  const [revoking, setRevoking] = useState(false);
  const state = tokenState(token);
  const level = token.user_id ? (owner?.access_level ?? null) : token.access_level;

  const facts: [string, React.ReactNode][] = [
    [t('admin.tokens.owner'), token.user_id ? (owner?.name ?? t('admin.tokens.unknownUser')) : t('admin.tokens.service')],
    [t('admin.users.levelCol'), level ? <LevelPill level={level} /> : '—'],
    [t('admin.tokens.permissions'), token.scopes.join(', ')],
    [t('admin.tokens.createdCol'), date(token.created_at)],
    [t('admin.tokens.expiresCol'), token.expires_at ? date(token.expires_at) : t('admin.tokens.noExpiry')],
  ];
  if (token.revoked_at) facts.push([t('admin.tokens.statusRevoked'), date(token.revoked_at)]);
  else if (token.disabled_at) facts.push([t('admin.tokens.offSince'), date(token.disabled_at)]);

  return (
    <PanelFrame title={token.name} onClose={onClose}>
      {state !== 'revoked' && (
        <div className="cb-row">
          <span>{t('admin.tokens.active')}</span>
          <Switch checked={state === 'on'} disabled={busy} label={t(state === 'on' ? 'admin.tokens.turnOff' : 'admin.tokens.turnOn', { name: token.name })} onChange={onToggle} />
        </div>
      )}
      {error && <p role="alert" className="cb-error">{error}</p>}
      <Facts rows={facts} />
      <h3>{t('admin.tokens.scope')}</h3>
      {level === 'admin' ? (
        <p className="cb-muted">{t('admin.tokens.adminUnlimited')}</p>
      ) : token.allowed_modules === null ? (
        <p className="cb-muted">{t('admin.tokens.inheritsUser')}</p>
      ) : (
        <Facts
          rows={MODULES.filter((m) => token.allowed_modules!.includes(m)).map((m) => [
            t(`admin.modules.${m}`),
            (RESTRICTION_KEY[m] && token.module_scopes[m]?.[RESTRICTION_KEY[m]]?.join(', ')) || t('admin.scope.everything'),
          ])}
        />
      )}
      <p className="cb-muted">{t('admin.tokens.fixed')}</p>
      {state !== 'revoked' && (
        <div className="cb-danger-zone">
          <button type="button" className="cb-outline cb-outline--danger" disabled={busy} onClick={() => setRevoking(true)}>
            <Trash2 size={15} aria-hidden /> {t('admin.tokens.revokeOpen')}
          </button>
        </div>
      )}
      <Confirm
        open={revoking}
        onOpenChange={setRevoking}
        title={t('admin.tokens.revokeTitle', { name: token.name })}
        description={t('admin.tokens.revokeDesc')}
        confirmLabel={t('admin.tokens.revoke')}
        cancelLabel={t('admin.cancel')}
        isPending={busy}
        onConfirm={() => {
          setRevoking(false);
          onRevoke();
        }}
      />
    </PanelFrame>
  );
}

/** Creates a token and shows its secret exactly once: the API stores only a hash. */
export function NewTokenPanel({ users, onClose, onCancel, onDone, onCreated }: {
  users: AdminUser[];
  onClose: () => void;
  onCancel: () => void;
  /** The secret was saved: nothing to ask about. */
  onDone: () => void;
  onCreated: () => void;
}) {
  const { t } = useTranslation();
  const errMsg = useAdminError();
  const [form, update] = useDraft(NEW_TOKEN, {
    kind: 'user' as Kind,
    name: '',
    user: '',
    level: 'user' as AccessLevel,
    read: true,
    write: false,
    scope: packScope(emptyScope()),
  });
  // Only here, in memory of the open panel: it is gone when the panel is.
  const [secret, setSecret] = useState<string | null>(null);
  useUnsaved(NEW_TOKEN, secret !== null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();

  const scope = unpackScope(form.scope);
  const activeUsers = users.filter((u) => u.revoked_at === null);
  const scopes = [...(form.read ? ['read' as const] : []), ...(form.write ? ['write' as const] : [])];
  // The level the token will have: the user's, or the one chosen for a service ('user' = none yet).
  const serviceLevel = form.level === 'user' ? undefined : form.level;
  const level = form.kind === 'user' ? activeUsers.find((u) => u.name === form.user)?.access_level : serviceLevel;
  const admin = level === 'admin';
  const valid =
    form.name.trim() !== '' &&
    scopes.length > 0 &&
    (admin || !hasEmptyRestriction(scope)) &&
    (form.kind === 'user' ? form.user !== '' : admin || (serviceLevel !== undefined && scope.modules.length > 0));

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(undefined);
    try {
      const created = await createToken({
        name: form.name.trim(),
        scopes,
        ...(form.kind === 'user' ? { user: form.user } : {}),
        ...tokenReach(form.kind, level, scope),
      });
      dropDraft(NEW_TOKEN);
      setSecret(created.token);
      onCreated();
    } catch (err) {
      setError(errMsg(err));
    } finally {
      setBusy(false);
    }
  };

  if (secret) {
    return (
      <PanelFrame
        title={t('admin.tokens.createdTitle')}
        onClose={onClose}
        footer={<Button variant="primary" onClick={onDone}>{t('admin.tokens.savedIt')}</Button>}
      >
        <p className="cb-muted">{form.name}</p>
        <div className="cb-secret">
          <code>{secret}</code>
          <CopyButton text={secret} label={t('admin.tokens.copy')} />
        </div>
        <p role="alert" className="cb-warn">{t('admin.tokens.once')}</p>
      </PanelFrame>
    );
  }

  return (
    <PanelFrame
      title={t('admin.tokens.newTitle')}
      onClose={onClose}
      footer={
        <>
          <Button variant="secondary" disabled={busy} onClick={onCancel}>{t('admin.cancel')}</Button>
          <Button variant="primary" type="submit" form="token-form" disabled={busy || !valid}>
            <KeyRound size={15} aria-hidden /> {busy ? t('admin.creating') : t('admin.tokens.generate')}
          </Button>
        </>
      }
    >
      <p className="cb-muted">{t('admin.tokens.newDesc')}</p>
      <form id="token-form" className="cb-form" onSubmit={(e) => void submit(e)}>
        <label className="cb-field">
          <span>{t('admin.tokens.name')}</span>
          <input data-autofocus required maxLength={100} className="cb-input" value={form.name} onChange={(e) => update({ name: e.target.value })} />
          <small>{t('admin.tokens.nameHint')}</small>
        </label>
        <fieldset className="cb-fieldset">
          <legend>{t('admin.tokens.kind')}</legend>
          {(['user', 'service'] as Kind[]).map((k) => (
            <label key={k} className="cb-check cb-check--top">
              <input type="radio" name="token-kind" checked={form.kind === k} onChange={() => update({ kind: k })} />
              <span>
                {t(`admin.tokens.kinds.${k}`)}
                <small>{t(`admin.tokens.kinds.${k}Hint`)}</small>
              </span>
            </label>
          ))}
        </fieldset>
        {form.kind === 'user' ? (
          <label className="cb-field">
            <span>{t('admin.tokens.user')}</span>
            <select required className="cb-input" value={form.user} onChange={(e) => update({ user: e.target.value })}>
              <option value="">{t('admin.tokens.chooseUser')}</option>
              {activeUsers.map((u) => (
                <option key={u.id} value={u.name}>{u.name} · {t(`admin.level.${u.access_level}`)}</option>
              ))}
            </select>
          </label>
        ) : (
          <label className="cb-field">
            <span>{t('admin.users.level')}</span>
            <select required className="cb-input" value={serviceLevel ?? ''} onChange={(e) => update({ level: (e.target.value || 'user') as AccessLevel })}>
              <option value="">{t('admin.tokens.chooseLevel')}</option>
              {SERVICE_LEVELS.map((l) => (
                <option key={l} value={l}>{t(`admin.level.${l}`)}</option>
              ))}
            </select>
            {serviceLevel && <small>{t(`admin.levelHint.${serviceLevel}`)}</small>}
          </label>
        )}
        <fieldset className="cb-fieldset">
          <legend>{t('admin.tokens.permissions')}</legend>
          <label className="cb-check">
            <input type="checkbox" checked={form.read} onChange={(e) => update({ read: e.target.checked })} />
            {t('admin.tokens.read')}
          </label>
          <label className="cb-check">
            <input type="checkbox" checked={form.write} onChange={(e) => update({ write: e.target.checked })} />
            {t('admin.tokens.write')}
          </label>
          <small>{t('admin.tokens.permissionsHint')}</small>
        </fieldset>
      </form>
      <h3>{t('admin.tokens.scope')}</h3>
      {admin ? (
        <p className="cb-muted">{t('admin.tokens.adminUnlimited')}</p>
      ) : (
        <>
          <p className="cb-muted">{form.kind === 'service' ? t('admin.tokens.modulesRequired') : t('admin.tokens.modulesOptional')}</p>
          <ScopeEditor value={scope} onChange={(next) => update({ scope: packScope(next) })} disabled={busy} />
        </>
      )}
      {error && <p role="alert" className="cb-error">{error}</p>}
    </PanelFrame>
  );
}
