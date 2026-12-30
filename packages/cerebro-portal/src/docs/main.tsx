// Entry of the documentation site (docs.html, served at /docs).
import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { BrowserRouter } from 'react-router-dom';
import '@fontsource/ibm-plex-sans/400.css';
import '@fontsource/ibm-plex-sans/500.css';
import '@fontsource/ibm-plex-sans/600.css';
import '@fontsource/ibm-plex-sans/700.css';
import '@fontsource/ibm-plex-mono/400.css';
import '@fontsource/ibm-plex-mono/600.css';
import '../index.css';
import 'tabdeck-ui/styles.css';
import 'tabdeck-ui/charts.css';
import '../screens.css';
import './docs.css';
import '../lib/i18n';
import { getLang, startPreferences } from '../lib/preferences';
import { loadContent } from './content';
import { DocsApp } from './DocsApp';

startPreferences();

const render = () =>
  createRoot(document.getElementById('root')!).render(
    <StrictMode>
      {/* Without transitions a navigation renders together with the shell state that caused it. */}
      <BrowserRouter useTransitions={false}>
        <DocsApp />
      </BrowserRouter>
    </StrictMode>,
  );

// The pages of the reader's language first, so that nothing is drawn without its text.
void loadContent(getLang()).then(render, render);
