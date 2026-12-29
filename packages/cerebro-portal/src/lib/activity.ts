import { api } from './api';

export type ActivityDay = { date: string; created: number; updated: number };
export type ModuleKey = 'memory' | 'docs' | 'flows';
export type ActivityByModule = Record<ModuleKey, ActivityDay[]>;

const PATHS: Record<ModuleKey, string> = {
  memory: '/memory/activity',
  docs: '/docs/activity',
  flows: '/flows/activity',
};

export type ActivityResult = { byModule: ActivityByModule; years: number[] };

/** Fetches the per-day activity of every module the token can reach: the rolling last
 *  `days` days, or the calendar `year` when given. A module that rejects the request
 *  (scope, outage) just contributes no days instead of failing the page. `years` is the
 *  union of the years that have any activity, newest first. */
export async function fetchActivity(modules: ModuleKey[], opts: { days?: number; year?: number | null } = {}): Promise<ActivityResult> {
  const query = opts.year ? `year=${opts.year}` : `days=${opts.days ?? 365}`;
  const byModule: ActivityByModule = { memory: [], docs: [], flows: [] };
  const years = new Set<number>();
  await Promise.all(
    modules.map(async (m) => {
      try {
        const res = await api<{ days: ActivityDay[]; years?: number[] }>(`${PATHS[m]}?${query}`);
        byModule[m] = res.days;
        (res.years ?? []).forEach((y) => years.add(y));
      } catch {
        byModule[m] = [];
      }
    }),
  );
  return { byModule, years: [...years].sort((x, y) => y - x) };
}

/** date (YYYY-MM-DD) -> total events across the selected modules. */
export function totalsByDate(activity: ActivityByModule, modules: ModuleKey[]): Map<string, number> {
  const map = new Map<string, number>();
  for (const m of modules) {
    for (const d of activity[m]) map.set(d.date, (map.get(d.date) ?? 0) + d.created + d.updated);
  }
  return map;
}
