import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { MODULES, RESTRICTION_KEY, type ModuleId } from '../lib/admin';
import type { ScopeValue } from '../lib/adminForms';
import { listCategories as listDocCategories } from '../lib/documents';
import { listFlowCategories } from '../lib/flows';
import { listContexts } from '../lib/memories';
import { listProjects } from '../lib/planner';
import { Picker, Switch } from './adminUi';

type Option = { slug: string; name: string };

function useOptions(): Record<ModuleId, Option[] | null> {
  const [opts, setOpts] = useState<Record<ModuleId, Option[] | null>>({ memory: null, docs: null, flows: null, planner: null, calendar: null });
  useEffect(() => {
    const set = (m: ModuleId) => (o: Option[]) => setOpts((p) => ({ ...p, [m]: o }));
    listContexts().then(set('memory'), () => set('memory')([]));
    listDocCategories().then(set('docs'), () => set('docs')([]));
    listFlowCategories().then(set('flows'), () => set('flows')([]));
    listProjects().then(set('planner'), () => set('planner')([]));
  }, []);
  return opts;
}

/**
 * Which modules are enabled and, for each, whether everything in it is reachable or only some
 * contexts/categories/projects. Used for a group's scopes and when creating a token.
 */
export function ScopeEditor({ value, onChange, disabled }: { value: ScopeValue; onChange: (v: ScopeValue) => void; disabled?: boolean }) {
  const { t } = useTranslation();
  const options = useOptions();
  const toggleModule = (m: ModuleId) => {
    const on = value.modules.includes(m);
    onChange({ ...value, modules: on ? value.modules.filter((x) => x !== m) : [...value.modules, m] });
  };
  const setRestriction = (m: ModuleId, list: string[] | null) => onChange({ ...value, restrictions: { ...value.restrictions, [m]: list } });

  return (
    <div className="cb-scopes">
      {MODULES.map((m) => {
        const on = value.modules.includes(m);
        const list = value.restrictions[m];
        const opt = options[m];
        const name = t(`admin.modules.${m}`);
        return (
          <div key={m} className="cb-scope">
            <div className="cb-scope__head">
              <Switch checked={on} disabled={disabled} label={name} onChange={() => toggleModule(m)} />
              <b>{name}</b>
              {on && RESTRICTION_KEY[m] && (
                <div className="cb-seg" role="group" aria-label={name}>
                  <button type="button" aria-pressed={!list} disabled={disabled} title={t(`admin.scope.all.${m}`)} onClick={() => setRestriction(m, null)}>
                    {t('admin.scope.everything')}
                  </button>
                  <button type="button" aria-pressed={!!list} disabled={disabled} title={t(`admin.scope.only.${m}`)} onClick={() => setRestriction(m, list ?? [])}>
                    {t('admin.scope.some')}
                  </button>
                </div>
              )}
            </div>
            {on && list && (
              <>
                {opt === null && <p className="cb-muted">…</p>}
                {opt !== null && opt.length + list.length === 0 && <p className="cb-muted">{t('admin.scope.none')}</p>}
                {/* What is granted but not listed here (a hidden category) shows by its identifier. */}
                <Picker
                  chosen={list}
                  options={(opt ?? []).map((o) => ({ value: o.slug, label: o.name }))}
                  add={t(`admin.scope.pick.${m}`)}
                  removeLabel={(label) => t('admin.scope.remove', { name: label })}
                  disabled={disabled}
                  onChange={(next) => setRestriction(m, next)}
                />
              </>
            )}
          </div>
        );
      })}
    </div>
  );
}
