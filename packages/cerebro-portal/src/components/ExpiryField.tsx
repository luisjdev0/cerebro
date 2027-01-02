import { useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { DateTimePicker } from 'tabdeck-ui';
import { useFirstWeekday } from '../lib/preferences';
import { EXPIRY_DAYS, MAX_EXPIRY_DAYS, type ExpiryValue } from '../lib/expiry';
import { useDateTime } from './dates';

const OTHER = 'other';
const isMoment = (value: ExpiryValue) => value !== '' && !/^\d+$/.test(value);

/** When a memory or a context stops showing: a list of choices, and a calendar for any other moment. */
export function ExpiryField({ value, onChange }: { value: ExpiryValue; onChange: (value: ExpiryValue) => void }) {
  const firstWeekday = useFirstWeekday();
  const { t } = useTranslation();
  const format = useDateTime();
  const list = useRef<HTMLSelectElement>(null);
  /** The limits of the calendar, set while it is open. */
  const [picking, setPicking] = useState<{ min: Date; max: Date } | null>(null);
  const open = () =>
    setPicking({ min: new Date(Date.now() + 60_000), max: new Date(Date.now() + MAX_EXPIRY_DAYS * 86_400_000) });

  return (
    <>
      <label className="cb-field">
        <span>{t('memory.expiry.field')}</span>
        <select
          ref={list}
          className="cb-input"
          value={picking ? OTHER : value}
          onChange={(e) => (e.target.value === OTHER ? open() : onChange(e.target.value))}
        >
          <option value="">{t('memory.expiry.permanent')}</option>
          {EXPIRY_DAYS.map((days) => (
            <option key={days} value={String(days)}>{t('memory.expiry.in', { count: days })}</option>
          ))}
          {isMoment(value) && <option value={value}>{format(value)}</option>}
          <option value={OTHER}>{t('memory.expiry.other')}</option>
        </select>
      </label>
      {/* Outside the label, which would pass the calendar's clicks to the list. */}
      <DateTimePicker
        weekStartsOn={firstWeekday}
        open={picking !== null}
        anchorRef={list}
        value={isMoment(value) ? new Date(value) : null}
        min={picking?.min}
        max={picking?.max}
        label={t('memory.expiry.field')}
        onAccept={(date) => {
          onChange(date.toISOString());
          setPicking(null);
        }}
        onCancel={() => setPicking(null)}
      />
    </>
  );
}
