// The chart of the timeline: a column of names that stays and an axis of days that scrolls. Bars and
// targets are buttons that open their record; where it can be edited they are also dragged.
import { useEffect, useLayoutEffect, useRef, useState, type CSSProperties, type PointerEvent as RPointerEvent, type ReactNode } from 'react';
import { ChevronDown, ChevronRight } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { usePhone } from 'tabdeck-ui';
import { useLocale } from '../lib/i18n';
import { isOverdue, share } from '../lib/planner';
import {
  chartRange,
  DAY_WIDTH,
  dayIso,
  dayNumber,
  dragDates,
  dragMode,
  monthTicks,
  projectLate,
  projectSpan,
  sameDates,
  spanOf,
  stageDates,
  stageLate,
  stageSpan,
  taskDates,
  taskLate,
  weekTicks,
  type Dates,
  type DateTarget,
  type DragMode,
  type Row,
  type Span,
  type TimelineProject,
  type Zoom,
} from '../lib/timeline';
import { STATUS_COLOR } from './plannerUi';

/** How long a finger rests on a bar before it is picked up; moving sooner scrolls. */
const HOLD_MS = 350;

const targetKey = (t: DateTarget) => `${t.kind}:${t.id}`;

type Drag = { key: string; dates: Dates };
type Session = { target: DateTarget; mode: DragMode; dates: Dates; next: Dates; x: number; y: number; scroll: number; armed: boolean; moved: boolean; stop: () => void };

/** Dragging with a pointer. Nothing is saved until it is released; Escape leaves it as it was. */
function useBarDrag(scroller: React.RefObject<HTMLDivElement | null>, dayWidth: number, onChange: (target: DateTarget, dates: Dates) => void) {
  const [drag, setDrag] = useState<Drag | null>(null);
  const session = useRef<Session | null>(null);
  // The click that follows a drag must not also open the record.
  const dragged = useRef(false);
  const change = useRef(onChange);
  change.current = onChange;

  useEffect(() => {
    const box = scroller.current;
    // Not passive, and there before the touch starts: a bar that was picked up must not scroll the chart.
    const hold = (e: TouchEvent) => session.current?.armed && e.preventDefault();
    box?.addEventListener('touchmove', hold, { passive: false });
    return () => {
      box?.removeEventListener('touchmove', hold);
      session.current?.stop();
    };
  }, [scroller]);

  const start = (e: RPointerEvent<HTMLElement>, target: DateTarget, dates: Dates, mode?: DragMode) => {
    dragged.current = false;
    if (e.button !== 0 || session.current) return;
    const touch = e.pointerType === 'touch';
    const box = e.currentTarget.getBoundingClientRect();
    const pointer = e.pointerId;
    let timer = 0;
    const own: Session = {
      target,
      dates,
      next: dates,
      mode: mode ?? dragMode(e.clientX - box.left, box.width, touch ? 16 : 8),
      x: e.clientX,
      y: e.clientY,
      scroll: scroller.current?.scrollLeft ?? 0,
      armed: !touch,
      moved: false,
      stop: () => {
        window.clearTimeout(timer);
        window.removeEventListener('pointermove', move);
        window.removeEventListener('pointerup', up);
        window.removeEventListener('pointercancel', cancel);
        window.removeEventListener('keydown', key, true);
        session.current = null;
        setDrag(null);
      },
    };
    const move = (event: PointerEvent) => {
      if (event.pointerId !== pointer) return;
      if (!own.armed) {
        if (Math.hypot(event.clientX - own.x, event.clientY - own.y) > 8) own.stop();
        return;
      }
      const dx = event.clientX - own.x + ((scroller.current?.scrollLeft ?? 0) - own.scroll);
      if (!own.moved && Math.abs(dx) < 4) return;
      own.moved = true;
      own.next = dragDates(own.mode, own.dates, Math.round(dx / dayWidth));
      setDrag({ key: targetKey(target), dates: own.next });
    };
    const finish = () => {
      if (own.moved) {
        dragged.current = true;
        // The click, when there is one, comes right after the release.
        window.setTimeout(() => (dragged.current = false));
      }
      own.stop();
    };
    const up = (event: PointerEvent) => {
      if (event.pointerId !== pointer) return;
      const changed = own.moved && !sameDates(own.next, own.dates);
      finish();
      if (changed) change.current(own.target, own.next);
    };
    const cancel = (event: PointerEvent) => event.pointerId === pointer && finish();
    const key = (event: KeyboardEvent) => {
      if (event.key !== 'Escape' || !own.moved) return;
      event.preventDefault();
      event.stopPropagation();
      own.next = own.dates;
      setDrag(null);
      // Until the button is released, moving does nothing more.
      window.removeEventListener('pointermove', move);
    };
    if (touch) {
      timer = window.setTimeout(() => {
        own.armed = true;
        setDrag({ key: targetKey(target), dates });
        navigator.vibrate?.(10);
      }, HOLD_MS);
    }
    session.current = own;
    window.addEventListener('pointermove', move);
    window.addEventListener('pointerup', up);
    window.addEventListener('pointercancel', cancel);
    window.addEventListener('keydown', key, true);
  };

  /** True once for the click that ends a drag. */
  const swallow = () => {
    const was = dragged.current;
    dragged.current = false;
    return was;
  };
  return { drag, start, swallow };
}

export type GanttProps = {
  rows: Row[];
  /** Everything loaded, filtered out or not: what the axis covers. */
  projects: TimelineProject[];
  single: boolean;
  zoom: Zoom;
  today: string;
  /** The record whose panel is open, as `kind:id`. */
  selected: string | null;
  /** Records whose change is being saved: they are not dragged again meanwhile. */
  saving: string[];
  /** Goes up to bring today into view. */
  goToday: number;
  onOpen: (target: DateTarget) => void;
  onToggle: (key: string) => void;
  onChange: (target: DateTarget, dates: Dates) => void;
};

export function GanttChart({ rows, projects, single, zoom, today, selected, saving, goToday, onOpen, onToggle, onChange }: GanttProps) {
  const { t } = useTranslation();
  const { lang, formatDate } = useLocale();
  const phone = usePhone();
  const names = phone ? 150 : 300;
  const dayWidth = DAY_WIDTH[zoom];
  const scroller = useRef<HTMLDivElement>(null);
  const [visible, setVisible] = useState(0);
  const range = chartRange(projects, today, zoom, Math.ceil(visible / dayWidth));
  const width = range.days * dayWidth;
  const x = (day: number) => (day - range.from) * dayWidth;
  const now = dayNumber(today);
  const { drag, start, swallow } = useBarDrag(scroller, dayWidth, onChange);

  useLayoutEffect(() => {
    const box = scroller.current!;
    const measure = () => box.clientWidth && setVisible(Math.max(0, box.clientWidth - names));
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(box);
    return () => observer.disconnect();
  }, [names]);

  // The start, when today is in sight from there; else today a third of the way in. A date moved before
  // the start shifts the axis: what was seen stays.
  const shown = useRef<{ from: number; zoom: Zoom } | null>(null);
  const todayAt = () => {
    const room = scroller.current!.clientWidth - names;
    return x(now) < room * 0.6 ? 0 : x(now) - room / 3;
  };
  useLayoutEffect(() => {
    const box = scroller.current!;
    if (!visible) return;
    if (!shown.current || shown.current.zoom !== zoom) box.scrollLeft = todayAt();
    else box.scrollLeft += (shown.current.from - range.from) * dayWidth;
    shown.current = { from: range.from, zoom };
  }, [range.from, zoom, visible > 0]);
  useEffect(() => {
    if (goToday) scroller.current?.scrollTo({ left: todayAt(), behavior: 'smooth' });
  }, [goToday]);

  const month = new Intl.DateTimeFormat(lang, { month: 'long', year: 'numeric', timeZone: 'UTC' });
  const short = (iso: string) =>
    new Intl.DateTimeFormat(lang, { day: 'numeric', month: 'short', ...(iso.slice(0, 4) === today.slice(0, 4) ? {} : { year: 'numeric' }), timeZone: 'UTC' })
      .format(Date.parse(`${iso}T00:00:00Z`))
      .replace('.', '');
  // On the axis the month above says the year.
  const tick = new Intl.DateTimeFormat(lang, { day: 'numeric', month: 'short', timeZone: 'UTC' });
  const capital = (text: string) => text.charAt(0).toLocaleUpperCase(lang) + text.slice(1).replace(' de ', ' ');
  const months = monthTicks(range.from, range.days);
  const weeks = zoom === 'weeks' ? weekTicks(range.from, range.days) : [];
  const dated = (dates: Dates) => [dates.start, dates.end].filter(Boolean).map((d) => formatDate(d!)).join(' – ');

  /** What the dragged record shows meanwhile. */
  const live = (target: DateTarget, dates: Dates) => (drag?.key === targetKey(target) ? drag.dates : dates);

  function open(target: DateTarget) {
    if (!swallow()) onOpen(target);
  }

  function bar({ target, span, dates, editable, name, color, progress, late, label, shape }: {
    target: DateTarget;
    span: Span;
    dates: Dates;
    editable: boolean;
    name: string;
    color: string;
    /** Share done: an outlined bar filled up to it. Solid when left out. */
    progress?: number;
    late?: boolean;
    label?: ReactNode;
    shape: 'task' | 'group' | 'derived';
  }) {
    const key = targetKey(target);
    const movable = editable && !saving.includes(key);
    const left = x(span.from);
    const size = Math.max((span.to - span.from + 1) * dayWidth, 8);
    return (
      <>
        <button
          type="button"
          className="cb-gantt__bar"
          data-shape={shape}
          data-editable={movable || undefined}
          data-late={late || undefined}
          data-selected={selected === key || undefined}
          data-dragging={drag?.key === key || undefined}
          data-outline={progress !== undefined || undefined}
          style={{ left, width: size, '--cb-c': color } as CSSProperties}
          aria-label={`${name}: ${dated(dates)}`}
          title={`${name}\n${dated(dates)}`}
          onPointerDown={movable ? (e) => start(e, target, dates) : undefined}
          onContextMenu={(e) => movable && e.preventDefault()}
          onClick={() => open(target)}
        >
          {progress !== undefined && <i style={{ width: `${progress * 100}%` }} />}
          {movable && (
            <>
              <b data-end="start" aria-hidden />
              <b data-end="end" aria-hidden />
            </>
          )}
        </button>
        {label && <span className="cb-gantt__label" style={{ left: left + size + 8 }}>{label}</span>}
      </>
    );
  }

  function mark(project: TimelineProject, day: number, editable: boolean, label: ReactNode) {
    const target: DateTarget = { kind: 'project', project: project.slug, id: project.slug };
    const key = targetKey(target);
    const movable = editable && !saving.includes(key);
    const dates = { start: null, end: dayIso(day) };
    const at = x(day) + dayWidth / 2;
    return (
      <>
        <button
          type="button"
          className="cb-gantt__mark"
          data-editable={movable || undefined}
          data-selected={selected === key || undefined}
          data-dragging={drag?.key === key || undefined}
          style={{ left: at }}
          aria-label={`${t('planner.timeline.projectTarget')}, ${project.name}: ${formatDate(dates.end)}`}
          title={`${t('planner.timeline.target')}: ${formatDate(dates.end)}`}
          onPointerDown={movable ? (e) => start(e, target, dates, 'move') : undefined}
          onContextMenu={(e) => movable && e.preventDefault()}
          onClick={() => open(target)}
        />
        {label && <span className="cb-gantt__label" style={{ left: at + 12 }}>{label}</span>}
      </>
    );
  }

  const undated = (target: DateTarget, name: string) => (
    <button
      type="button"
      className="cb-gantt__nodates"
      // Where the eye is: by today.
      style={{ left: x(now) + 10 }}
      aria-label={`${name}: ${t('planner.timeline.noDates')}`}
      onClick={() => open(target)}
    >
      {t('planner.timeline.noDates')}
    </button>
  );

  function content(row: Row): ReactNode {
    const slug = row.project.slug;
    if (row.kind === 'task') {
      const target: DateTarget = { kind: 'task', project: slug, id: row.task.id };
      const dates = live(target, taskDates(row.task));
      const span = spanOf(dates);
      if (!span) return undated(target, row.task.title);
      const task = { ...row.task, start_date: dates.start, due_date: dates.end };
      const over = isOverdue(task, today);
      const late = taskLate(task, today);
      return bar({
        target, span, dates, shape: 'task', name: row.task.title, editable: row.task.can_edit,
        color: STATUS_COLOR[row.task.status], late: over,
        label: late ? t('planner.timeline.overdueBy', { count: late }) : over ? t('planner.task.overdue') : row.task.status !== 'done' && dates.end ? short(dates.end) : undefined,
      });
    }
    if (row.kind === 'stage') {
      const target: DateTarget = { kind: 'stage', project: slug, id: row.stage.id };
      const dates = live(target, stageDates(row.stage));
      const stage = { ...row.stage, start_date: dates.start, target_date: dates.end };
      const span = stageSpan(stage);
      if (!span) return undated(target, row.stage.name);
      return bar({
        target, span: { from: span.from, to: span.to }, name: row.stage.name,
        dates: span.own ? dates : { start: dayIso(span.from), end: dayIso(span.to) },
        shape: !span.own ? 'derived' : single ? 'group' : 'task',
        editable: span.own && row.project.can_edit,
        color: STATUS_COLOR[row.stage.state], late: stageLate(stage, today),
        progress: single ? share(row.stage.progress) : undefined,
        label: single ? undefined : t(`planner.status.${row.stage.state}`),
      });
    }
    const target: DateTarget = { kind: 'project', project: slug, id: slug };
    const goal = live(target, { start: null, end: row.project.target_date }).end;
    const project = { ...row.project, target_date: goal };
    if (row.kind === 'target') {
      return goal ? mark(row.project, dayNumber(goal), row.project.can_edit, short(goal)) : undated(target, t('planner.timeline.projectTarget'));
    }
    const span = projectSpan(project);
    if (!span && !goal) return undated(target, row.project.name);
    const late = projectLate(project, today);
    const percent = `${Math.round(share(row.project.progress) * 100)} %`;
    const label = [goal && short(goal), percent, late && t('planner.timeline.late')].filter(Boolean).join(' · ');
    // The words go after whatever ends last, the bar or the mark.
    const markLast = goal !== null && (!span || dayNumber(goal) >= span.to);
    return (
      <>
        {span && bar({
          target, span, shape: 'group', name: row.project.name, editable: false,
          dates: { start: dayIso(span.from), end: dayIso(span.to) },
          color: 'var(--td-accent)', progress: share(row.project.progress), late,
          label: markLast ? undefined : label,
        })}
        {goal && mark(row.project, dayNumber(goal), row.project.can_edit, markLast ? label : undefined)}
      </>
    );
  }

  function name(row: Row): ReactNode {
    if (row.kind === 'target') return <span className="cb-gantt__plain">{t('planner.timeline.projectTarget')}</span>;
    if (row.kind === 'task') {
      return (
        <>
          <span className="cb-gantt__dot" style={{ background: STATUS_COLOR[row.task.status] }} role="img" aria-label={t(`planner.status.${row.task.status}`)} />
          <button type="button" dir="auto" title={row.task.title} onClick={() => onOpen({ kind: 'task', project: row.project.slug, id: row.task.id })}>{row.task.title}</button>
        </>
      );
    }
    const isProject = row.kind === 'project';
    const text = row.kind === 'stage' ? `${row.stage.position + 1} · ${row.stage.name}` : row.project.name;
    const target: DateTarget = row.kind === 'stage' ? { kind: 'stage', project: row.project.slug, id: row.stage.id } : { kind: 'project', project: row.project.slug, id: row.project.slug };
    return (
      <>
        {(isProject || single) && (
          <button type="button" className="cb-gantt__toggle" aria-expanded={row.open} aria-label={t(row.open ? 'planner.timeline.collapse' : 'planner.timeline.expand', { name: text })} onClick={() => onToggle(row.key)}>
            {row.open ? <ChevronDown size={14} aria-hidden /> : <ChevronRight size={14} aria-hidden />}
          </button>
        )}
        <button type="button" dir="auto" title={text} onClick={() => onOpen(target)}>{text}</button>
      </>
    );
  }

  const level = (row: Row) => (row.kind === 'task' || (row.kind === 'stage' && !single) ? 'child' : row.kind === 'target' ? 'plain' : 'group');
  const rowSelected = (row: Row) =>
    selected === (row.kind === 'task' ? `task:${row.task.id}` : row.kind === 'stage' ? `stage:${row.stage.id}` : `project:${row.project.slug}`);

  return (
    <div ref={scroller} className="cb-gantt" dir="ltr" role="region" aria-label={t('planner.timeline.chart')} tabIndex={0} style={{ '--cb-names': `${names}px` } as CSSProperties}>
      <div className="cb-gantt__inner" style={{ width: names + width }}>
        <div className="cb-gantt__head" data-zoom={zoom}>
          <div className="cb-gantt__name">{t(single ? 'planner.timeline.stageTask' : 'planner.timeline.projectStage')}</div>
          <div className="cb-gantt__axis" style={{ width }}>
            {months.map((day, i) => (
              // A month that starts before the axis is named at its start, if there is room for it.
              x(months[i + 1] ?? range.from + range.days) > 100 && <span key={day} className="cb-gantt__month" style={{ left: Math.max(0, x(day)) + 8 }}>{capital(month.format(day * 86_400_000))}</span>
            ))}
            {weeks.map((day) => (
              <span key={day} className="cb-gantt__week" style={{ left: x(day) + 8 }}>{tick.format(day * 86_400_000).replace('.', '')}</span>
            ))}
            <span className="cb-gantt__flag" style={{ left: x(now) + dayWidth / 2 }}>{t('planner.timeline.today')}</span>
          </div>
        </div>
        <div className="cb-gantt__body">
          <div className="cb-gantt__grid" aria-hidden>
            {(zoom === 'weeks' ? weeks : months).filter((day) => day >= range.from).map((day) => (
              <i key={day} style={{ left: x(day) }} />
            ))}
            <i data-today style={{ left: x(now) + dayWidth / 2 }} />
          </div>
          {rows.map((row) => (
            <div key={row.key} className="cb-gantt__row" data-level={level(row)} data-selected={rowSelected(row) || undefined}>
              <div className="cb-gantt__name">{name(row)}</div>
              <div className="cb-gantt__track" style={{ width }}>{content(row)}</div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
