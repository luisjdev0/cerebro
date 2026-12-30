// Small pieces of the administration screens.
import { X } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { ApiError } from '../lib/api';
import { isLastAdminError, MODULES, type AccessLevel, type ModuleId } from '../lib/admin';
import { useErrorMessage } from './formUi';

export function LevelPill({ level }: { level: AccessLevel | string | null }) {
  const { t } = useTranslation();
  if (!level) return null;
  return <span className="cb-pill" data-level={level}>{t(`admin.level.${level}`, { defaultValue: level })}</span>;
}

/** A row of badges that stays on one line in a table. */
export function Tags({ items }: { items: string[] }) {
  if (items.length === 0) return <span className="cb-muted">—</span>;
  return (
    <span className="cb-tags">
      {items.map((item) => (
        <span key={item} className="cb-badge">{item}</span>
      ))}
    </span>
  );
}

/** What a token or group reaches: the enabled modules, each marked when it is limited to a list. */
export function ModuleTags({ modules, restricted, none }: {
  modules: ModuleId[] | null;
  restricted: Partial<Record<ModuleId, boolean>>;
  /** What `null` means here. */
  none: string;
}) {
  const { t } = useTranslation();
  if (modules === null) return <Tags items={[none]} />;
  return <Tags items={MODULES.filter((m) => modules.includes(m)).map((m) => `${t(`admin.modules.${m}`)}${restricted[m] ? ' *' : ''}`)} />;
}

/** Like the shared error mapper, but the 409 "last admin" gets its own wording. */
export function useAdminError() {
  const { t } = useTranslation();
  const base = useErrorMessage();
  return (e: unknown) => {
    if (isLastAdminError(e)) return t('admin.errors.lastAdmin');
    if (e instanceof ApiError && e.status === 409 && e.message) return e.message;
    return base(e);
  };
}

/** On/off switch (role="switch"): the visible state is the checked prop, the parent flips it. */
export function Switch({ checked, onChange, disabled, label }: { checked: boolean; onChange: (next: boolean) => void; disabled?: boolean; label: string }) {
  return (
    <button type="button" role="switch" className="cb-switch" aria-checked={checked} aria-label={label} title={label} disabled={disabled} onClick={() => onChange(!checked)}>
      <i aria-hidden />
    </button>
  );
}

/** The chosen ones as removable badges, and the rest to add from a list. */
export function Picker({ chosen, options, add, removeLabel, disabled, onChange }: {
  chosen: string[];
  options: { value: string; label: string }[];
  /** What the list to add from says. */
  add: string;
  removeLabel: (label: string) => string;
  disabled?: boolean;
  onChange: (next: string[]) => void;
}) {
  const nameOf = (value: string) => options.find((o) => o.value === value)?.label ?? value;
  const rest = options.filter((o) => !chosen.includes(o.value));
  return (
    <div className="cb-tags cb-picker">
      {chosen.map((value) => (
        <span key={value} className="cb-badge cb-badge--removable">
          {nameOf(value)}
          <button type="button" aria-label={removeLabel(nameOf(value))} title={removeLabel(nameOf(value))} disabled={disabled} onClick={() => onChange(chosen.filter((x) => x !== value))}>
            <X size={11} aria-hidden />
          </button>
        </span>
      ))}
      {rest.length > 0 && (
        <select className="cb-add" aria-label={add} value="" disabled={disabled} onChange={(e) => e.target.value && onChange([...chosen, e.target.value])}>
          <option value="">+ {add}</option>
          {rest.map((o) => (
            <option key={o.value} value={o.value}>{o.label}</option>
          ))}
        </select>
      )}
    </div>
  );
}
