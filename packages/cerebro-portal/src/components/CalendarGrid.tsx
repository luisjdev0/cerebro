// The month and week grids. What is tapped is told to the screen, which shows it at the side; so is a
// stretch of the week or day grid that is dragged or clicked to write a new event there.
import { useEffect, useRef, useState, type CSSProperties, type PointerEvent as RPointerEvent } from 'react';
import { useTranslation } from 'react-i18next';
import { clock, formSpan, isGroup, longDay, MIN_BLOCK, pickedDays, pickedHour, pickedTimes, placeDay, SNAP_MIN, weekdayShort, type Entry, type EventForm, type Picked } from '../lib/calendar';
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

/** Where the new event falls on a day of the hour grid. */
function Ghost({ form, day, name }: { form: EventForm; day: string; name: string }) {
  const span = formSpan(form, day);
  if (!span) return null;
  return (
    <div className="cb-ghost" style={{ top: (span.startMin / 60) * HOUR_PX, height: Math.max(SNAP_MIN, span.endMin - span.startMin) * (HOUR_PX / 60) - 2 }}>
      <b>{name}</b>
      <small>{clock(span.startMin)} – {clock(span.endMin)}</small>
    </div>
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

type Drag = { allDay: false; day: string; from: number; to: number } | { allDay: true; from: string; to: string };

export function WeekView({ days, entries, today, selected, capped, onSelect, draft, onPick }: Common & {
  /** The new event being written at the side, drawn on the grid. */
  draft: EventForm | null;
  onPick: (picked: Picked) => void;
}) {
  const { t } = useTranslation();
  const { lang } = useLocale();
  const itemTitle = useItemTitle();
  const scroller = useRef<HTMLDivElement>(null);
  const first = days[0];
  useEffect(() => {
    if (scroller.current) scroller.current.scrollTop = FIRST_HOUR * HOUR_PX;
  }, [first]);

  // What is being dragged with a mouse or a pen. A finger scrolls the grid, so it only taps.
  const [drag, setDrag] = useState<Drag | null>(null);
  const moved = useRef(false);
  const finger = useRef(false);
  const dragging = drag !== null;
  useEffect(() => {
    if (!dragging) return;
    const cancel = (e: KeyboardEvent) => {
      if (e.key !== 'Escape') return;
      e.preventDefault();
      e.stopPropagation();
      setDrag(null);
    };
    window.addEventListener('keydown', cancel, true);
    return () => window.removeEventListener('keydown', cancel, true);
  }, [dragging]);

  const minuteAt = (column: Element, y: number) => {
    const minute = ((y - column.getBoundingClientRect().top) / HOUR_PX) * 60;
    return Math.max(0, Math.min(1440, minute));
  };
  const onEmpty = (e: { target: EventTarget }) => !(e.target as HTMLElement).closest('button');
  const begin = (e: RPointerEvent<HTMLDivElement>, next: () => Drag) => {
    finger.current = e.pointerType === 'touch';
    if (finger.current || e.button !== 0 || !onEmpty(e)) return;
    e.preventDefault();
    e.currentTarget.setPointerCapture(e.pointerId);
    moved.current = false;
    setDrag(next());
  };
  const moveTimed = (e: RPointerEvent<HTMLDivElement>) => {
    if (!drag || drag.allDay) return;
    // Dragging at an edge of what is on view brings the rest of the day.
    const box = scroller.current?.getBoundingClientRect();
    if (box && e.clientY > box.bottom - 24) scroller.current!.scrollTop += 16;
    const to = Math.round(minuteAt(e.currentTarget, e.clientY) / SNAP_MIN) * SNAP_MIN;
    if (to !== drag.from) moved.current = true;
    setDrag({ ...drag, to });
  };
  const moveDays = (e: RPointerEvent<HTMLDivElement>) => {
    if (!drag?.allDay) return;
    const cells = [...e.currentTarget.parentElement!.querySelectorAll<HTMLElement>('[data-day]')];
    const over = cells.find((cell) => {
      const box = cell.getBoundingClientRect();
      return e.clientX >= box.left && e.clientX < box.right;
    });
    if (over) setDrag({ ...drag, to: over.dataset.day! });
  };
  const end = () => {
    if (!drag) return;
    setDrag(null);
    if (drag.allDay) onPick(pickedDays(drag.from, drag.to));
    else onPick(moved.current ? pickedTimes(drag.day, drag.from, drag.to) : pickedHour(drag.day, drag.from));
  };
  const cancel = () => setDrag(null);

  const picked: EventForm | Picked | null = drag
    ? drag.allDay
      ? pickedDays(drag.from, drag.to)
      : moved.current
        ? pickedTimes(drag.day, drag.from, drag.to)
        : pickedHour(drag.day, drag.from)
    : null;
  const shown = (picked ? { ...(draft ?? { title: '' }), ...picked } : draft) as EventForm | null;
  const name = shown?.title.trim() || t('calendar.untitled');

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
              <div
                key={day}
                data-day={day}
                onPointerDown={(e) => begin(e, () => ({ allDay: true, from: day, to: day }))}
                onPointerMove={moveDays}
                onPointerUp={end}
                onPointerCancel={cancel}
                onClick={(e) => finger.current && onEmpty(e) && onPick(pickedDays(day, day))}
              >
                {shown?.allDay && day >= shown.startDate && day <= shown.endDate && <span className="cb-ghost cb-ghost--day">{name}</span>}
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
            <div
              key={day}
              className="cb-week__day"
              onPointerDown={(e) => {
                const from = Math.floor(minuteAt(e.currentTarget, e.clientY) / SNAP_MIN) * SNAP_MIN;
                begin(e, () => ({ allDay: false, day, from, to: from }));
              }}
              onPointerMove={moveTimed}
              onPointerUp={end}
              onPointerCancel={cancel}
              onClick={(e) => {
                if (finger.current && onEmpty(e)) onPick(pickedHour(day, Math.floor(minuteAt(e.currentTarget, e.clientY) / 30) * 30));
              }}
            >
              {shown && <Ghost form={shown} day={day} name={name} />}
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
