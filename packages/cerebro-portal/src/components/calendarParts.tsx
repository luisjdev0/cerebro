// Small pieces shared by the calendar screens.
import { useCallback, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Select } from 'tabdeck-ui';
import { ApiError } from '../lib/api';
import { useAuth } from '../lib/auth';
import { COLORS, isUntouchedDefault, parseHidden, toggleHidden, type CalendarRow, type Item } from '../lib/calendar';
import { useErrorMessage } from './formUi';

/** The colours of what is not a calendar. */
export const SOURCE_COLORS = { task: '#d97706', project: '#7c3aed', hook: '#64748b' } as const;

export const itemColor = (item: Item): string => {
  if (item.source === 'task') return SOURCE_COLORS.task;
  if (item.source === 'project' || item.source === 'stage') return SOURCE_COLORS.project;
  if (item.source === 'hook') return SOURCE_COLORS.hook;
  return item.color ?? COLORS[0]!;
};

/** "My events" is stored in English. */
export function useCalendarName() {
  const { t } = useTranslation();
  return (calendar: CalendarRow): string => (isUntouchedDefault(calendar) ? t('calendar.myEvents') : calendar.name);
}

/** A project or a stage is named by its kind, as the planner does not put it in the title. */
export function useItemTitle() {
  const { t } = useTranslation();
  return (item: Item): string => {
    if (item.source === 'project') return t('calendar.goalTitle', { title: item.title });
    if (item.source === 'stage') return t('calendar.stageTitle', { title: item.title });
    return item.title;
  };
}

export function useCalendarError() {
  const { t } = useTranslation();
  const base = useErrorMessage();
  return (e: unknown): string => {
    if (e instanceof ApiError) {
      if (e.status === 404) return t('calendar.errors.missing');
      if (e.status === 503 && /CALENDAR_SECRET_KEY/i.test(e.message)) return t('calendar.errors.noKey');
      if (e.status === 429) return t('calendar.errors.tooSoon');
      if (e.status === 409 && /refreshed already/.test(e.message)) return t('calendar.errors.refreshing');
      if (e.status === 409 && /calendars of this kind/.test(e.message)) return t('calendar.errors.limit');
      if (e.status === 409) return e.message;
    }
    return base(e);
  };
}

/** What the person switched off, kept per account. */
export function useHiddenCalendars() {
  const { session } = useAuth();
  const key = `cerebro.calendar.${session?.name ?? ''}.hidden`;
  const [hidden, setHidden] = useState(() => {
    try {
      return parseHidden(localStorage.getItem(key));
    } catch {
      return parseHidden(null);
    }
  });
  const toggle = useCallback(
    (name: string) =>
      setHidden((current) => {
        const next = toggleHidden(current, name);
        try {
          localStorage.setItem(key, JSON.stringify(next));
        } catch {
          /* not remembered */
        }
        return next;
      }),
    [key],
  );
  return [hidden, toggle] as const;
}

/** The library's drop-down, as wide as its column. */
export function Pick({ label, value, options, hideLabel, disabled, onChange }: {
  label: string;
  value: string | number;
  options: [string | number, string][];
  hideLabel?: boolean;
  disabled?: boolean;
  onChange: (value: string) => void;
}) {
  return (
    <Select
      className="cb-pick"
      label={label}
      hideLabel={hideLabel}
      placeholder={false}
      disabled={disabled}
      value={String(value)}
      options={options.map(([v, text]) => ({ value: String(v), label: text }))}
      onChange={(e) => onChange(e.target.value)}
    />
  );
}

export function Swatches({ label, value, disabled, onChange }: { label: string; value: string; disabled?: boolean; onChange: (color: string) => void }) {
  const { t } = useTranslation();
  const picker = useRef<HTMLInputElement>(null);
  const chosen = value.toLowerCase();
  // Any colour outside the palette is the last circle's: picked here, or set from elsewhere (CLI, API).
  const custom = !COLORS.includes(chosen);
  const pick = () => picker.current?.click();
  return (
    <div className="cb-swatches" role="group" aria-label={label}>
      {COLORS.map((color, i) => (
        <button
          key={color}
          type="button"
          style={{ background: color }}
          aria-label={t('calendar.colorN', { n: i + 1 })}
          title={color}
          aria-pressed={color === chosen}
          disabled={disabled}
          onClick={() => onChange(color)}
        />
      ))}
      <span className="cb-swatches__more">
        <button
          type="button"
          className="cb-swatches__custom"
          style={custom ? { background: value } : undefined}
          aria-label={t('calendar.customColor')}
          title={custom ? chosen : t('calendar.customColor')}
          aria-pressed={custom}
          disabled={disabled}
          onClick={pick}
        >
          {custom ? null : '+'}
        </button>
        {/* Out of sight, under its button, so that the system's picker opens next to it. */}
        <input ref={picker} type="color" tabIndex={-1} aria-hidden="true" value={chosen} disabled={disabled} onChange={(e) => onChange(e.target.value)} />
      </span>
      {custom && (
        <span className="cb-swatches__own">
          {t('calendar.ownColor')} <code>{chosen}</code>
          {!disabled && (
            <button type="button" className="cb-link" onClick={pick}>
              {t('calendar.changeColor')}
            </button>
          )}
        </span>
      )}
    </div>
  );
}

export const Dot = ({ color }: { color: string }) => <i className="cb-dot" style={{ background: color }} aria-hidden />;
