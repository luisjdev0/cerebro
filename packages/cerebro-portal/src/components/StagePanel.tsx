// The side panel of a stage: add one, or change its name and dates.
import { useState, type FormEvent } from 'react';
import { useTranslation } from 'react-i18next';
import { Button } from 'tabdeck-ui';
import { dropDraft } from '../lib/drafts';
import { addStage, updateStage, type Stage } from '../lib/planner';
import { DateField } from './DateField';
import { useDraft } from './parts';
import { usePlannerError } from './plannerUi';
import { PanelFrame } from './SplitView';

export const stageDraftKey = (project: string, id: string | null) => (id === null ? `stage-new:${project}` : `stage-edit:${id}`);

export function StagePanel({ project, stage, readOnly, onClose, onCancel, onSaved }: {
  project: string;
  /** `null` to add one. */
  stage: Stage | null;
  /** A stage the session may read but not change. */
  readOnly?: boolean;
  onClose: () => void;
  onCancel: () => void;
  onSaved: () => void;
}) {
  const { t } = useTranslation();
  const errMsg = usePlannerError();
  const draftKey = stageDraftKey(project, stage?.id ?? null);
  const initial = { name: stage?.name ?? '', start: stage?.start_date ?? '', target: stage?.target_date ?? '' };
  const [form, update] = useDraft(draftKey, initial);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();
  const backwards = !!form.start && !!form.target && form.start > form.target;
  const unchanged = stage !== null && form.name === initial.name && form.start === initial.start && form.target === initial.target;
  const canSave = !readOnly && !busy && !backwards && !unchanged && !!form.name.trim();

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (!canSave) return;
    setBusy(true);
    setError(undefined);
    const body = { name: form.name.trim(), start_date: form.start || null, target_date: form.target || null };
    try {
      await (stage ? updateStage(project, stage.id, body) : addStage(project, body));
      dropDraft(draftKey);
      onSaved();
    } catch (failure) {
      setError(errMsg(failure));
    } finally {
      setBusy(false);
    }
  };

  return (
    <PanelFrame
      title={stage ? t('planner.stage.editTitle') : t('planner.stage.newTitle')}
      onClose={onClose}
      footer={
        readOnly ? undefined : <>
          <Button variant="secondary" disabled={busy} onClick={onCancel}>{t('memory.actions.cancel')}</Button>
          <Button variant="primary" type="submit" form="stage-form" disabled={!canSave}>
            {busy ? t('memory.actions.saving') : stage ? t('memory.actions.save') : t('memory.actions.create')}
          </Button>
        </>
      }
    >
      <form id="stage-form" className="cb-form" onSubmit={(e) => void submit(e)}>
        <label className="cb-field">
          <span>{t('planner.stage.name')}</span>
          <input data-autofocus={stage ? undefined : true} required maxLength={200} readOnly={readOnly} className="cb-input" value={form.name} onChange={(e) => update({ name: e.target.value })} />
        </label>
        <DateField label={t('planner.stage.start')} value={form.start} disabled={readOnly} onChange={(start) => update({ start })} />
        <DateField label={t('planner.stage.target')} value={form.target} disabled={readOnly} onChange={(target) => update({ target })} />
        {backwards && <p role="alert" className="cb-error">{t('planner.errors.dates')}</p>}
      </form>
      {error && <p role="alert" className="cb-error">{error}</p>}
    </PanelFrame>
  );
}
