// The tasks as a table, for one project and for "My tasks": rows that move and change status in place.
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Select } from 'tabdeck-ui';
import { Table, type TableColumn, type TableSort } from 'tabdeck-ui/data';
import { useLocale } from '../lib/i18n';
import { isOverdue, shortDay, STATUSES, taskWhen, today, type Status, type TaskSummary } from '../lib/planner';
import { useColumnLayout } from './useColumnLayout';

type Key = 'title' | 'status' | 'group' | 'start' | 'due';

export function TaskTable({ tasks, total, group, groupLabel, selected, onSelect, onReorder, onStatus }: {
  tasks: TaskSummary[];
  /** How many there are: the list asks for the first ones only. */
  total: number;
  /** The column after the status: the stage inside a project, the project across them. */
  group: (task: TaskSummary) => string;
  groupLabel: string;
  selected: string | null;
  onSelect: (task: TaskSummary) => void;
  /** Left out when nothing can change (an archived project). */
  onReorder?: (id: string, beforeId: string | null) => void;
  onStatus?: (task: TaskSummary, status: Status) => void;
}) {
  const { t } = useTranslation();
  const { lang } = useLocale();
  const day = today();
  // No sort is the list's own order, the only one rows can be moved in.
  const [sort, setSort] = useState<TableSort | null>(null);
  const layout = useColumnLayout('cerebro.planner.taskColumns');
  const date = (iso: string | null) => (iso ? shortDay(iso, lang, day) : '—');

  const value: Record<Key, (task: TaskSummary) => string | number> = {
    title: (task) => task.title.toLocaleLowerCase(lang),
    status: (task) => STATUSES.indexOf(task.status),
    group: (task) => group(task).toLocaleLowerCase(lang),
    start: (task) => taskWhen(task, 'start').date || '9999',
    due: (task) => {
      const { date: on, time } = taskWhen(task, 'due');
      return on ? `${on} ${time || '99'}` : '9999';
    },
  };
  const shown = !sort
    ? tasks
    : [...tasks].sort((a, b) => {
        const [x, y] = [value[sort.key as Key](a), value[sort.key as Key](b)];
        return (x < y ? -1 : x > y ? 1 : 0) * (sort.direction === 'ascending' ? 1 : -1);
      });

  const columns: TableColumn<TaskSummary>[] = [
    { key: 'title', header: t('planner.task.title'), flexible: true, sortable: true, card: 'title', render: (task) => task.title },
    {
      key: 'status',
      header: t('planner.task.status'),
      sortable: true,
      width: 170,
      render: (task) =>
        onStatus ? (
          <Select
            className="cb-rowselect"
            label={t('planner.task.statusOf', { name: task.title })}
            hideLabel
            placeholder={false}
            value={task.status}
            data-status={task.status}
            options={STATUSES.map((status) => ({ value: status, label: t(`planner.status.${status}`) }))}
            onChange={(event) => onStatus(task, event.target.value as Status)}
          />
        ) : (
          t(`planner.status.${task.status}`)
        ),
    },
    { key: 'group', header: groupLabel, sortable: true, render: group },
    { key: 'start', header: t('planner.task.start'), sortable: true, render: (task) => date(taskWhen(task, 'start').date || null) },
    {
      key: 'due',
      header: t('planner.task.due'),
      sortable: true,
      render: (task) => {
        const due = taskWhen(task, 'due');
        return (
          <span className={isOverdue(task, day) ? 'cb-task__alert' : undefined}>
            {date(due.date || null)}
            {due.time && ` ${due.time}`}
          </span>
        );
      },
    },
  ];

  return (
    <>
      <div className="cb-tablebar">
        {total > tasks.length && <span className="cb-muted">{t('planner.task.shownOf', { shown: tasks.length, total })}</span>}
        {sort && onReorder && (
          <button type="button" className="cb-link" onClick={() => setSort(null)}>
            {t('planner.task.ownOrder')}
          </button>
        )}
        {layout.resetButton}
      </div>
      <Table
        className="cb-table"
        label={t('planner.task.list')}
        rows={shown}
        getRowKey={(task) => task.id}
        rowLabel={(task) => task.title}
        selectedKey={selected}
        onRowSelect={onSelect}
        onRowReorder={onReorder && !sort ? onReorder : undefined}
        empty={t('planner.task.none')}
        sort={sort}
        // A third click on a column goes back to the list's own order.
        onSortChange={(next) => setSort(sort?.key === next.key && sort.direction === 'descending' ? null : next)}
        columns={columns}
        {...layout.tableProps(columns.map((column) => column.key))}
      />
    </>
  );
}
