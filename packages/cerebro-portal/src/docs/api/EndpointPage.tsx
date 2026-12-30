// One endpoint in its tab. While it is the active one, "Try it" takes the shell's side panel.
import { CodeBlock } from '../../components/CodeBlock';
import { useState } from 'react';
import { createPortal } from 'react-dom';
import { useTranslation } from 'react-i18next';
import ReactMarkdown from 'react-markdown';
import { SegmentedControl } from 'tabdeck-ui/charts';
import { CopyButton } from '../../components/MarkdownView';
import { useLocale } from '../../lib/i18n';
import type { Endpoint, Row, ServiceId, TypeInfo } from './model';
import { loadSpec, useApi } from './store';
import { TryPanel, useTryState } from './TryPanel';

/** A description, with its `code`. */
const Text = ({ children }: { children: string }) => (
  <ReactMarkdown allowedElements={['code', 'em', 'strong']} unwrapDisallowed>
    {children}
  </ReactMarkdown>
);

export function useTypeLabel() {
  const { t } = useTranslation();
  const label = (type: TypeInfo): string => {
    if (type.kind === 'choice') return type.choices!.join(' · ');
    if (type.kind === 'list') return t('site.api.types.list', { of: label(type.of!) });
    const range =
      type.min !== undefined && type.max !== undefined
        ? ` ${t('site.api.types.range', { min: type.min, max: type.max })}`
        : type.min !== undefined
          ? ` ${t('site.api.types.min', { min: type.min })}`
          : '';
    return t(`site.api.types.${type.kind}`) + range;
  };
  return label;
}

function FieldTable({ title, column, rows }: { title: string; column: string; rows: Row[] }) {
  const { t } = useTranslation();
  const label = useTypeLabel();
  const defaults = rows.some((row) => row.fallback !== undefined);
  return (
    <section>
      <h2>{title}</h2>
      <div className="cb-apitable">
        <table>
          <thead>
            <tr>
              <th>{column}</th>
              <th>{t('site.api.type')}</th>
              <th>{t('site.api.required')}</th>
              {defaults && <th>{t('site.api.default')}</th>}
              <th>{t('site.api.description')}</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.name}>
                <td>
                  <code style={{ paddingInlineStart: row.depth * 14 }}>{row.name}</code>
                </td>
                <td data-label={t('site.api.type')}>{label(row.type)}</td>
                <td data-label={t('site.api.required')}>{t(row.required ? 'site.api.yes' : 'site.api.no')}</td>
                {defaults && <td data-label={t('site.api.default')}>{row.fallback !== undefined && <code>{row.fallback}</code>}</td>}
                <td>
                  <Text>{row.description}</Text>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

function Responses({ endpoint }: { endpoint: Endpoint }) {
  const { t } = useTranslation();
  const [chosen, setChosen] = useState<number>();
  const response = endpoint.responses.find((r) => r.status === chosen) ?? endpoint.responses[0];
  if (!response) return null;
  const json = response.example === undefined ? undefined : JSON.stringify(response.example, null, 2);
  return (
    <section>
      <h2>{t('site.api.responses')}</h2>
      <SegmentedControl
        label={t('site.api.status')}
        value={String(response.status)}
        onChange={(value) => setChosen(Number(value))}
        options={endpoint.responses.map((r) => ({ value: String(r.status), label: r.status < 300 ? `${r.status} ${t(`site.api.ok.${r.status}`, { defaultValue: 'OK' })}` : String(r.status) }))}
      />
      {response.status >= 300 && <p className="cb-apinote">{t(`site.api.errors.${response.status}`, { defaultValue: '' })}</p>}
      {response.download ? (
        <p className="cb-apinote">{t('site.api.download')}</p>
      ) : json === undefined ? (
        <p className="cb-apinote">{t('site.api.undescribed')}</p>
      ) : (
        <CodeBlock code={json} lang="json" />
      )}
    </section>
  );
}

function Loaded({ endpoint, active, side }: { endpoint: Endpoint; active: boolean; side: HTMLElement | null }) {
  const { t } = useTranslation();
  const state = useTryState(endpoint);
  const where = (place: 'path' | 'query' | 'header') => endpoint.parameters.filter((p) => p.in === place);
  return (
    <>
      <header className="cb-apihead">
        <h1>{endpoint.summary}</h1>
        <p className="cb-apiurl">
          <span className={`cb-method cb-method--${endpoint.method.toLowerCase()}`}>{endpoint.method}</span>
          <code>{endpoint.url}</code>
          <CopyButton text={endpoint.url} label={t('site.api.copyPath')} />
        </p>
        <div className="cb-apidesc">
          <Text>{endpoint.description}</Text>
        </div>
        <p className="cb-apinote">{t(endpoint.auth ? 'site.api.needsToken' : 'site.api.noToken')}</p>
      </header>
      {(['path', 'query', 'header'] as const).map((place) =>
        where(place).length ? <FieldTable key={place} title={t(`site.api.params.${place}`)} column={t('site.api.parameter')} rows={where(place)} /> : null,
      )}
      {endpoint.body && <FieldTable title={t('site.api.body')} column={t('site.api.field')} rows={endpoint.body.fields} />}
      <Responses endpoint={endpoint} />
      {active && side && createPortal(<TryPanel endpoint={endpoint} state={state} />, side)}
    </>
  );
}

export function EndpointPage({ id, active, side }: { id: string; active: boolean; side: HTMLElement | null }) {
  const { t } = useTranslation();
  const { lang } = useLocale();
  const { services, byId } = useApi(lang);
  const endpoint = byId.get(id);
  const serviceId = id.split('/')[1] as ServiceId;
  const service = services.find((s) => s.id === serviceId);
  return (
    <div className="cb-docpage">
      <article className="cb-docpage__column cb-api">
        {endpoint ? (
          <Loaded key={endpoint.id} endpoint={endpoint} active={active} side={side} />
        ) : service?.status === 'error' ? (
          <div role="alert" className="cb-note">
            <p>
              {t('site.api.down', { service: t(`site.api.service.${serviceId}`) })} ({service.reason})
            </p>
            <button type="button" className="cb-apibutton" onClick={() => void loadSpec(serviceId)}>
              {t('site.api.retry')}
            </button>
          </div>
        ) : service?.status === 'ready' ? (
          <p role="alert" className="cb-note">{t('site.api.unknown')}</p>
        ) : (
          <p className="cb-apinote">{t('site.api.loading')}</p>
        )}
      </article>
    </div>
  );
}
