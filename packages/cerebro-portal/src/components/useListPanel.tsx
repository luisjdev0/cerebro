// What the administration lists share about their side panel: which row is open (it is in the address),
// whether the form for a new one is, and asking before unsaved changes are left.
import { useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { dropDraft, getOpen, setOpen } from '../lib/drafts';
import { useDiscardGuard } from './parts';

export function useListPanel(param: string, screen: string, keys: { create: string; edit: (id: string) => string | null }, texts?: { title?: string; description?: string }) {
  const [params, setParams] = useSearchParams();
  const openId = params.get(param);
  const setOpenId = (id: string | null) =>
    setParams((p) => {
      const n = new URLSearchParams(p);
      if (id) n.set(param, id);
      else n.delete(param);
      return n;
    });
  const [creating, setCreatingState] = useState(() => !openId && getOpen<boolean>(screen) === true);
  const setCreating = (value: boolean) => {
    setOpen(screen, value || null);
    setCreatingState(value);
  };
  // Opening one by its address (back, forward) replaces the new form, whose draft stays.
  const [shownId, setShownId] = useState(openId);
  if (shownId !== openId) {
    setShownId(openId);
    if (openId && creating) setCreating(false);
  }
  const { guard, dialog } = useDiscardGuard(texts);
  const draftKey = creating ? keys.create : openId ? keys.edit(openId) : null;

  const closeNow = () => {
    setCreating(false);
    if (openId) setOpenId(null);
  };
  const close = () => guard(draftKey, closeNow);
  return {
    openId,
    creating,
    dialog,
    close,
    closeNow,
    /** The Cancel button: what was typed is dropped without asking. */
    cancel: () => {
      if (draftKey) dropDraft(draftKey);
      closeNow();
    },
    /** A second click on what is open closes its panel. */
    toggle: (id: string) => {
      if (id === openId && !creating) return close();
      guard(draftKey, () => {
        setCreating(false);
        setOpenId(id);
      });
    },
    startCreating: () => {
      if (creating) return;
      guard(draftKey, () => {
        if (openId) setOpenId(null);
        setCreating(true);
      });
    },
    /** Right after creating one: show it. */
    show: (id: string) => {
      setCreating(false);
      setOpenId(id);
    },
    /** Keeps the panel but no longer reopens the new form on the way back to the screen. */
    forgetNew: () => setOpen(screen, null),
  };
}
