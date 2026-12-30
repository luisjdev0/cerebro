import { useRef, useState, type FormEvent } from 'react';
import { Trash2 } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { Button } from 'tabdeck-ui';
import { addGroupMember, createGroup, deleteGroup, removeGroupMember, setGroupScopes, updateGroup, type AdminUser, type Group } from '../lib/admin';
import { hasEmptyRestriction, listChanges, packList, packScope, scopeFrom, scopesPayload, unpackList, unpackScope } from '../lib/adminForms';
import { dropDraft } from '../lib/drafts';
import { slugify } from '../lib/memories';
import { Picker, useAdminError } from './adminUi';
import { Confirm, useDraft } from './parts';
import { ScopeEditor } from './ScopeEditor';
import { PanelFrame } from './SplitView';

export const groupDraftKey = (slug: string | null) => (slug === null ? 'group-new' : `group-edit:${slug}`);

/** Create a group, or edit and delete one: name, members and what it grants, saved together. */
export function GroupPanel({ group, users, onClose, onCancel, onSaved, onChanged, onDeleted }: {
  /** `null` to create one. */
  group: Group | null;
  users: AdminUser[];
  onClose: () => void;
  onCancel: () => void;
  onSaved: () => void;
  /** Something was applied and the panel stays. */
  onChanged: () => void;
  onDeleted: () => void;
}) {
  const { t } = useTranslation();
  const errMsg = useAdminError();
  const draftKey = groupDraftKey(group?.slug ?? null);
  const initial = {
    name: group?.name ?? '',
    slug: group?.slug ?? '',
    slugTouched: false,
    members: packList(group?.members ?? []),
    scope: packScope(scopeFrom(group?.allowed_modules, group?.module_scopes)),
  };
  const [form, update] = useDraft(draftKey, initial);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();
  const [deleting, setDeleting] = useState(false);
  // A new group that was created but could not get everything: trying again does not create it twice.
  const created = useRef<string | null>(null);

  const scope = unpackScope(form.scope);
  const chosen = unpackList(form.members);
  const changes = listChanges(group?.members ?? [], chosen);
  const before = unpackScope(initial.scope);
  const grants = (v: typeof scope) => JSON.stringify([v.modules, scopesPayload(v)]);
  const scopeChanged = grants(scope) !== grants(before);
  // A new group may be created without scopes; the API takes no empty list of modules.
  const scopeInvalid = hasEmptyRestriction(scope) || (scope.modules.length === 0 && scopeChanged);
  const unchanged = group !== null && form.name.trim() === group.name && !scopeChanged && changes.add.length + changes.remove.length === 0;
  const candidates = users.filter((u) => u.revoked_at === null || group?.members.includes(u.name)).map((u) => ({ value: u.name, label: u.name }));

  const run = async (fn: () => Promise<void>) => {
    setBusy(true);
    setError(undefined);
    try {
      await fn();
    } catch (e) {
      setError(errMsg(e));
      onChanged();
    } finally {
      setBusy(false);
    }
  };

  const submit = (e: FormEvent) => {
    e.preventDefault();
    const name = form.name.trim();
    void run(async () => {
      let slug = group?.slug ?? created.current;
      if (slug === null) slug = created.current = (await createGroup({ slug: form.slug, name })).slug;
      else if (name !== group?.name) await updateGroup(slug, name);
      for (const user of changes.add) await addGroupMember(slug, user);
      for (const user of changes.remove) await removeGroupMember(slug, user);
      if (scopeChanged) await setGroupScopes(slug, scope.modules, scopesPayload(scope));
      dropDraft(draftKey);
      onSaved();
    });
  };

  return (
    <PanelFrame
      title={group ? t('admin.groups.editTitle') : t('admin.groups.newTitle')}
      onClose={onClose}
      footer={
        <>
          <Button variant="secondary" disabled={busy} onClick={onCancel}>{t('admin.cancel')}</Button>
          <Button variant="primary" type="submit" form="group-form" disabled={busy || unchanged || scopeInvalid || !form.name.trim() || !form.slug}>
            {busy ? t('admin.saving') : group ? t('admin.save') : t('admin.create')}
          </Button>
        </>
      }
    >
      {!group && <p className="cb-muted">{t('admin.groups.newDesc')}</p>}
      <form id="group-form" className="cb-form" onSubmit={submit}>
        <label className="cb-field">
          <span>{t('admin.groups.name')}</span>
          <input
            data-autofocus={group ? undefined : true}
            required
            className="cb-input"
            value={form.name}
            onChange={(e) => update({ name: e.target.value, ...(group || form.slugTouched ? {} : { slug: slugify(e.target.value) }) })}
          />
        </label>
        <label className="cb-field">
          <span>{t('admin.groups.slug')}</span>
          <input
            required
            readOnly={group !== null || created.current !== null}
            pattern={group ? undefined : '[a-z0-9]+(-[a-z0-9]+)*'}
            maxLength={100}
            className="cb-input cb-mono"
            value={form.slug}
            onChange={(e) => update({ slug: e.target.value, slugTouched: true })}
          />
          <small>{group ? t('admin.groups.slugFixed') : t('admin.groups.slugHint')}</small>
        </label>
      </form>

      <h3>{t('admin.groups.members')}</h3>
      <Picker
        chosen={chosen}
        options={candidates}
        add={t('admin.groups.addMember')}
        removeLabel={(user) => t('admin.groups.removeMember', { user })}
        disabled={busy}
        onChange={(next) => update({ members: packList(next) })}
      />

      <h3>{t('admin.groups.scopes')}</h3>
      <p className="cb-muted">{t('admin.groups.scopesHint')}</p>
      <ScopeEditor value={scope} onChange={(next) => update({ scope: packScope(next) })} disabled={busy} />
      {group && group.allowed_modules === null && <p className="cb-warn">{t('admin.groups.noScopesYet')}</p>}
      {scopeInvalid && <p className="cb-muted">{t('admin.groups.scopeInvalid')}</p>}
      {error && <p role="alert" className="cb-error">{error}</p>}

      {group && (
        <div className="cb-danger-zone">
          <button type="button" className="cb-outline cb-outline--danger" disabled={busy} onClick={() => setDeleting(true)}>
            <Trash2 size={15} aria-hidden /> {t('admin.groups.delete')}…
          </button>
        </div>
      )}
      <Confirm
        open={deleting}
        onOpenChange={setDeleting}
        title={t('admin.groups.deleteTitle', { name: group?.name })}
        description={t('admin.groups.deleteDesc', { count: group?.members.length ?? 0 })}
        confirmLabel={t('admin.groups.delete')}
        cancelLabel={t('admin.cancel')}
        isPending={busy}
        onConfirm={() => {
          setDeleting(false);
          void run(async () => {
            await deleteGroup(group!.slug);
            dropDraft(draftKey);
            onDeleted();
          });
        }}
      />
    </PanelFrame>
  );
}
