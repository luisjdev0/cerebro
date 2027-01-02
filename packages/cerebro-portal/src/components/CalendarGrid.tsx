// The month and week grids. What is tapped is told to the screen, which shows it at the side.
import { useEffect, useRef, type CSSProperties } from 'react';
import { useTranslation } from 'react-i18next';
import { clock, isGroup, longDay, MIN_BLOCK, placeDay, weekdayShort, type Entry } from '../lib/calendar';
import { useLocale } from '../lib/i18n';
import { itemColor, useItemTitle } from './calendarParts';

/** Entries of a day listed in a month cell before the rest are counted. */
const CELL_ROWS = 3;
const HOUR_PX = 52;
const FIRST_HOUR = 8;

type Common = {
  days: string[];
  entries: Map<string, Entry[]>;
  today: string;
  selected: string | null;
  /** Days with more runs than what is listed. */
  capped: Set<string>;
  onSelect: (entry: Entry) => void;
};

function Chip({ entry, selected, capped, time, onSelect }: { entry: Entry; selected: boolean; capped: boolean; time: boolean; onSelect: (entry: Entry) => void }) {
  const itemTitle = useItemTitle();
  const group = isGroup(entry);
  const title = itemTitle(entry.item);
  return (
    <button
      type="button"
      className="cb-chipev"
      style={{ '--cb-c': itemColor(entry.item) } as CSSProperties}
      aria-pressed={selected}
      title={title}
      onClick={() => onSelect(entry)}
    >
      {time && !entry.allDay && !group && entry.starts && <b>{clock(entry.startMin)}</b>}
      <span>{title}</span>
      {group && <em>×{entry.times!.length}{capped ? '+' : ''}</em>}
    </button>
  );
}

export function MonthView({ days, entries, today, selected, capped, month, phone, onSelect, onDay }: Common & {
  /** `YYYY-MM` of the month on view: the rest is faded. */
  month: string;
  phone: boolean;
  onDay: (day: string) => void;
}) {
  const { t } = useTranslation();
  const { lang } = useLocale();
  return (
    <div className="cb-month">
      <div className="cb-month__head" aria-hidden>
        {days.slice(0, 7).map((day) => (
          <span key={day}>{weekdayShort(day, lang)}</span>
        ))}
      </div>
      <div className="cb-month__grid">
        {days.map((day) => {
          const list = entries.get(day) ?? [];
          // "+1 more" would take the room of the entry it hides.
          const shown = list.length > CELL_ROWS + 1 ? list.slice(0, CELL_ROWS) : list;
          const label = `${longDay(day, lang)} · ${t('calendar.count', { count: list.length })}`;
          const number = <span className="cb-daynum" data-today={day === today || undefined}>{Number(day.slice(8))}</span>;
          return (
            // The whole cell opens its day; the entries and the number are buttons of their own.
            <div
              key={day}
              className="cb-cell"
              data-out={!day.startsWith(month) || undefined}
              data-selected={selected === `day:${day}` || undefined}
              onClick={(event) => {
                if (!(event.target as HTMLElement).closest('button')) onDay(day);
              }}
            >
              {phone ? (
                <button type="button" className="cb-cell__tap" aria-label={label} onClick={() => onDay(day)}>
                  {number}
                  <span className="cb-cell__dots">
                    {list.slice(0, 4).map((e) => (
                      <i key={e.key} style={{ background: itemColor(e.item) }} />
                    ))}
                    {list.length > 4 && <small>+{list.length - 4}</small>}
                  </span>
                </button>
              ) : (
                <>
                  <button type="button" className="cb-cell__day" aria-label={label} onClick={() => onDay(day)}>
                    {number}
                  </button>
                  {shown.map((entry) => (
                    <Chip key={entry.key} entry={entry} time selected={selected === entry.key} capped={capped.has(day)} onSelect={onSelect} />
                  ))}
                  {shown.length < list.length && (
                    <button type="button" className="cb-cell__more" onClick={() => onDay(day)}>
                      {t('calendar.more', { count: list.length - shown.length })}
                    </button>
                  )}
                </>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}

export function WeekView({ days, entries, today, selected, capped, onSelect }: Common) {
  const { t } = useTranslation();
  const { lang } = useLocale();
  const itemTitle = useItemTitle();
  const scroller = useRef<HTMLDivElement>(null);
  const first = days[0];
  useEffect(() => {
    if (scroller.current) scroller.current.scrollTop = FIRST_HOUR * HOUR_PX;
  }, [first]);

  return (
    <div ref={scroller} className="cb-week" data-single={days.length === 1 || undefined} style={{ '--cb-days': days.length } as CSSProperties}>
      <div className="cb-week__inner">
        <div className="cb-week__top">
          <div className="cb-week__row">
            <span />
            {days.map((day) => (
              <b key={day} data-today={day === today || undefined}>{weekdayShort(day, lang)} {Number(day.slice(8))}</b>
            ))}
          </div>
          <div className="cb-week__row cb-week__allday">
            <span>{t('calendar.allDay')}</span>
            {days.map((day) => (
              <div key={day}>
                {(entries.get(day) ?? [])
                  .filter((e) => e.allDay || isGroup(e))
                  .map((entry) => (
                    <Chip key={entry.key} entry={entry} time={false} selected={selected === entry.key} capped={capped.has(day)} onSelect={onSelect} />
                  ))}
              </div>
            ))}
          </div>
        </div>
        <div className="cb-week__row cb-week__body" style={{ '--cb-hour': `${HOUR_PX}px` } as CSSProperties}>
          <div className="cb-week__hours" aria-hidden>
            {Array.from({ length: 24 }, (_, hour) => (
              <span key={hour}>{clock(hour * 60)}</span>
            ))}
          </div>
          {days.map((day) => (
            <div key={day} className="cb-week__day">
              {placeDay(entries.get(day) ?? []).map(({ entry, column, columns }) => {
                const minutes = Math.max(MIN_BLOCK, entry.endMin - entry.startMin);
                const title = itemTitle(entry.item);
                const when = entry.times ? clock(entry.startMin) : `${clock(entry.startMin)} – ${clock(entry.endMin)}`;
                return (
                  <button
                    key={entry.key}
                    type="button"
                    className="cb-block"
                    data-short={minutes < 45 || undefined}
                    data-narrow={columns > 1 || undefined}
                    style={{
                      '--cb-c': itemColor(entry.item),
                      top: (entry.startMin / 60) * HOUR_PX,
                      height: (Math.min(minutes, 1440 - entry.startMin) / 60) * HOUR_PX - 2,
                      insetInlineStart: `calc(${(column / columns) * 100}% + 2px)`,
                      width: `calc(${100 / columns}% - 4px)`,
                    } as CSSProperties}
                    aria-pressed={selected === entry.key}
                    title={`${title} · ${when}`}
                    onClick={() => onSelect(entry)}
                  >
                    <b>{title}</b>
                    <small>{when}</small>
                  </button>
                );
              })}
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
