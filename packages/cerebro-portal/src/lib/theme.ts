// How Tabdeck is themed, shared by the portal and the documentation site (/docs).
import { flushSync } from 'react-dom';
import { subscribePaint } from './preferences';

// The page backgrounds and text of index.css, so the pages blend into the shell.
export const THEME = {
  // The series are shades of the brand blue, ending on slate.
  light: { background: '#f8fafc', text: '#0f172a', accent: '#2563eb', series1: '#2563eb', series2: '#60a5fa', series3: '#1e3a8a', series4: '#93c5fd', series5: '#94a3b8' },
  dark: { background: '#0f172a', text: '#cdd6e2', accent: '#60a5fa', series1: '#3b82f6', series2: '#93c5fd', series3: '#1d4ed8', series4: '#dbeafe', series5: '#64748b' },
};

// Changes in the same frame as the theme class on <html>, so the cross-fade covers the shell too.
export const subscribeTheme = (notify: () => void) => subscribePaint(() => flushSync(notify));
