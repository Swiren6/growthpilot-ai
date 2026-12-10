"use client";
import clsx from "clsx";
import { Info } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";
import { AgentMark, Badge, Button, EmptyState, ErrorState, LoadingBlock, PageHeader, Panel, Toast } from "@/components/ui";
import { useAction, useApi } from "@/hooks/useApi";
import { api } from "@/lib/api";
import { count, metricLabel, pct, probability, pValue, timeAgo } from "@/lib/format";
import type { Experiment, ExperimentStats, Variant } from "@/types";

const FLOW = ["draft", "approved", "completed", "evaluated"] as const;
const FLOW_LABEL: Record<string, string> = { draft: "Draft", approved: "Approved", completed: "Simulated", evaluated: "Evaluated" };

export default function ExperimentsPage() {
  const list = useApi(() => api.experiments("?page_size=50"));
  const autonomy = useApi(() => api.autonomy());
  const [selected, setSelected] = useState<string | null>(null);
  useEffect(() => {
    if (!selected && list.data?.items.length) setSelected(list.data.items[0].id);
  }, [list.data, selected]);

  return (
    <>
      <PageHeader title="Experiment Hub"
        description="Approve experiments, run them in simulation and evaluate the results with proper statistics. Nothing here touches a real ad account." />
      {autonomy.data && autonomy.data.level < 2 && (
        <div className="mb-4 flex items-start gap-3 rounded-panel border border-warn/40 bg-warn/5 p-4 text-sm">
          <Info className="mt-0.5 h-4 w-4 shrink-0 text-warn" aria-hidden />
          <p>Autonomy is at level 1 (Suggest), so experiments can be reviewed but not approved or simulated.
            {" "}<Link href="/settings" className="text-signal underline">Switch to level 2 in Settings</Link> to approve and run them.</p>
        </div>
      )}
      {autonomy.data?.emergency_stop && (
        <div className="mb-4 rounded-panel border border-bad/50 bg-bad/10 p-4 text-sm text-bad">
          Emergency stop is active. Simulations and approvals are blocked until it is released in Settings.</div>
      )}
      {list.error ? <ErrorState error={list.error} onRetry={list.reload} /> : !list.data ? <LoadingBlock rows={5} /> :
        list.data.items.length === 0 ? (
          <Panel><EmptyState title="No experiments yet" action={<Link href="/hypotheses"><Button variant="primary">Review hypotheses</Button></Link>}>
            Approve a hypothesis to create a draft experiment.</EmptyState></Panel>
        ) : (
          <div className="grid gap-6 lg:grid-cols-[320px_1fr]">
            <nav aria-label="Experiments" className="space-y-1.5">
              {list.data.items.map((e) => (
                <button key={e.id} onClick={() => setSelected(e.id)} aria-current={selected === e.id}
                  className={clsx("w-full rounded-panel border p-3 text-left",
                    selected === e.id ? "border-signal/60 bg-panel-raised" : "border-line bg-panel hover:bg-panel-hover")}>
                  <div className="flex items-start justify-between gap-2">
                    <span className="line-clamp-2 text-sm font-medium">{e.name}</span>
                    <Badge>{e.evaluation?.stats.decision ?? e.status}</Badge>
                  </div>
                  <p className="mt-1 text-xs text-ink-faint">{metricLabel(e.primary_kpi)}, created {timeAgo(e.created_at)} by {e.created_by}</p>
                </button>
              ))}
            </nav>
            {selected && <ExperimentDetail key={selected} id={selected} onChange={list.reload} />}
          </div>
        )}
    </>
  );
}

function ExperimentDetail({ id, onChange }: { id: string; onChange: () => void }) {
  const { data: e, error, reload } = useApi(() => api.experiment(id), [id]);
  const action = useAction();
  const [visitors, setVisitors] = useState("");
  const [toast, setToast] = useState<string | null>(null);

  async function act(key: string, fn: () => Promise<Experiment>, msg: string) {
    const r = await action.run(key, fn);
    if (r) { setToast(msg); await reload(); onChange(); }
  }
  if (error) return <ErrorState error={error} onRetry={reload} />;
  if (!e) return <LoadingBlock rows={6} />;
  const control = e.variants.find((v) => v.is_control);
  const variant = e.variants.find((v) => !v.is_control);
  const res = (v?: Variant) => e.results.find((r) => r.variant_id === v?.id);
  const stats = e.evaluation?.stats;
  const step = FLOW.indexOf(e.status as (typeof FLOW)[number]);

  return (
    <div className="space-y-4">
      <Panel>
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="max-w-xl">
            <h2 className="text-lg font-medium">{e.name}</h2>
            {e.hypothesis_title && <p className="mt-1 text-sm text-ink-muted">Hypothesis: {e.hypothesis_title}</p>}
          </div>
          <div className="flex flex-wrap gap-2">
            {e.status === "draft" && <>
              <Button variant="ghost" loading={action.pending === "cancel"} onClick={() => act("cancel", () => api.cancelExperiment(e.id), "Experiment cancelled")}>Cancel</Button>
              <Button variant="primary" loading={action.pending === "approve"} onClick={() => act("approve", () => api.approveExperiment(e.id), "Experiment approved")}>Approve experiment</Button>
            </>}
            {e.status === "approved" && (
              <div className="flex items-end gap-2">
                <div><label className="label text-xs" htmlFor="visitors">Visitors per variant</label>
                  <input id="visitors" className="input w-36" inputMode="numeric" placeholder="Auto (planned n)" value={visitors}
                    onChange={(ev) => setVisitors(ev.target.value.replace(/\D/g, ""))} /></div>
                <Button variant="primary" loading={action.pending === "sim"} onClick={() => act("sim",
                  () => api.simulate(e.id, visitors ? { visitors_per_variant: Number(visitors) } : {}), "Simulation complete")}>Run simulation</Button>
              </div>
            )}
            {e.status === "completed" && <Button variant="agent" loading={action.pending === "eval"}
              onClick={() => act("eval", () => api.evaluate(e.id), "Evaluated. A lesson was saved to the knowledge base.")}>Evaluate results</Button>}
            {e.status === "evaluated" && <Button loading={action.pending === "eval"}
              onClick={() => act("eval", () => api.evaluate(e.id), "Re-evaluated")}>Re-run evaluation</Button>}
          </div>
        </div>
        <ol className="mt-5 grid grid-cols-4 gap-2" aria-label="Experiment progress">
          {FLOW.map((s, i) => (
            <li key={s} className="text-xs">
              <div className={clsx("h-1 rounded", step >= i ? "bg-signal" : "bg-line")} />
              <span className={clsx("mt-1.5 block", step >= i ? "text-ink" : "text-ink-faint")}>{FLOW_LABEL[s]}</span>
            </li>))}
        </ol>
        {e.status === "cancelled" && <p className="mt-3 text-sm text-ink-muted">This experiment was cancelled.</p>}
        {action.error && <div className="mt-4"><ErrorState error={action.error} /></div>}
      </Panel>

      <div className="grid gap-4 md:grid-cols-2">
        {[control, variant].map((v) => v && (
          <VariantCard key={v.id} v={v} editable={e.status === "draft"} result={res(v)} experimentId={e.id}
            onSaved={() => { setToast("Variant saved"); void reload(); }} />))}
      </div>

      {stats && e.evaluation && <Evaluation stats={stats} summary={e.evaluation.summary} recommendation={e.evaluation.recommendation}
        lessonId={e.evaluation.lesson_id} />}
      {e.simulation_config && "seed" in e.simulation_config && (
        <p className="text-xs text-ink-faint">Simulated with seed {String(e.simulation_config.seed)}, baseline from{" "}
          {String(e.simulation_config.baseline_source)}, planned sample {count(Number(e.simulation_config.planned_sample_size_per_arm) || null)}
          {" "}per arm. The true effect is drawn at random and hidden from the evaluator.</p>
      )}
      {toast && <Toast message={toast} onClose={() => setToast(null)} />}
    </div>
  );
}

function VariantCard({ v, editable, result, experimentId, onSaved }: { v: Variant; editable: boolean;
  result?: { visitors: number; conversions: number; conversion_rate: number }; experimentId: string; onSaved: () => void }) {
  const [draft, setDraft] = useState<Record<string, string>>(v.content);
  const action = useAction();
  const fields = ["headline", "body", "cta", "description"].filter((f) => f in v.content || (editable && f !== "description"));
  const dirty = JSON.stringify(draft) !== JSON.stringify(v.content);
  return (
    <Panel tone={v.is_control ? "flat" : "raised"} title={<span className="flex items-center gap-2">{v.name}
      {v.is_control ? <Badge tone="neutral">control</Badge> : <Badge tone={v.source === "creative_agent" ? "agent" : "signal"}>{v.source.replace("_", " ")}</Badge>}</span>}>
      <div className="space-y-3 text-sm">
        {fields.map((f) => editable && !v.is_control ? (
          <div key={f}><label className="label text-xs capitalize" htmlFor={`${v.id}-${f}`}>{f}</label>
            {f === "body" || f === "description"
              ? <textarea id={`${v.id}-${f}`} rows={3} className="input" value={draft[f] ?? ""} onChange={(e) => setDraft({ ...draft, [f]: e.target.value })} />
              : <input id={`${v.id}-${f}`} className="input" value={draft[f] ?? ""} onChange={(e) => setDraft({ ...draft, [f]: e.target.value })} />}
          </div>
        ) : v.content[f] ? (
          <div key={f}><p className="text-xs capitalize text-ink-faint">{f}</p><p className="mt-0.5">{v.content[f]}</p></div>
        ) : null)}
        {editable && !v.is_control && (
          <div className="flex justify-end"><Button disabled={!dirty} loading={action.pending === "save"}
            onClick={async () => { const r = await action.run("save", () => api.editVariant(experimentId, v.id, draft)); if (r) onSaved(); }}>
            Save variant</Button></div>)}
        {action.error && <ErrorState error={action.error} />}
      </div>
      {result && (
        <div className="num mt-4 grid grid-cols-3 gap-3 border-t border-line pt-4">
          <div><p className="text-xs text-ink-faint">Visitors</p><p className="font-medium">{count(result.visitors)}</p></div>
          <div><p className="text-xs text-ink-faint">Conversions</p><p className="font-medium">{count(result.conversions)}</p></div>
          <div><p className="text-xs text-ink-faint">Rate</p><p className="font-medium">{pct(result.conversion_rate * 100, 3)}</p></div>
        </div>
      )}
    </Panel>
  );
}

/** Confidence interval of the absolute difference, drawn against zero. */
export function CiBar({ low, high, point }: { low: number; high: number; point: number }) {
  const span = Math.max(Math.abs(low), Math.abs(high), 0.0001) * 1.25;
  const x = (v: number) => ((v + span) / (2 * span)) * 100;
  const crossesZero = low <= 0 && high >= 0;
  return (
    <div>
      <div className="relative h-8" role="img" aria-label={`95% interval from ${low} to ${high} percentage points`}>
        <div className="absolute top-1/2 h-px w-full bg-line" />
        <div className="absolute top-0 h-8 w-px bg-ink-faint" style={{ left: "50%" }} />
        <div className={clsx("absolute top-1/2 h-2 -translate-y-1/2 rounded", crossesZero ? "bg-warn/70" : point > 0 ? "bg-good/70" : "bg-bad/70")}
          style={{ left: `${x(low)}%`, width: `${Math.max(0.5, x(high) - x(low))}%` }} />
        <div className="absolute top-1/2 h-3.5 w-1 -translate-x-1/2 -translate-y-1/2 rounded bg-ink" style={{ left: `${x(point)}%` }} />
      </div>
      <div className="num flex justify-between text-xs text-ink-faint"><span>{low.toFixed(3)} pts</span><span>0</span><span>{high.toFixed(3)} pts</span></div>
    </div>
  );
}

function Evaluation({ stats, summary, recommendation, lessonId }: { stats: ExperimentStats; summary: string;
  recommendation: string; lessonId?: string }) {
  const tone = stats.decision === "supported" ? "good" : stats.decision === "not_supported" ? "bad" : "warn";
  return (
    <Panel title={<span className="flex items-center gap-2">Statistical evaluation <Badge tone={tone}>{stats.decision}</Badge></span>}>
      <div className="grid gap-6 lg:grid-cols-[1fr_1fr]">
        <div>
          <div className="num grid grid-cols-2 gap-x-6 gap-y-4 2xl:grid-cols-4 [&_p.text-lg]:whitespace-nowrap">
            <div><p className="text-xs text-ink-faint">Relative lift</p><p className="text-lg font-semibold">{pct(stats.relative_lift_pct, 1)}</p></div>
            <div><p className="text-xs text-ink-faint">Absolute change</p><p className="text-lg font-semibold">{stats.absolute_diff_pct_points.toFixed(3)} pts</p></div>
            <div><p className="text-xs text-ink-faint">p-value</p><p className="text-lg font-semibold" title={String(stats.p_value)}>{pValue(stats.p_value)}</p></div>
            <div><p className="text-xs text-ink-faint">P(variant better)</p><p className="text-lg font-semibold">{probability(stats.prob_variant_better)}</p></div>
          </div>
          <div className="mt-5"><p className="mb-1 text-xs text-ink-faint">95% confidence interval for the difference</p>
            <CiBar low={stats.ci_95_absolute_pct[0]} high={stats.ci_95_absolute_pct[1]} point={stats.absolute_diff_pct_points} /></div>
          <dl className="mt-4 grid grid-cols-2 gap-2 text-xs text-ink-muted">
            <dt>Method</dt><dd>{stats.method}, alpha {stats.alpha}</dd>
            <dt>Planned minimum effect</dt><dd>{stats.mde_relative_pct}% relative</dd>
            <dt>Required sample per arm</dt><dd className="num">{count(stats.required_sample_size_per_arm)}</dd>
            <dt>Adequately powered</dt><dd>{stats.adequately_powered ? "Yes" : "No"}</dd>
          </dl>
          <p className="mt-3 text-sm text-ink-muted">{stats.reason}</p>
        </div>
        <div className="space-y-3 rounded-panel border border-agent/30 bg-agent-soft/30 p-4 text-sm">
          <AgentMark label="Evaluator report" />
          <p>{summary}</p>
          <p className="text-ink-muted"><span className="text-ink">Recommendation:</span> {recommendation}</p>
          {lessonId && <Link href="/knowledge" className="inline-block text-signal">Lesson saved to the knowledge base</Link>}
        </div>
      </div>
    </Panel>
  );
}
