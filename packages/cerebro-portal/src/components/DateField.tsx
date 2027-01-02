// A day chosen with the Tabdeck calendar; the value is `YYYY-MM-DD`, or empty.
import { useId, useRef, useState } from 'react';
import { X } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { DateTimePicker } from 'tabdeck-ui';
import { today } from '../lib/planner';
import { useLocale } from '../lib/i18n';
import { useFirstWeekday } from '../lib/preferences';

export function DateField({ label, value, disabled, required, onChange }: { label: string; value: string; disabled?: boolean; required?: boolean; onChange: (value: string) => void }) {
  const firstWeekday = useFirstWeekday();
  const { t } = useTranslation();
  const { formatDate } = useLocale();
  const id = useId();
  const anchor = useRef<HTMLButtonElement>(null);
  const [open, setOpen] = useState(false);
  const [year, month, day] = value.split('-').map(Number);

  return (
    <div className="cb-field">
      <span id={id}>{label}</span>
      <span className="cb-date">
        <button
          ref={anchor}
          type="button"
          className="cb-input cb-date__value"
          aria-labelledby={`${id} ${id}-value`}
          aria-haspopup="dialog"
          disabled={disabled}
          onClick={() => setOpen(true)}
        >
          <span id={`${id}-value`} className={value ? undefined : 'cb-muted'}>{value ? formatDate(value) : t('planner.noDate')}</span>
        </button>
        {value && !disabled && !required && (
          <button type="button" className="cb-icon" aria-label={t('planner.clearDate', { name: label })} title={t('planner.clearDate', { name: label })} onClick={() => onChange('')}>
            <X size={14} aria-hidden />
          </button>
        )}
      </span>
      <DateTimePicker
        dateOnly
        weekStartsOn={firstWeekday}
        open={open}
        anchorRef={anchor}
        value={value ? new Date(year!, month! - 1, day!) : null}
        label={label}
        onAccept={(date) => {
          onChange(today(date));
          setOpen(false);
        }}
        onCancel={() => setOpen(false)}
      />
    </div>
  );
}
