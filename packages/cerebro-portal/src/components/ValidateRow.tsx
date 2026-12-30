import { useEffect, useState } from 'react';
import { CheckCircle2 } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { validateFlow } from '../lib/flows';

/** Validate button and what it says, shared by the create and edit forms of a flow. */
export function ValidateRow({ yaml }: { yaml: string }) {
  const { t } = useTranslation();
  const [state, setState] = useState<{ ok: boolean; message: string } | null>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => setState(null), [yaml]);
  return (
    <div className="cb-validate">
      <button
        type="button"
        className="cb-outline"
        disabled={busy || !yaml.trim()}
        onClick={async () => {
          setBusy(true);
          try {
            await validateFlow(yaml);
            setState({ ok: true, message: t('flows.form.valid') });
          } catch (e) {
            setState({ ok: false, message: e instanceof Error ? e.message : t('memory.errors.generic') });
          } finally {
            setBusy(false);
          }
        }}
      >
        <CheckCircle2 size={15} aria-hidden /> {t('flows.form.validate')}
      </button>
      {state && (
        <p role={state.ok ? 'status' : 'alert'} className={state.ok ? 'cb-muted' : 'cb-error'}>
          {state.message}
        </p>
      )}
    </div>
  );
}
