// The Home tab of the site: every page there is, by section.
import { useTranslation } from 'react-i18next';
import { useNavigate } from 'react-router-dom';
import { Credits } from '../components/Credits';
import { useLocale } from '../lib/i18n';
import { useContent } from './content';
import { pageUrl, SECTIONS } from './manifest';

export function DocsHome({ missing }: { missing: boolean }) {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const { lang } = useLocale();
  const { titles } = useContent(lang);
  return (
    <div className="cb-docpage__column">
      {missing && <p role="alert" className="cb-note">{t('site.missing')}</p>}
      <header className="cb-dochome__head">
        <h1>{t('site.title')}</h1>
        <p>{t('site.intro')}</p>
      </header>
      {SECTIONS.filter((section) => section.groups.length).map((section) => (
        <section key={section.id} className="cb-dochome__section">
          <h2>{t(`site.section.${section.id}`)}</h2>
          <div className="cb-dochome__groups">
            {section.groups.map((group) => (
              <div key={group.id ?? section.id}>
                {group.id && <h3>{t(`site.group.${group.id}`)}</h3>}
                <ul>
                  {group.slugs.map((slug) => {
                    const id = `${section.id}/${slug}`;
                    return (
                      <li key={slug}>
                        <a
                          href={pageUrl(id)}
                          onClick={(e) => {
                            if (e.button !== 0 || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return;
                            e.preventDefault();
                            navigate(pageUrl(id));
                          }}
                        >
                          {titles[id]}
                        </a>
                      </li>
                    );
                  })}
                </ul>
              </div>
            ))}
          </div>
        </section>
      ))}
      <Credits className="cb-credits" />
    </div>
  );
}
