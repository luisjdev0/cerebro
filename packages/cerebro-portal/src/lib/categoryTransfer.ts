// A category as a `.zip` (its documents as Markdown, or its flows as YAML): download one, and
// import one back. The import is previewed with a dry run, which changes nothing.
import { api, ApiError, apiUrl, loadSession } from './api';

export type TransferKind = 'docs' | 'flows';
export type Existing = 'skip' | 'replace';

/** The same cap the services put on the uploaded file. */
export const MAX_ZIP_BYTES = 15 * 1024 * 1024;

export type ImportItem = {
  identifier: string;
  /** Flows only: the code it has in the category. */
  code?: string | null;
  title: string;
  action: 'create' | 'replace' | 'skip' | 'reject';
  exists: boolean;
  existing_title: string | null;
  reason: string | null;
};

export type ImportReport = {
  dry_run: boolean;
  /** The category as the file describes it. */
  source: { slug: string; name: string; code?: string };
  /** The category the items go to; `problem` says why nothing can be imported there. */
  category: { slug: string; name: string | null; code?: string; exists: boolean; problem: string | null };
  items: ImportItem[];
  create: number;
  replace: number;
  skip: number;
  reject: number;
};

/** Without a slug, name or code, the file's own are used. `code` is for flows. */
export type ImportOptions = { slug?: string | null; name?: string | null; code?: string | null; existing: Existing };

export function importPath(kind: TransferKind, options: ImportOptions, dryRun: boolean): string {
  const params = new URLSearchParams({ existing: options.existing, dry_run: String(dryRun) });
  if (options.slug != null) params.set('slug', options.slug);
  if (options.name != null) params.set('name', options.name);
  if (kind === 'flows' && options.code != null) params.set('code', options.code);
  return `/${kind}/categories/import?${params}`;
}

export function importCategory(kind: TransferKind, file: Blob, options: ImportOptions, dryRun: boolean): Promise<ImportReport> {
  return api<ImportReport>(importPath(kind, options, dryRun), { method: 'POST', body: file, headers: { 'Content-Type': 'application/zip' } });
}

/** How many items confirming the import writes. */
export const importCount = (report: ImportReport): number => report.create + report.replace;

/** Downloads the `.zip` of a category and returns the name it was saved with. */
export async function exportCategory(kind: TransferKind, slug: string): Promise<string> {
  const session = loadSession();
  let res: Response;
  try {
    res = await fetch(apiUrl(`/${kind}/categories/${encodeURIComponent(slug)}/export`), {
      headers: session ? { Authorization: `Bearer ${session.token}` } : {},
    });
  } catch {
    throw new ApiError(0, 'Could not reach the server');
  }
  if (!res.ok) {
    let detail = `HTTP ${res.status}`;
    try {
      const d = (await res.json())?.detail;
      if (typeof d === 'string') detail = d;
    } catch {
      /* non-JSON error body */
    }
    throw new ApiError(res.status, detail);
  }
  const blob = await res.blob();
  const filename = /filename="?([^";]+)"?/.exec(res.headers.get('Content-Disposition') ?? '')?.[1] ?? `${slug}.zip`;
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
  return filename;
}
