import { useState } from 'react';
import { Download } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { Button } from 'tabdeck-ui';
import { useAdminError } from '../components/adminUi';
import { Facts } from '../components/parts';
import { SplitView } from '../components/SplitView';
import { downloadBackup } from '../lib/backup';
import { useIntent } from '../lib/intents';

export function Backup() {
  const { t } = useTranslation();
  const errMsg = useAdminError();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();
  const [done, setDone] = useState<{ filename: string; bytes: number }>();

  const run = async () => {
    setBusy(true);
    setError(undefined);
    setDone(undefined);
    try {
      setDone(await downloadBackup());
    } catch (e) {
      setError(errMsg(e));
    } finally {
      setBusy(false);
    }
  };
  useIntent('backup', () => void (busy || run()));

  return (
    <SplitView panel={null} onClose={() => {}}>
      <header className="cb-head">
        <div>
          <h1 tabIndex={-1}>{t('nav.backup')}</h1>
          <p>{t('admin.backup.description')}</p>
        </div>
      </header>
      <div className="cb-backup">
        <p>{t('admin.backup.what')}</p>
        <Facts
          rows={[
            [t('admin.backup.format'), 'SQL (.sql)'],
            [t('admin.backup.who'), t('admin.backup.admins')],
            [t('admin.backup.restore'), t('admin.backup.restoreHow')],
            [t('admin.backup.large'), <code>cerebro backup</code>],
          ]}
        />
        <p className="cb-warn">{t('admin.backup.sensitive')}</p>
        <Button variant="primary" className="cb-start" disabled={busy} onClick={() => void run()}>
          <Download size={15} aria-hidden /> {busy ? t('admin.backup.running') : t('admin.backup.download')}
        </Button>
        {error && <p role="alert" className="cb-error">{error}</p>}
        {done && <p role="status">{t('admin.backup.done', { filename: done.filename, size: (done.bytes / 1024 / 1024).toFixed(2) })}</p>}
      </div>
    </SplitView>
  );
}
