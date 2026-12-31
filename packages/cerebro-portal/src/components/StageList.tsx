// The stages of a project, in order: progress, derived state and target date, each expandable to
// its tasks and reordered from its handle or its menu.
import { ArrowDown, ArrowUp, ChevronDown, ChevronRight, Pencil, Trash2 } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { SortableList } from 'tabdeck-ui/board';
import { useLocale } from '../lib/i18n';
import { isOverdue, share, shortDay, type StageWithTasks, type TaskSummary } from '../lib/planner';
import { Menu } from './Menu';
import { Bar } from './parts';
import { StatusPill } from './plannerUi';

export function StageList({ stages, expanded, selected, readOnly, onToggle, onTask, onReorder, onEdit, onDelete }: {
  stages: StageWithTasks[];
  expanded: string[];
  /** The task that is open. */
  selected: string | null;
  readOnly: boolean;
  onToggle: (id: string) => void;
  onTask: (task: TaskSummary) => void;
  onReorder: (id: string, position: number) => void;
  onEdit: (stage: StageWithTasks) => void;
  onDelete: (stage: StageWithTasks) => void;
}) {
  const { t } = useTranslation();
  const { lang } = useLocale();
  return (
    <SortableList<StageWithTasks>
      label={t('planner.stages')}
      className="cb-stages"
      items={stages}
      itemKey={(stage) => stage.id}
      itemLabel={(stage) => stage.name}
      onReorder={readOnly ? undefined : onReorder}
      renderItem={(stage, handle) => {
        const index = stages.indexOf(stage);
        const isOpen = expanded.includes(stage.id);
        return (
          <section className="cb-stage">
            <div className="cb-stage__head">
              {handle}
              <h2>
                <button type="button" aria-expanded={isOpen} onClick={() => onToggle(stage.id)}>
                  {isOpen ? <ChevronDown size={15} aria-hidden /> : <ChevronRight size={15} className="rtl:-scale-x-100" aria-hidden />}
                  <span>{`${index + 1} · ${stage.name}`}</span>
                </button>
              </h2>
              <Bar value={share(stage.progress)} className="cb-stage__bar" />
              <span className="cb-stage__count">{t('planner.stage.done', { done: stage.progress.done, total: stage.progress.total })}</span>
              <span className="cb-stage__state"><StatusPill status={stage.state} /></span>
              <span className="cb-stage__date">{stage.target_date ? shortDay(stage.target_date, lang) : ''}</span>
              <span className="cb-stage__menu">
                {!readOnly && (
                  <Menu
                    label={t('planner.stage.menu', { name: stage.name })}
                    items={[
                      { id: 'edit', label: t('planner.stage.edit'), icon: <Pencil size={14} aria-hidden />, run: () => onEdit(stage) },
                      { id: 'up', label: t('planner.stage.up'), icon: <ArrowUp size={14} aria-hidden />, disabled: index === 0, run: () => onReorder(stage.id, index - 1) },
                      { id: 'down', label: t('planner.stage.down'), icon: <ArrowDown size={14} aria-hidden />, disabled: index === stages.length - 1, run: () => onReorder(stage.id, index + 1) },
                      { id: 'delete', label: t('planner.stage.delete'), icon: <Trash2 size={14} aria-hidden />, danger: true, run: () => onDelete(stage) },
                    ]}
                  />
                )}
              </span>
            </div>
            {isOpen && (
              <ul className="cb-stage__tasks">
                {stage.tasks.length === 0 && <li className="cb-muted">{t('planner.stage.noTasks')}</li>}
                {stage.tasks.map((task) => (
                  <li key={task.id}>
                    <button type="button" aria-current={selected === task.id || undefined} onClick={() => onTask(task)}>
                      <span className="cb-stage__title">{task.title}</span>
                      <StatusPill status={task.status} />
                      <span className="cb-stage__due" data-late={isOverdue(task) || undefined}>{task.due_date ? shortDay(task.due_date, lang) : ''}</span>
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </section>
        );
      }}
    />
  );
}
