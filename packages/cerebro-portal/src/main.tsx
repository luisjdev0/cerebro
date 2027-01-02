import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { BrowserRouter } from 'react-router-dom';
import '@fontsource/ibm-plex-sans/400.css';
import '@fontsource/ibm-plex-sans/500.css';
import '@fontsource/ibm-plex-sans/600.css';
import '@fontsource/ibm-plex-sans/700.css';
import '@fontsource/ibm-plex-mono/400.css';
import '@fontsource/ibm-plex-mono/600.css';
import './index.css';
import 'tabdeck-ui/styles.css';
import 'tabdeck-ui/charts.css';
import 'tabdeck-ui/data.css';
import 'tabdeck-ui/board.css';
import './screens.css';
import './lib/i18n';
import { captureReturn } from './lib/calendarSync';
import { startPreferences } from './lib/preferences';
import { AuthProvider } from './lib/auth';
import { App } from './App';

// Before anything renders: the code of a provider sign-in leaves the address at once.
captureReturn();
startPreferences();

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    {/* Without transitions a navigation renders together with the shell state that caused it. */}
    <BrowserRouter useTransitions={false}>
      <AuthProvider>
        <App />
      </AuthProvider>
    </BrowserRouter>
  </StrictMode>,
);
