import { useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { ArrowRight, Brain, ChartLine, ChartPie, Check, FileText, GripVertical, Workflow, ChartGantt, type LucideIcon } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { Button, Select } from 'tabdeck-ui';
import { ActivityHeatmap, ChartCard, DonutChart, LineChart, SegmentedControl } from 'tabdeck-ui/charts';
import { SortableBlocks, useBlockOrder } from '../components/SortableBlocks';
import { useFirstWeekday } from '../lib/preferences';
import { monthlySeries, topSlices, yearSeries, type Slice } from '../lib/charts';
import { api } from '../lib/api';
import { useAuth } from '../lib/auth';
import { useLocale } from '../lib/i18n';
import { getPlannerStats } from '../lib/planner';
import { fetchActivity, totalsByDate, type ActivityByModule, type ModuleKey } from '../lib/activity';

type Stats = {
  memories: number | null;
  contexts: number | null;
  documents: number | null;
  categories: number | null;
  flows: number | null;
  runs: number | null;
};
type Breakdown = Record<ModuleKey, Slice[]>;
type CategoryCount = { slug: string; name: string; count: number; code?: string };

const EMPTY: Stats = { memories: null, contexts: null, documents: null, categories: null, flows: null, runs: null };
const BLOCKS = ['stats', 'activity', 'charts'];
const MODULES: Record<ModuleKey, { nav: string; updated: string; title: string; pie: string }> = {
  memory: { nav: 'nav.memory', updated: 'charts.memoryUpdated', title: 'charts.memoryTitle', pie: 'charts.memoryPie' },
  docs: { nav: 'nav.documents', updated: 'charts.docsUpdated', title: 'charts.docsTitle', pie: 'charts.docsPie' },
  flows: { nav: 'nav.workflows', updated: 'charts.flowsUpdated', title: 'charts.flowsTitle', pie: 'charts.flowsPie' },
};

async function tryGet<T>(path: string): Promise<T | null> {
  try {
    return await api<T>(path);
  } catch {
    return null;
  }
}

/** A figure of one module, linking to it. */
function Tile({ to, icon: Icon, label, value, detail }: { to: string; icon: LucideIcon; label: string; value: number | string; detail?: string }) {
  return (
    <Link
      to={to}
      className="flex min-w-0 items-center gap-3.5 rounded-xl border border-[var(--td-line)] px-4 py-3.5 transition-colors hover:border-[var(--td-accent)] hover:bg-[var(--td-surface)] focus-visible:outline-2 focus-visible:outline-[var(--td-focus)]"
    >
      <span className="flex size-11 shrink-0 items-center justify-center rounded-[10px] bg-[var(--td-selection)] text-[var(--td-accent)]">
        <Icon className="size-[22px]" strokeWidth={1.8} aria-hidden />
      </span>
      <span className="min-w-0">
        <span className="block text-xs text-[var(--td-muted-text)]">{label}</span>
        <span className="flex flex-wrap items-baseline gap-x-2">
          <strong className="text-[28px] leading-tight font-semibold tabular-nums">{value}</strong>
          {detail && <span className="text-xs text-[var(--td-muted-text)]">{detail}</span>}
        </span>
      </span>
      <ArrowRight className="ml-auto size-4 shrink-0 text-[var(--td-muted-text)] rtl:rotate-180" aria-hidden />
    </Link>
  );
}

export function Dashboard() {
  const firstWeekday = useFirstWeekday();
  const { t } = useTranslation();
  const { lang } = useLocale();
  const { canSee, session } = useAuth();
  const modules = useMemo(() => (['memory', 'docs', 'flows'] as ModuleKey[]).filter((m) => canSee(m)), [canSee]);
  const [stats, setStats] = useState<Stats>(EMPTY);
  // The planner records no activity: it has its figure and no charts.
  const planner = canSee('planner');
  const [projects, setProjects] = useState<{ projects: number; open: number } | null>(null);
  useEffect(() => {
    if (!planner) return;
    getPlannerStats().then((s) => setProjects({ projects: s.projects, open: s.tasks - s.tasks_by_status.done }), () => undefined);
  }, [planner]);
  const [breakdown, setBreakdown] = useState<Breakdown>({ memory: [], docs: [], flows: [] });
  const [activity, setActivity] = useState<ActivityByModule | null>(null);
  const [years, setYears] = useState<number[]>([]);
  const [year, setYear] = useState<number | null>(null); // null = rolling last 12 months
  const [yearData, setYearData] = useState<{ year: number; data: ActivityByModule } | null>(null);
  const [filter, setFilter] = useState<'all' | ModuleKey>('all');
  const [reordering, setReordering] = useState(false);
  const [order, setOrder] = useBlockOrder(`cerebro.dashboard.order.${session?.name ?? ''}`, BLOCKS);

  useEffect(() => {
    let cancelled = false;
    void (async () => {
      const [m, d, f, act] = await Promise.all([
        modules.includes('memory') ? tryGet<{ memories_by_context: { context: string; status: string; count: number }[] }>('/memory/stats') : null,
        modules.includes('docs') ? tryGet<{ categories: number; documents: number; documents_by_category: CategoryCount[] }>('/docs/stats') : null,
        modules.includes('flows') ? tryGet<{ flows: number; runs: number; flows_by_category: CategoryCount[] }>('/flows/stats') : null,
        fetchActivity(modules),
      ]);
      if (cancelled) return;
      const active = m?.memories_by_context.filter((r) => r.status === 'active') ?? [];
      setStats({
        memories: m ? active.reduce((a, r) => a + r.count, 0) : null,
        contexts: m ? new Set(active.map((r) => r.context)).size : null,
        documents: d?.documents ?? null,
        categories: d?.categories ?? null,
        flows: f?.flows ?? null,
        runs: f?.runs ?? null,
      });
      const toSlices = (rows: CategoryCount[] | undefined) => topSlices((rows ?? []).map((r) => ({ key: r.slug, name: r.code ? `${r.name} (${r.code})` : r.name, value: r.count })), 5, { key: '__other', name: '' });
      setBreakdown({
        memory: topSlices(active.map((r) => ({ key: r.context, name: r.context, value: r.count })), 5, { key: '__other', name: '' }),
        docs: toSlices(d?.documents_by_category),
        flows: toSlices(f?.flows_by_category),
      });
      setActivity(act.byModule);
      setYears(act.years);
    })();
    return () => {
      cancelled = true;
    };
  }, [modules]);

  useEffect(() => {
    if (year === null) return;
    let cancelled = false;
    void fetchActivity(modules, { year }).then((res) => {
      if (!cancelled) setYearData({ year, data: res.byModule });
    });
    return () => {
      cancelled = true;
    };
  }, [year, modules]);

  // While a year loads the grid keeps its size (cells just stay empty), so the card never
  // collapses and the page does not jump under the cursor.
  const source = year === null ? activity : yearData?.year === year ? yearData.data : null;
  const days = useMemo(() => {
    const shown = filter === 'all' ? modules : modules.filter((m) => m === filter);
    return source ? [...totalsByDate(source, shown)].map(([date, value]) => ({ date, value })) : [];
  }, [source, modules, filter]);
  const total = days.reduce((a, d) => a + d.value, 0).toLocaleString(lang);
  const val = (n: number | null) => (n === null ? '—' : n);
  const detail = (key: string, n: number | null) => (n === null ? undefined : t(key, { count: n }));

  const statsBlock = (
    <div className={`grid gap-3.5 ${planner ? '@2xl:grid-cols-2 @5xl:grid-cols-4' : '@2xl:grid-cols-3'}`}>
      {modules.includes('memory') && <Tile to="/memories" icon={Brain} label={t('dashboard.activeMemories')} value={val(stats.memories)} detail={detail('dashboard.contexts', stats.contexts)} />}
      {modules.includes('docs') && <Tile to="/documents" icon={FileText} label={t('dashboard.documents')} value={val(stats.documents)} detail={detail('dashboard.categories', stats.categories)} />}
      {modules.includes('flows') && <Tile to="/workflows" icon={Workflow} label={t('dashboard.flows')} value={val(stats.flows)} detail={detail('dashboard.runs', stats.runs)} />}
      {planner && <Tile to="/projects" icon={ChartGantt} label={t('dashboard.projects')} value={val(projects?.projects ?? null)} detail={detail('dashboard.openTasks', projects?.open ?? null)} />}
    </div>
  );

  const activityBlock = (
    <ChartCard
      title={
        <>
          {t('dashboard.activity')}
          {source && <span className="ml-3 text-xs font-normal text-[var(--td-muted-text)]">{year === null ? t('heatmap.summary', { total }) : t('heatmap.summaryYear', { total, year })}</span>}
        </>
      }
      actions={
        <>
          <SegmentedControl
            label={t('dashboard.filter')}
            value={filter}
            onChange={(value) => setFilter(value as 'all' | ModuleKey)}
            options={[{ value: 'all', label: t('dashboard.filterAll') }, ...modules.map((m) => ({ value: m, label: t(MODULES[m].nav) }))]}
          />
          {years.length > 0 && (
            <Select
              label={t('dashboard.period')}
              hideLabel
              placeholder={false}
              value={year === null ? '' : String(year)}
              onChange={(e) => setYear(e.target.value ? Number(e.target.value) : null)}
              options={[{ value: '', label: t('dashboard.lastYear') }, ...years.map((y) => ({ value: String(y), label: String(y) }))]}
            />
          )}
        </>
      }
    >
      {activity ? (
        <ActivityHeatmap
          weekStartsOn={firstWeekday}
          label={t('dashboard.activity')}
          data={days}
          year={year ?? undefined}
          // The API groups by UTC day.
          endDate={new Date().toISOString().slice(0, 10)}
          formatValue={(count) => t('heatmap.events', { count })}
          summary={false}
        />
      ) : (
        <p className="text-sm text-[var(--td-muted-text)]">{t('dashboard.loadingActivity')}</p>
      )}
    </ChartCard>
  );

  // The evolution lines follow the year picked for the heatmap (the donuts do not: they show
  // what exists now). While the year loads the lines stay flat rather than showing the wrong data.
  const month = new Intl.DateTimeFormat(lang, { month: 'short', timeZone: 'UTC' });
  const chartCard = (m: ModuleKey) => {
    const module = MODULES[m];
    const points = year === null ? monthlySeries(activity?.[m] ?? []) : yearSeries(source?.[m] ?? [], year);
    return (
      <ChartCard
        key={m}
        title={t(module.title)}
        views={[
          {
            id: 'line',
            label: t('charts.line'),
            icon: <ChartLine className="size-[15px]" />,
            content: (
              <LineChart
                curve="smooth"
                label={`${t(module.title)}: ${t('charts.line')}`}
                labels={points.map((p) => month.format(new Date(`${p.month}-01T00:00:00Z`)))}
                series={[
                  { label: t('charts.created'), values: points.map((p) => p.created), area: true },
                  { label: t(module.updated), values: points.map((p) => p.updated), color: 'var(--td-series6)' },
                ]}
                height={190}
                emptyText={t('charts.noData')}
              />
            ),
          },
          {
            id: 'pie',
            label: t('charts.pie'),
            icon: <ChartPie className="size-[15px]" />,
            content: (
              <DonutChart
                label={t(module.pie)}
                slices={breakdown[m].map((s) => (s.key === '__other' ? { label: t('charts.other'), value: s.value, color: 'var(--td-series6)' } : { label: s.name, value: s.value }))}
                caption={t(module.pie)}
                emptyText={t('charts.noData')}
              />
            ),
          },
        ]}
      />
    );
  };
  const chartsBlock = activity ? <div className="grid gap-3.5 @2xl:grid-cols-2 @5xl:grid-cols-3">{modules.map(chartCard)}</div> : null;

  return (
    <div className="@container mx-auto w-full max-w-[1400px] space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-2">
        <div>
          <h1 className="text-xl font-semibold">{t('dashboard.title')}</h1>
          <p className="text-[13px] text-[var(--td-muted-text)]">{t('dashboard.description')}</p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {order.join() !== BLOCKS.join() && (
            <Button variant="ghost" onClick={() => setOrder(BLOCKS)}>
              {t('dashboard.resetLayout')}
            </Button>
          )}
          <Button variant={reordering ? 'primary' : 'ghost'} aria-pressed={reordering} onClick={() => setReordering((v) => !v)}>
            {reordering ? <Check className="size-4" aria-hidden /> : <GripVertical className="size-4" aria-hidden />}
            {t('dashboard.reorder')}
          </Button>
        </div>
      </div>
      <div className={reordering ? 'pt-2' : undefined}>
        <SortableBlocks order={order} onReorder={setOrder} reordering={reordering} blocks={{ stats: statsBlock, activity: activityBlock, ...(chartsBlock ? { charts: chartsBlock } : {}) }} />
      </div>
    </div>
  );
}
