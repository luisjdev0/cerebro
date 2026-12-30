import { api } from './api';

export type FlowSortKey = 'updated_at' | 'created_at' | 'code' | 'name' | 'category';
export type RunSortKey = 'started_at' | 'completed_at' | 'status' | 'flow_code';
export type RunStatus = 'in_progress' | 'completed' | 'aborted';

export type FlowSummary = {
  id: string;
  code: string;
  category: string;
  name: string;
  description: string | null;
  status: string;
  current_version: number;
  created_by: string | null;
  created_at: string;
  updated_at: string;
};
export type Flow = FlowSummary & { yaml_content: string };
export type FlowVersion = { version_number: number; yaml_content: string; created_at: string };
export type FlowVersionSummary = Omit<FlowVersion, 'yaml_content'>;
export type FlowCategory = { id: string; slug: string; code: string; name: string; description: string | null; archived_at?: string | null };

export type RunSummary = {
  run_id: string;
  flow_code: string;
  flow_name: string;
  category: string;
  definition_version: number;
  status: RunStatus | string;
  started_at: string;
  completed_at: string | null;
  current_step_id?: string | null;
  awaiting_approval?: boolean;
  expired?: boolean;
};
export type RunEvent = { event_type: string; step_id: string | null; payload: unknown; created_at: string };
/** The current step as the engine describes it (Step model, plus the synthetic prerequisites step). */
export type RunStep = {
  id: string;
  type: string;
  description?: string;
  next?: string;
  branches?: Record<string, string>;
  checkpoint?: { required: boolean; prompt: string; on_reject?: string };
  tools_required?: string[];
};
export type RunState = { run_id: string; status: string; step: RunStep | RunStep[] | null };

/** `status: 'archived'` lists only archived flows; without it they are left out. */
export type FlowListParams = { status?: 'archived'; category?: string; q?: string; sort: FlowSortKey; order: 'asc' | 'desc'; limit: number; offset: number };
export type RunListParams = {
  status: RunStatus | 'all';
  awaiting?: boolean;
  category?: string;
  /** Flow code, flow name or run id. */
  q?: string;
  /** Only the runs of this flow (its code). */
  flow?: string;
  sort: RunSortKey;
  order: 'asc' | 'desc';
  limit: number;
  offset: number;
};

function qs(params: Record<string, string | number | boolean | undefined>): string {
  const u = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== '' && v !== false) u.set(k, String(v));
  return u.toString();
}

export const browseFlows = (p: FlowListParams) => api<{ items: FlowSummary[]; total: number }>(`/flows/flows/browse?${qs({ ...p })}`);
export const getFlow = (code: string) => api<Flow>(`/flows/flows/${encodeURIComponent(code)}`);
/** The history without YAML: a whole history can be too large for one response. */
export const getFlowVersions = (code: string) => api<FlowVersionSummary[]>(`/flows/flows/${encodeURIComponent(code)}/versions?view=summary`);
export const getFlowVersion = (code: string, n: number) =>
  api<FlowVersion[]>(`/flows/flows/${encodeURIComponent(code)}/versions?version=${n}`).then((v) => v[0]);
export const listFlowCategories = ({ includeArchived = false } = {}) => api<FlowCategory[]>(`/flows/categories${includeArchived ? '?include_archived=true' : ''}`);
export const archiveFlowCategory = (slug: string) => api<FlowCategory>(`/flows/categories/${encodeURIComponent(slug)}/archive`, { method: 'POST' });
export const unarchiveFlowCategory = (slug: string) => api<FlowCategory>(`/flows/categories/${encodeURIComponent(slug)}/unarchive`, { method: 'POST' });
export const archiveFlow = (code: string) => api<Flow>(`/flows/flows/${encodeURIComponent(code)}/archive`, { method: 'POST' });
export const unarchiveFlow = (code: string) => api<Flow>(`/flows/flows/${encodeURIComponent(code)}/unarchive`, { method: 'POST' });
export const createFlowCategory = (c: { slug: string; code: string; name: string; description?: string }) =>
  api<FlowCategory>('/flows/categories', { method: 'POST', json: c });
/** Only name and description change: the slug (token scopes) and the code (flow ids) are permanent. */
export const updateFlowCategory = (slug: string, c: { name?: string; description?: string }) =>
  api<FlowCategory>(`/flows/categories/${encodeURIComponent(slug)}`, { method: 'PATCH', json: c });
export const deleteFlowCategory = (slug: string, force: boolean) =>
  api<{ slug: string; status: string; flows_deleted: number }>(`/flows/categories/${encodeURIComponent(slug)}?force=${force}`, { method: 'DELETE' });
export const countCategoryFlows = (slug: string) =>
  browseFlows({ category: slug, sort: 'updated_at', order: 'desc', limit: 1, offset: 0 }).then((r) => r.total);
export const validateFlow = (yaml_content: string) => api<{ valid: boolean }>('/flows/flows/validate', { method: 'POST', json: { yaml_content } });
export const createFlow = (category: string, yaml_content: string) => api<Flow>('/flows/flows', { method: 'POST', json: { category, yaml_content } });
export const updateFlow = (code: string, yaml_content: string) => api<Flow>(`/flows/flows/${encodeURIComponent(code)}`, { method: 'PATCH', json: { yaml_content } });
export const deleteFlow = (code: string) => api<unknown>(`/flows/flows/${encodeURIComponent(code)}`, { method: 'DELETE' });
export const startFlow = (code: string) => api<RunState>(`/flows/flows/${encodeURIComponent(code)}/start`, { method: 'POST' });

export const browseRuns = (p: RunListParams) => api<{ items: RunSummary[]; total: number }>(`/flows/runs?${qs({ ...p })}`);
export const getRun = (id: string) => api<RunState>(`/flows/runs/${id}`);
export const getRunEvents = (id: string) => api<RunEvent[]>(`/flows/runs/${id}/events`);

export type FlowReference = { ref: string; kind: 'metadata' | 'prompt'; step_id: string | null };
export const getFlowDiagram = (code: string, version?: number) =>
  api<{ code: string; version: number; format: string; diagram: string }>(
    `/flows/flows/${encodeURIComponent(code)}/diagram?format=mermaid${version ? `&version=${version}` : ''}`,
  );
export const getFlowReferences = (code: string) => api<FlowReference[]>(`/flows/flows/${encodeURIComponent(code)}/references`);

/** `cerebro-docs://category/slug` -> its parts; anything else is not a document link. */
export function parseDocRef(ref: string): { category: string; slug: string } | null {
  const m = /^cerebro-docs:\/\/([^/\s]+)\/(\S+)$/.exec(ref.trim());
  return m ? { category: m[1], slug: m[2] } : null;
}

export const flowUrl = (code: string) => `/workflows?flow=${encodeURIComponent(code)}`;
export const runsOfFlowUrl = (code: string) => `/workflows/runs?flow=${encodeURIComponent(code)}`;

export type YamlStep = { id: string; type: string; line: number };

const unquote = (value: string) => value.trim().replace(/^(['"])(.*)\1$/, '$2');

/**
 * The steps of a definition, in order, as they are written: id, type and line of the YAML. Only what
 * the list of steps needs; the API is who parses and validates the definition.
 */
export function yamlSteps(yaml: string): YamlStep[] {
  const lines = yaml.split(/\r?\n/);
  const start = lines.findIndex((l) => /^procedure\s*:\s*(#.*)?$/.test(l));
  if (start < 0) return [];
  const steps: YamlStep[] = [];
  let dash = -1;
  let keys = 0;
  let current: Partial<YamlStep> | null = null;
  const flush = () => {
    if (current?.id) steps.push({ id: current.id, type: current.type ?? '', line: current.line! });
    current = null;
  };
  const take = (text: string) => {
    const m = /^(id|type)\s*:\s*("[^"]*"|'[^']*'|[^#]*?)\s*(#.*)?$/.exec(text);
    if (m && current) current[m[1] as 'id' | 'type'] = unquote(m[2]!);
  };
  for (let i = start + 1; i < lines.length; i++) {
    const line = lines[i]!;
    const text = line.trimStart();
    if (!text || text.startsWith('#')) continue;
    const indent = line.length - text.length;
    const item = /^-(\s+|$)/.exec(text);
    if (dash < 0) {
      if (!item) break;
      dash = indent;
    }
    if (indent < dash || (indent === dash && !item)) break;
    if (indent === dash) {
      flush();
      current = { line: i };
      keys = indent + item![0].length;
      const rest = text.slice(item![0].length);
      if (rest.startsWith('{')) for (const part of rest.slice(1, rest.lastIndexOf('}')).split(',')) take(part.trim());
      else take(rest);
    } else {
      // The first line under a bare dash sets where the keys of the item start.
      if (keys <= dash + 1 && current && !current.id && !current.type) keys = indent;
      if (indent === keys) take(text);
    }
  }
  flush();
  return steps;
}

/** The id the diagram gives the node of a step (see the API's `diagram.py`). */
export const diagramNodeId = (stepId: string) => `s_${stepId.replace(/[^A-Za-z0-9_]/g, '_')}`;

/** How long a finished run took; a dash while it has not ended. */
export function runDuration(run: Pick<RunSummary, 'started_at' | 'completed_at'>): string {
  if (!run.completed_at) return '\u2014';
  const s = Math.max(0, Math.round((Date.parse(run.completed_at) - Date.parse(run.started_at)) / 1000));
  if (!Number.isFinite(s)) return '\u2014';
  if (s < 60) return `${s} s`;
  if (s < 3600) return `${Math.floor(s / 60)} min ${s % 60} s`;
  return `${Math.floor(s / 3600)} h ${Math.floor((s % 3600) / 60)} min`;
}
