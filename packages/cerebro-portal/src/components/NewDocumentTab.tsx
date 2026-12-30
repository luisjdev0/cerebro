// "New document" in a tab of its own, for long writing. It shares the draft of the side panel, so
// either one goes on from where the other was left.
import { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import type { CategoriesOpen } from '../pages/Categories';
import { listCategories, type Category, type Doc } from '../lib/documents';
import { dropDraft, setOpen } from '../lib/drafts';
import { clearImport, NEW_DOC, NewDocumentPanel } from './NewDocumentPanel';

export function NewDocumentTab({ onClose, onCreated }: { onClose: () => void; onCreated: (d: Doc) => void }) {
  const navigate = useNavigate();
  const [categories, setCategories] = useState<Category[]>([]);
  const load = () => listCategories({ includeHidden: true }).then(setCategories, () => setCategories([]));
  useEffect(() => void load(), []);
  const leave = () => {
    clearImport();
    onClose();
  };
  return (
    <NewDocumentPanel
      page
      categories={categories}
      onClose={leave}
      onCancel={() => {
        dropDraft(NEW_DOC);
        leave();
      }}
      onCreated={onCreated}
      onImported={() => void load()}
      onNewCategory={() => {
        setOpen('categories', { slug: null, fromDocuments: true } satisfies CategoriesOpen);
        navigate('/documents/categories');
      }}
    />
  );
}
