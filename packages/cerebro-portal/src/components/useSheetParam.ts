// The address parameter that names what a side panel shows. On a phone the panel is a sheet, so the
// history works like one: opening adds an entry, Back closes it, and closing takes the entry away
// instead of adding another one that Back would reopen.
import { useLocation, useNavigate, useSearchParams } from 'react-router-dom';
import { usePhone } from 'tabdeck-ui';

export function useSheetParam(name: string) {
  const [params, setParams] = useSearchParams();
  const phone = usePhone();
  const navigate = useNavigate();
  const state = useLocation().state as { sheet?: boolean } | null;
  const open = params.get(name);

  const set = (value: string | null) => {
    if (phone && !value && state?.sheet) return navigate(-1);
    setParams(
      (p) => {
        const n = new URLSearchParams(p);
        if (value) n.set(name, value);
        else n.delete(name);
        return n;
      },
      // Going from one record to another keeps the single entry.
      phone ? { replace: open !== null, state: value ? (open === null ? { sheet: true } : state) : null } : undefined,
    );
  };
  return [open, set] as const;
}
