import { useState, type FormEvent } from 'react';
import { UserCheck, UserX } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { Button } from 'tabdeck-ui';
import { addGroupMember, createUser, MIN_PASSWORD_LENGTH, removeGroupMember, setUserPassword, updateUser, type AccessLevel, type AdminUser, type Group } from '../lib/admin';
import { LEVELS, listChanges, packList, unpackList } from '../lib/adminForms';
import { dropDraft, saveDraft } from '../lib/drafts';
import { Picker, useAdminError } from './adminUi';
import { useDateTime } from './dates';
import { Badge, Confirm, Facts, useDraft, useUnsaved } from './parts';
import { PanelFrame } from './SplitView';
import { requestIntent } from '../lib/intents';
import { PANEL_PATHS } from '../lib/shell';
import { useNavigate } from 'react-router-dom';

export const userDraftKey = (name: string | null) => (name === null ? 'user-new' : `user-edit:${name}`);

function LevelField({ value, onChange }: { value: AccessLevel; onChange: (level: AccessLevel) => void }) {
  const { t } = useTranslation();
  return (
    <label className="cb-field">
      <span>{t('admin.users.level')}</span>
      <select className="cb-input" value={value} onChange={(e) => onChange(e.target.value as AccessLevel)}>
        {LEVELS.map((l) => (
          <option key={l} value={l}>{t(`admin.level.${l}`)}</option>
        ))}
      </select>
      <small>{t(`admin.levelHint.${value}`)}</small>
    </label>
  );
}

/** The groups of one user, chosen from those that exist; with none, the way to create the first. */
function GroupsField({ groups, chosen, disabled, onChange }: { groups: Group[]; chosen: string[]; disabled: boolean; onChange: (next: string[]) => void }) {
  const { t } = useTranslation();
  const navigate = useNavigate();
  return (
    <>
      <h3>{t('admin.users.groups')}</h3>
      {groups.length === 0 ? (
        <p className="cb-muted">
          {t('admin.groups.empty')}{' '}
          <button
            type="button"
            className="cb-link"
            onClick={() => {
              requestIntent('groups');
              navigate(PANEL_PATHS.groups);
            }}
          >
            {t('commands.newGroup')}
          </button>
        </p>
      ) : (
        <Picker
          chosen={chosen}
          options={groups.map((g) => ({ value: g.slug, label: g.name }))}
          add={t('admin.users.addToGroup')}
          removeLabel={(group) => t('admin.users.removeFrom', { group })}
          disabled={disabled}
          onChange={onChange}
        />
      )}
    </>
  );
}

export function NewUserPanel({ groups, onClose, onCancel, onCreated }: { groups: Group[]; onClose: () => void; onCancel: () => void; onCreated: (u: AdminUser) => void }) {
  const { t } = useTranslation();
  const errMsg = useAdminError();
  const draftKey = userDraftKey(null);
  const [form, update] = useDraft(draftKey, { name: '', email: '', level: 'user' as AccessLevel, groups: packList([]) });
  // Never in the draft: a password is not kept anywhere once the panel is gone.
  const [password, setPassword] = useState('');
  useUnsaved(draftKey, password !== '');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();
  const passwordOk = password === '' || password.length >= MIN_PASSWORD_LENGTH;

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(undefined);
    try {
      const created = await createUser({ name: form.name.trim(), email: form.email.trim() || undefined, access_level: form.level, password: password || undefined });
      dropDraft(draftKey);
      try {
        for (const slug of unpackList(form.groups)) await addGroupMember(slug, created.name);
      } catch {
        // The user exists: its panel opens with the groups still to be saved.
        saveDraft(userDraftKey(created.name), { email: created.email ?? '', level: created.access_level, groups: form.groups }, { email: created.email ?? '', level: created.access_level, groups: packList([]) });
      }
      onCreated(created);
    } catch (err) {
      setError(errMsg(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <PanelFrame
      title={t('admin.users.newTitle')}
      onClose={onClose}
      footer={
        <>
          <Button variant="secondary" disabled={busy} onClick={onCancel}>{t('admin.cancel')}</Button>
          <Button variant="primary" type="submit" form="user-form" disabled={busy || !form.name.trim() || !passwordOk}>
            {busy ? t('admin.creating') : t('admin.create')}
          </Button>
        </>
      }
    >
      <p className="cb-muted">{t('admin.users.newDesc')}</p>
      <form id="user-form" className="cb-form" onSubmit={(e) => void submit(e)}>
        <label className="cb-field">
          <span>{t('admin.users.name')}</span>
          <input data-autofocus required maxLength={100} className="cb-input" value={form.name} onChange={(e) => update({ name: e.target.value })} />
          <small>{t('admin.users.nameHint')}</small>
        </label>
        <label className="cb-field">
          <span>{t('admin.users.email')}</span>
          <input type="email" className="cb-input" value={form.email} onChange={(e) => update({ email: e.target.value })} />
        </label>
        <LevelField value={form.level} onChange={(level) => update({ level })} />
        <label className="cb-field">
          <span>{t('admin.users.password')}</span>
          <input type="password" autoComplete="new-password" className="cb-input" value={password} onChange={(e) => setPassword(e.target.value)} />
          <small>{t('admin.users.passwordHint', { min: MIN_PASSWORD_LENGTH })}</small>
        </label>
      </form>
      <GroupsField groups={groups} chosen={unpackList(form.groups)} disabled={busy} onChange={(next) => update({ groups: packList(next) })} />
      {!passwordOk && <p className="cb-error">{t('admin.users.passwordShort', { min: MIN_PASSWORD_LENGTH })}</p>}
      {error && <p role="alert" className="cb-error">{error}</p>}
    </PanelFrame>
  );
}

/** One user: email, level and groups (saved together), the password, deactivating. */
export function UserPanel({ user, groups, me, onClose, onCancel, onSaved, onChanged }: {
  user: AdminUser;
  groups: Group[];
  me: string | undefined;
  onClose: () => void;
  onCancel: () => void;
  onSaved: () => void;
  /** Something was applied and the panel stays. */
  onChanged: () => void;
}) {
  const { t } = useTranslation();
  const date = useDateTime();
  const errMsg = useAdminError();
  const draftKey = userDraftKey(user.name);
  const initial = { email: user.email ?? '', level: user.access_level, groups: packList(user.groups) };
  const [form, update] = useDraft(draftKey, initial);
  const [password, setPassword] = useState('');
  const [resetting, setResetting] = useState(false);
  useUnsaved(draftKey, password !== '');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();
  const [notice, setNotice] = useState<string>();
  const [deactivating, setDeactivating] = useState(false);
  const inactive = user.revoked_at !== null;
  const chosen = unpackList(form.groups);
  const changes = listChanges(user.groups, chosen);
  const profileChanged = form.email.trim() !== initial.email || form.level !== initial.level;
  const unchanged = !profileChanged && changes.add.length + changes.remove.length === 0;

  const run = async (fn: () => Promise<void>) => {
    setBusy(true);
    setError(undefined);
    setNotice(undefined);
    try {
      await fn();
    } catch (e) {
      setError(errMsg(e));
      // Some steps may have been applied: show what is there now.
      onChanged();
    } finally {
      setBusy(false);
    }
  };

  const save = (e: FormEvent) => {
    e.preventDefault();
    void run(async () => {
      // The level first: it is what the API may refuse (the last admin).
      if (profileChanged) await updateUser(user.name, { email: form.email.trim(), access_level: form.level });
      for (const slug of changes.add) await addGroupMember(slug, user.name);
      for (const slug of changes.remove) await removeGroupMember(slug, user.name);
      // A password still being typed is not thrown away with the panel.
      if (password) {
        update({ email: form.email.trim() });
        setNotice(t('admin.saved'));
        onChanged();
        return;
      }
      dropDraft(draftKey);
      onSaved();
    });
  };
  const applyPassword = (e: FormEvent) => {
    e.preventDefault();
    void run(async () => {
      await setUserPassword(user.name, password);
      setPassword('');
      setResetting(false);
      setNotice(t('admin.users.passwordSet'));
      onChanged();
    });
  };
  const setActive = (active: boolean) =>
    void run(async () => {
      await updateUser(user.name, { active });
      onChanged();
    });

  return (
    <PanelFrame
      title={user.name}
      onClose={onClose}
      footer={
        <>
          <Button variant="secondary" disabled={busy} onClick={onCancel}>{t('admin.cancel')}</Button>
          <Button variant="primary" type="submit" form="user-form" disabled={busy || unchanged}>
            {busy ? t('admin.saving') : t('admin.save')}
          </Button>
        </>
      }
    >
      <div className="cb-tags">
        <Badge>{inactive ? t('admin.users.inactive') : t('admin.users.active')}</Badge>
        {user.name === me && <Badge>{t('admin.users.you')}</Badge>}
        <span className="cb-muted">{t('admin.users.created', { date: date(user.created_at) })}</span>
      </div>
      <form id="user-form" className="cb-form" onSubmit={save}>
        <label className="cb-field">
          <span>{t('admin.users.email')}</span>
          <input type="email" className="cb-input" value={form.email} onChange={(e) => update({ email: e.target.value })} />
        </label>
        <LevelField value={form.level} onChange={(level) => update({ level })} />
      </form>

      <GroupsField groups={groups} chosen={chosen} disabled={busy} onChange={(next) => update({ groups: packList(next) })} />

      <h3>{t('admin.users.password')}</h3>
      <Facts rows={[[t('admin.status'), user.has_password ? t('admin.users.passwordDefined') : t('admin.users.passwordMissing')]]} />
      {resetting ? (
        <form className="cb-form" onSubmit={applyPassword}>
          <label className="cb-field">
            <span>{t('admin.users.newPassword')}</span>
            <input type="password" autoFocus autoComplete="new-password" className="cb-input" value={password} onChange={(e) => setPassword(e.target.value)} />
            <small>{t('admin.users.resetHint', { min: MIN_PASSWORD_LENGTH })}</small>
          </label>
          <div className="cb-buttons">
            <Button variant="primary" type="submit" disabled={busy || password.length < MIN_PASSWORD_LENGTH}>
              {user.has_password ? t('admin.users.resetPassword') : t('admin.users.setPassword')}
            </Button>
            <Button variant="ghost" onClick={() => { setPassword(''); setResetting(false); }}>{t('admin.cancel')}</Button>
          </div>
        </form>
      ) : (
        <button type="button" className="cb-outline cb-start" onClick={() => setResetting(true)}>
          {user.has_password ? t('admin.users.resetPassword') : t('admin.users.setPassword')}…
        </button>
      )}

      {notice && <p role="status" className="cb-muted">{notice}</p>}
      {error && <p role="alert" className="cb-error">{error}</p>}

      <div className="cb-danger-zone">
        {inactive ? (
          <button type="button" className="cb-outline" disabled={busy} onClick={() => setActive(true)}>
            <UserCheck size={15} aria-hidden /> {t('admin.users.reactivate')}
          </button>
        ) : (
          <button type="button" className="cb-outline cb-outline--danger" disabled={busy} onClick={() => setDeactivating(true)}>
            <UserX size={15} aria-hidden /> {t('admin.users.deactivate')}…
          </button>
        )}
      </div>
      <Confirm
        open={deactivating}
        onOpenChange={setDeactivating}
        title={t('admin.users.deactivateTitle', { name: user.name })}
        description={t('admin.users.deactivateDesc')}
        confirmLabel={t('admin.users.deactivate')}
        cancelLabel={t('admin.cancel')}
        isPending={busy}
        onConfirm={() => {
          setDeactivating(false);
          setActive(false);
        }}
      />
    </PanelFrame>
  );
}
