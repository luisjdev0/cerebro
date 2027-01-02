import { useCallback, useState, type ReactNode } from 'react';
import { closestCenter, DndContext, KeyboardSensor, PointerSensor, useSensor, useSensors, type DragEndEvent } from '@dnd-kit/core';
import { arrayMove, SortableContext, sortableKeyboardCoordinates, useSortable, verticalListSortingStrategy } from '@dnd-kit/sortable';
import { CSS } from '@dnd-kit/utilities';
import { GripHorizontal } from 'lucide-react';
import { useTranslation } from 'react-i18next';

/** Order saved in this browser, per user. Unknown ids are dropped and new ones appended,
 *  so a stale or edited value can never hide a block. */
export function loadOrder(storageKey: string, defaults: string[]): string[] {
  try {
    const saved = JSON.parse(localStorage.getItem(storageKey) ?? 'null');
    if (Array.isArray(saved)) {
      const known = saved.filter((id): id is string => typeof id === 'string' && defaults.includes(id));
      return [...new Set(known), ...defaults.filter((id) => !known.includes(id))];
    }
  } catch {
    /* storage unavailable or corrupt: fall back to the default order */
  }
  return defaults;
}

function Block({ id, reordering, children }: { id: string; reordering: boolean; children: ReactNode }) {
  const { t } = useTranslation();
  const { attributes, listeners, setNodeRef, setActivatorNodeRef, transform, transition, isDragging } = useSortable({ id, disabled: !reordering });
  return (
    <div
      ref={setNodeRef}
      style={{ transform: CSS.Transform.toString(transform), transition }}
      className={`relative ${reordering ? 'rounded-xl outline-1 outline-offset-4 outline-[var(--td-field-border)] outline-dashed' : ''} ${isDragging ? 'z-10 opacity-80 shadow-xl' : ''}`}
    >
      {reordering && (
        <button
          type="button"
          ref={setActivatorNodeRef}
          aria-label={t('dashboard.dragBlock')}
          title={t('dashboard.dragBlock')}
          className="absolute -top-3 left-1/2 z-20 flex -translate-x-1/2 cursor-grab touch-none items-center rounded-full border bg-background px-3 py-0.5 text-muted-foreground shadow-sm focus-visible:outline-2 focus-visible:outline-brand-soft active:cursor-grabbing"
          {...attributes}
          {...listeners}
        >
          <GripHorizontal className="size-4" />
        </button>
      )}
      {children}
    </div>
  );
}

/** The order of the blocks and how to change it; saved in this browser. */
export function useBlockOrder(storageKey: string, defaults: string[]) {
  const [order, setOrder] = useState(() => loadOrder(storageKey, defaults));
  const save = useCallback(
    (next: string[]) => {
      setOrder(next);
      try {
        localStorage.setItem(storageKey, JSON.stringify(next));
      } catch {
        /* storage unavailable: the order just won't survive a reload */
      }
    },
    [storageKey],
  );
  return [order, save] as const;
}

type Props = {
  order: string[];
  onReorder: (order: string[]) => void;
  /** Whether the drag handles are shown. */
  reordering: boolean;
  blocks: Record<string, ReactNode>;
};

/** Vertical list of dashboard blocks that, in reorder mode, can be moved by drag and drop (pointer
 *  or keyboard) through the handle of each block. */
export function SortableBlocks({ order, onReorder, reordering, blocks }: Props) {
  const sensors = useSensors(
    useSensor(PointerSensor, { activationConstraint: { distance: 6 } }),
    useSensor(KeyboardSensor, { coordinateGetter: sortableKeyboardCoordinates }),
  );
  const visible = order.filter((id) => blocks[id]);
  const onDragEnd = (e: DragEndEvent) => {
    const { active, over } = e;
    if (!over || active.id === over.id) return;
    const from = order.indexOf(String(active.id));
    const to = order.indexOf(String(over.id));
    if (from >= 0 && to >= 0) onReorder(arrayMove(order, from, to));
  };

  return (
    <DndContext sensors={sensors} collisionDetection={closestCenter} onDragEnd={onDragEnd}>
      <SortableContext items={visible} strategy={verticalListSortingStrategy}>
        <div className={reordering ? 'space-y-7' : 'space-y-3.5'}>
          {visible.map((id) => (
            <Block key={id} id={id} reordering={reordering}>
              {blocks[id]}
            </Block>
          ))}
        </div>
      </SortableContext>
    </DndContext>
  );
}
