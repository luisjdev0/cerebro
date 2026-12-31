// The four columns, for one project's board and for "My tasks".
import { Plus } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { Board } from 'tabdeck-ui/board';
import { useLocale } from '../lib/i18n';
import { isOverdue, shortDay, STATUSES, today, type Column, type Status, type TaskSummary } from '../lib/planner';
import { STATUS_COLOR } from './plannerUi';

export function TaskBoard({ columns, tag, selected, ordered, onSelect, onMove, onAdd }: {
  columns: Column[];
  /** What the card's tag says: its stage on a project's board, its project across them. */
  tag: (task: TaskSummary) => string;
  selected: string | null;
  /** The order inside a column is the user's only on a project's board. */
  ordered: boolean;
  onSelect: (task: TaskSummary) => void;
  /** Left out when nothing can be moved (an archived project). */
  onMove?: (task: TaskSummary, status: Status, beforeId: string | null) => void;
  onAdd?: (status: Status) => void;
}) {
  const { t } = useTranslation();
  const { lang } = useLocale();
  const day = today();
  return (
    <Board<TaskSummary>
      label={t('planner.board')}
      className="cb-board"
      ordered={ordered}
      columns={STATUSES.map((status) => {
        const column = columns.find((c) => c.status === status);
        return { id: status, title: t(`planner.status.${status}`), color: STATUS_COLOR[status], items: column?.tasks ?? [], count: column?.total ?? 0 };
      })}
      itemKey={(task) => task.id}
      itemLabel={(task) => task.title}
      selectedKey={selected}
      onSelect={onSelect}
      onMove={onMove && ((task, status, before) => onMove(task, status as Status, before))}
      columnAction={
        onAdd &&
        ((column) => (
          <button type="button" className="cb-icon" aria-label={t('planner.task.addTo', { name: column.title })} title={t('planner.task.new')} onClick={() => onAdd(column.id as Status)}>
            <Plus size={16} aria-hidden />
          </button>
        ))
      }
      renderItem={(task) => {
        const late = isOverdue(task, day);
        return (
          <span className="cb-task">
            <b>{task.title}</b>
            {late && <span className="cb-task__alert">{t('planner.task.overdue')}</span>}
            {task.blocked_reason && <span className="cb-task__alert">{task.blocked_reason}</span>}
            <span className="cb-task__foot">
              <span className="cb-badge">{tag(task)}</span>
              {task.due_date && <span>{shortDay(task.due_date, lang, day)}</span>}
            </span>
          </span>
        );
      }}
    />
  );
}
