import { useState, type FormEvent } from 'react';
import { Plus } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { Button } from 'tabdeck-ui';
import { dropDraft } from '../lib/drafts';
import { createFlow, type Flow, type FlowCategory } from '../lib/flows';
import { useErrorMessage } from './formUi';
import { useDraft } from './parts';
import { PanelFrame } from './SplitView';
import { ValidateRow } from './ValidateRow';
import { YamlFileDrop } from './YamlFileDrop';

export const NEW_FLOW = 'flow-new';
/** `yaml: null` while the starter template is untouched: it follows the category picked. */
export const emptyFlow = { category: '', yaml: null as string | null };
const NEW_CATEGORY = '__new__';

const template = (category: string) => `metadata:
  name: My flow
  category: ${category || 'category'}
  description: What this flow is for
entry: first
procedure:
  - id: first
    type: task
    description: Do the first thing
    next: review
  - id: review
    type: task
    description: Wait for a person to check the result
    checkpoint:
      required: true
      prompt: Is the result correct?
      on_reject: first
    next: done
  - id: done
    type: task
    terminal: true
`;

/** Side panel to define a new flow from its YAML. */
export function NewFlowPanel({ categories, defaultCategory, onClose, onCancel, onCreated, onNewCategory }: {
  categories: FlowCategory[];
  defaultCategory?: string;
  onClose: () => void;
  onCancel: () => void;
  onCreated: (f: Flow) => void;
  onNewCategory: () => void;
}) {
  const { t } = useTranslation();
  const errMsg = useErrorMessage();
  const [form, update] = useDraft(NEW_FLOW, emptyFlow);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();
  const known = (slug?: string) => categories.find((c) => c.slug === slug)?.slug;
  const category = known(form.category) ?? known(defaultCategory) ?? categories[0]?.slug ?? '';
  const yaml = form.yaml ?? template(category);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(undefined);
    try {
      const flow = await createFlow(category, yaml);
      dropDraft(NEW_FLOW);
      onCreated(flow);
    } catch (err) {
      setError(errMsg(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <PanelFrame
      title={t('flows.form.newTitle')}
      onClose={onClose}
      footer={
        <>
          <Button variant="secondary" disabled={busy} onClick={onCancel}>{t('docs.actions.cancel')}</Button>
          <Button variant="primary" type="submit" form="new-flow-form" disabled={busy || !category || !yaml.trim()}>
            {busy ? t('docs.actions.creating') : t('docs.actions.create')}
          </Button>
        </>
      }
    >
      <p className="cb-muted">{t('flows.form.newDesc')}</p>
      <form id="new-flow-form" className="cb-form" onSubmit={submit}>
        {categories.length === 0 ? (
          <div className="cb-field">
            <p className="cb-muted">{t('flows.form.noCategories')}</p>
            <button type="button" className="cb-outline cb-start" onClick={onNewCategory}>
              <Plus size={15} aria-hidden /> {t('docs.actions.newCategory')}
            </button>
          </div>
        ) : (
          <label className="cb-field">
            <span>{t('docs.form.category')}</span>
            <select className="cb-input" value={category} onChange={(e) => (e.target.value === NEW_CATEGORY ? onNewCategory() : update({ category: e.target.value }))}>
              {categories.map((c) => (
                <option key={c.slug} value={c.slug}>{c.name} ({c.code})</option>
              ))}
              <option value={NEW_CATEGORY}>+ {t('docs.actions.newCategory')}…</option>
            </select>
          </label>
        )}
        <YamlFileDrop disabled={busy} onText={(text) => update({ yaml: text })} />
        <label className="cb-field">
          <span>{t('flows.form.yaml')}</span>
          <textarea data-autofocus required rows={20} spellCheck={false} className="cb-input cb-yamlbox" value={yaml} onChange={(e) => update({ yaml: e.target.value })} />
          <small>{t('flows.form.yamlHint')}</small>
        </label>
        <ValidateRow yaml={yaml} />
        {error && <p role="alert" className="cb-error">{error}</p>}
      </form>
    </PanelFrame>
  );
}
