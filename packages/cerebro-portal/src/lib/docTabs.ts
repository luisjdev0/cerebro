// What a document's tab needs from the shell that holds it.
import { createContext, useContext } from 'react';
import type { DocTab } from './shell';

export type DocTabs = {
  docs: Record<string, DocTab>;
  /** The document arrived, was renamed or moved: the tab and, if it is showing, the address follow. */
  update: (key: string, changes: Partial<DocTab>) => void;
  /** The document is gone: close its tab. */
  close: (key: string) => void;
};

export const DocTabsContext = createContext<DocTabs | null>(null);

export function useDocTabs(): DocTabs {
  const value = useContext(DocTabsContext);
  if (!value) throw new Error('useDocTabs must be used inside the shell');
  return value;
}

export const docDraftKey = (key: string) => `doc-edit:${key}`;
