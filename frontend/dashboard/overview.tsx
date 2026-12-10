"use client";
import clsx from "clsx";
import { Play } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { BarCompare, C, TrendChart } from "@/components/charts";
import {
  AgentMark, Badge, Button, EmptyState, ErrorState, LoadingBlock, PageHeader, Panel, Stat, SyntheticNote, Toast,
} from "@/components/ui";
import { useAction, useApi } from "@/hooks/useApi";
import { api } from "@/lib/api";
import { CHANNEL_LABEL, count, kpi, money, pct, pValue, shortDate, timeAgo } from "@/lib/format";

type LoopStage = { key: string; label: string; value: number; detail: string; href: string };

/** The growth loop: where the system is in analyze -> learn, with live counts. */
export function GrowthLoop({ stages, nextKey }: { stages: LoopStage[]; nextKey: string | null }) {
  return (
    <div className="relative">
      <ol className="grid grid-cols-2 gap-px overflow-hidden rounded-panel border border-line bg-line sm:grid-cols-4 lg:grid-cols-7"
        aria-label="Growth loop">
        {stages.map((s, i) => {
          const isNext = s.key === nextKey;
          return (
            <li key={s.key} className={clsx("relative bg-panel", isNext && "bg-panel-raised")}>
              <Link href={s.href} className="block h-full p-4 hover:bg-panel-hover">
                <div className="flex items-center justify-between">
                  <span className="text-xs text-ink-faint">Step {i + 1}</span>
                  {isNext && <span className="loop-active h-2 w-2 rounded-full bg-signal" aria-label="Next step" />}
                </div>
                <p className={clsx("num mt-2 text-2xl font-semibold", isNext ? "text-signal" : "text-ink")}>{s.value}</p>
                <p className="mt-0.5 text-sm font-medium">{s.label}</p>
                <p className="mt-0.5 text-xs text-ink-muted">{s.detail}</p>
              </Link>
            </li>
          );
        })}
      </ol>
      <p className="mt-2 flex items-center gap-2 text-xs text-ink-faint">
        <svg width="28" height="10" viewBox="0 0 28 10" aria-hidden>
          <path d="M27 5H3m0 0 4-4M3 5l4 4" stroke="#8B7CF6" strokeWidth="1.5" fill="none" />
        </svg>
        Lessons from step 7 feed the next analysis: the strategist retrieves them before proposing new hypotheses.
      </p>
    </div>
  );
}

export default function OverviewPage() {
  const overview = useApi(() => api.overview());
  const meta = useApi(async () => {
    const [agents, hyps, proposed, exps, drafts, completed, evaluated, lessons, runs] = await Promise.all([
      api.agents(), api.hypotheses("?page_size=5"), api.hypotheses("?status=proposed&page_size=1"),
      api.experiments("?page_size=5"), api.experiments("?status=draft&page_size=1"),
      api.experiments("?status=completed&page_size=1"), api.experiments("?status=evaluated&page_size=1"),
      api.lessons("?page_size=1"), api.runs("?page_size=6"),
    ]);
    return { agents, hyps, proposed, exps, drafts, completed, evaluated, lessons, runs };
  });
  const action = useAction();
  const [toast, setToast] = useState<string | null>(null);

  async function runLoop() {
    const r = await action.run("loop", () => api.pipeline());
    if (r) {
      setToast(`Growth loop ran at level ${r.autonomy_level}: ${r.steps.map((s) => s.step).join(" → ")}`);
      await Promise.all([meta.reload(), overview.reload()]);
    }
  }

  const o = overview.data;
  const m = meta.data;
  const analystRuns = m?.agents.agents.find((a) => a.name === "analyst")?.run_counts.succeeded ?? 0;
  const stages: LoopStage[] = m && o ? [
    { key: "data", label: "Campaign data", value: o.campaign_count, detail: "campaigns loaded", href: "/campaigns" },
    { key: "analyze", label: "Analyze", value: analystRuns, detail: "analyst runs", href: "/agents" },
    { key: "hypothesize", label: "Hypothesize", value: m.proposed.total, detail: "awaiting review", href: "/hypotheses" },
    { key: "approve", label: "Approve", value: m.drafts.total, detail: "draft experiments", href: "/experiments" },
    { key: "simulate", label: "Simulate", value: m.completed.total, detail: "ready to evaluate", href: "/experiments" },
    { key: "evaluate", label: "Evaluate", value: m.evaluated.total, detail: "experiments evaluated", href: "/experiments" },
    { key: "learn", label: "Learn", value: m.lessons.total, detail: "lessons stored", href: "/knowledge" },
  ] : [];
  const nextKey = !stages.length ? null
    : stages[0].value === 0 ? "data"
    : analystRuns === 0 ? "analyze"
    : m!.proposed.total > 0 ? "hypothesize"
    : m!.drafts.total > 0 ? "approve"
    : m!.completed.total > 0 ? "simulate"
    : "analyze";

  return (
    <>
      <PageHeader
        title="Overview"
        description={o?.date_range
          ? <>Portfolio performance from {shortDate(o.date_range.start)} to {shortDate(o.date_range.end)}. {" "}
            {o.includes_synthetic_data && <SyntheticNote className="ml-1 align-middle" />}</>
          : "Portfolio performance across all campaigns."}
        actions={<Button variant="agent" onClick={runLoop} loading={action.pending === "loop"}
          disabled={!o?.campaign_count}><Play className="h-4 w-4" aria-hidden />Run growth loop</Button>}
      />
      {action.error && <div className="mb-4"><ErrorState error={action.error} /></div>}
      {overview.error ? <ErrorState error={overview.error} onRetry={overview.reload} /> : overview.loading || !o ? (
        <LoadingBlock rows={6} />
      ) : o.campaign_count === 0 ? (
        <Panel><EmptyState title="No campaign data yet"
          action={<Link href="/campaigns"><Button variant="primary">Upload a CSV</Button></Link>}>
          Upload a campaign CSV or run the seed script to load the synthetic dataset.</EmptyState></Panel>
      ) : (
        <div className="space-y-6">
          <Panel>
            <div className="grid grid-cols-2 gap-x-6 gap-y-5 sm:grid-cols-4 xl:grid-cols-8">
              <Stat label="Ad spend" value={money(o.totals.spend, true)} />
              <Stat label="Impressions" value={count(o.totals.impressions, true)} />
              <Stat label="Clicks" value={count(o.totals.clicks, true)} />
              <Stat label="Leads" value={count(o.totals.leads, true)} />
              <Stat label="Conversions" value={count(o.totals.conversions, true)} />
              <Stat label="Average CTR" value={pct(o.kpis.ctr)} />
              <Stat label="Average CPL" value={money(o.kpis.cpl)} />
              <Stat label="Overall ROAS" value={kpi("roas", o.kpis.roas)} hint={`${money(o.totals.revenue, true)} revenue`} />
            </div>
          </Panel>

          {m ? <GrowthLoop stages={stages} nextKey={nextKey} /> : meta.error ? <ErrorState error={meta.error} /> : <LoadingBlock rows={1} />}

          <div className="grid gap-6 xl:grid-cols-2">
            <Panel title="Spend and revenue by day">
              <TrendChart data={o.daily} xKey="date" area xFormat={shortDate} series={[
                { key: "revenue", name: "Revenue", color: C.good, format: (v) => money(v, true) },
                { key: "spend", name: "Spend", color: C.signal, format: (v) => money(v, true) },
              ]} />
            </Panel>
            <Panel title="Conversion trend">
              <TrendChart data={o.daily} xKey="date" xFormat={shortDate} series={[
                { key: "conversions", name: "Conversions", color: C.signal, format: (v) => count(v) },
                { key: "conversion_rate", name: "Conversion rate", color: C.warn, axis: "right", format: (v) => pct(v, 1) },
              ]} />
            </Panel>
            <Panel title="Channel comparison">
              <BarCompare xKey="channel" data={o.channels.map((c) => ({ channel: CHANNEL_LABEL[c.channel] ?? c.channel,
                spend: c.totals.spend, revenue: c.totals.revenue }))} series={[
                { key: "spend", name: "Spend", color: C.signal, format: (v) => money(v, true) },
                { key: "revenue", name: "Revenue", color: C.good, format: (v) => money(v, true) }]} />
              <table className="mt-4 w-full text-sm">
                <thead className="text-left text-xs text-ink-faint"><tr><th className="py-1 font-normal">Channel</th>
                  <th className="font-normal">Spend</th><th className="font-normal">CTR</th><th className="font-normal">CPL</th><th className="text-right font-normal">ROAS</th></tr></thead>
                <tbody className="num">
                  {o.channels.map((c) => (
                    <tr key={c.channel} className="border-t border-line">
                      <td className="py-1.5">{CHANNEL_LABEL[c.channel] ?? c.channel}</td><td>{money(c.totals.spend, true)}</td>
                      <td>{pct(c.kpis.ctr)}</td><td>{money(c.kpis.cpl)}</td>
                      <td className="text-right">{kpi("roas", c.kpis.roas)}</td>
                    </tr>))}
                </tbody>
              </table>
            </Panel>
            <CampaignBars />
          </div>

          {m && (
            <div className="grid gap-6 lg:grid-cols-3">
              <Panel title="Recent agent activity" action={<Link className="text-sm text-signal" href="/agents">All runs</Link>}>
                {m.runs.items.length === 0 ? <p className="text-sm text-ink-muted">No agent has run yet.</p> : (
                  <ul className="space-y-3">{m.runs.items.map((r) => (
                    <li key={r.id} className="text-sm">
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-medium capitalize">{r.agent_name}</span>
                        <span className="text-xs text-ink-faint">{timeAgo(r.created_at)}</span>
                      </div>
                      <p className="line-clamp-2 text-ink-muted">{r.output_summary ?? r.error ?? r.status}</p>
                    </li>))}</ul>)}
              </Panel>
              <Panel title="Latest hypotheses" action={<Link className="text-sm text-signal" href="/hypotheses">Review</Link>}>
                {m.hyps.items.length === 0 ? <p className="text-sm text-ink-muted">Run the strategist to generate hypotheses.</p> : (
                  <ul className="space-y-3">{m.hyps.items.map((h) => (
                    <li key={h.id} className="text-sm">
                      <div className="flex items-start justify-between gap-2">
                        <span className="line-clamp-2">{h.title}</span><Badge>{h.status}</Badge>
                      </div>
                      <p className="num text-xs text-ink-faint">Priority {h.priority_score.toFixed(2)}, {h.primary_kpi.replace("_", " ")}</p>
                    </li>))}</ul>)}
                <div className="mt-3"><AgentMark label="Proposed by the Growth Strategist" /></div>
              </Panel>
              <Panel title="Recent experiments" action={<Link className="text-sm text-signal" href="/experiments">Open hub</Link>}>
                {m.exps.items.length === 0 ? <p className="text-sm text-ink-muted">Approve a hypothesis to create an experiment.</p> : (
                  <ul className="space-y-3">{m.exps.items.map((e) => (
                    <li key={e.id} className="text-sm">
                      <div className="flex items-start justify-between gap-2"><span className="line-clamp-2">{e.name}</span>
                        <Badge>{e.evaluation?.stats.decision ?? e.status}</Badge></div>
                      {e.evaluation && <p className="num text-xs text-ink-faint">
                        Lift {pct(e.evaluation.stats.relative_lift_pct, 1)}, p {pValue(e.evaluation.stats.p_value).startsWith("<") ? "" : "= "}{pValue(e.evaluation.stats.p_value)}</p>}
                    </li>))}</ul>)}
              </Panel>
            </div>
          )}
        </div>
      )}
      {toast && <Toast message={toast} onClose={() => setToast(null)} />}
    </>
  );
}

function CampaignBars() {
  const { data } = useApi(() => api.campaigns("?sort=spend&order=desc&page_size=8"));
  return (
    <Panel title="Campaign performance by spend">
      {!data ? <LoadingBlock rows={4} /> : (
        <BarCompare layout="vertical" height={280} xKey="name"
          data={data.items.map((c) => ({ name: c.name.length > 22 ? c.name.slice(0, 21) + "…" : c.name,
            spend: c.totals?.spend ?? 0, revenue: c.totals?.revenue ?? 0 }))}
          series={[{ key: "spend", name: "Spend", color: C.signal, format: (v) => money(v, true) },
            { key: "revenue", name: "Revenue", color: C.good, format: (v) => money(v, true) }]} />
      )}
    </Panel>
  );
}
