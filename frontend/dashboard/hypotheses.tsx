"use client";
import clsx from "clsx";
import { Check, ChevronDown, Lightbulb, X } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { AgentMark, Badge, Button, EmptyState, ErrorState, LoadingBlock, PageHeader, Panel, Toast } from "@/components/ui";
import { useAction, useApi } from "@/hooks/useApi";
import { api } from "@/lib/api";
import { kpi, metricLabel } from "@/lib/format";
import type { Hypothesis } from "@/types";

const STATUSES = ["", "proposed", "approved", "rejected", "validated", "invalidated", "inconclusive"];

/** Expected-impact range on a fixed 0-50% axis, so ranges are comparable across hypotheses. */
export function ImpactRange({ low, high }: { low: number; high: number }) {
  const max = 50;
  const l = Math.max(0, Math.min(max, low)), h = Math.max(0, Math.min(max, high));
  return (
    <div>
      <div className="relative h-2 rounded bg-line" aria-hidden>
        <div className="absolute h-2 rounded bg-agent/70" style={{ left: `${(l / max) * 100}%`, width: `${Math.max(2, ((h - l) / max) * 100)}%` }} />
      </div>
      <p className="num mt-1 text-xs text-ink-muted">+{low}% to +{high}% (estimate, not a forecast)</p>
    </div>
  );
}

function IceScore({ h }: { h: Hypothesis }) {
  const parts = [["Impact", h.impact_score], ["Confidence", h.confidence_score], ["Ease", h.ease_score]] as const;
  return (
    <div className="flex items-end gap-4">
      <div>
        <p className="text-xs text-ink-faint">Priority</p>
        <p className="num text-2xl font-semibold">{h.priority_score.toFixed(2)}</p>
      </div>
      <div className="flex gap-3 pb-1">
        {parts.map(([label, v]) => (
          <div key={label} className="w-14" title={`${label}: ${v}/10`}>
            <div className="h-1.5 rounded bg-line"><div className="h-1.5 rounded bg-signal" style={{ width: `${v * 10}%` }} /></div>
            <p className="num mt-1 text-xs text-ink-faint">{label[0]} {v.toFixed(1)}</p>
          </div>
        ))}
      </div>
    </div>
  );
}

export default function HypothesesPage() {
  const [status, setStatus] = useState("");
  const list = useApi(() => api.hypotheses(`?page_size=60${status ? `&status=${status}` : ""}`), [status]);
  const formula = useApi(() => fetch("/api/hypotheses/prioritization").then((r) => r.json()) as Promise<{ formula: string }>);
  const action = useAction();
  const [open, setOpen] = useState<string | null>(null);
  const [notes, setNotes] = useState<Record<string, string>>({});
  const [toast, setToast] = useState<{ msg: string; href?: string } | null>(null);

  async function generate() {
    const r = await action.run("generate", api.hypothesize);
    if (r) { setToast({ msg: "Three new hypotheses generated" }); await list.reload(); }
  }
  async function review(h: Hypothesis, approve: boolean) {
    const r = await action.run<unknown>(h.id, () => approve ? api.approveHypothesis(h.id, notes[h.id]) : api.rejectHypothesis(h.id, notes[h.id]));
    if (r) {
      setToast(approve ? { msg: "Approved. A draft experiment was created.", href: "/experiments" }
        : { msg: "Rejected. The feedback was saved to the knowledge base." });
      await list.reload();
    }
  }

  return (
    <>
      <PageHeader title="Growth Hypotheses"
        description="Testable ideas from the Growth Strategist, ranked by a transparent ICE score. Approving one creates a draft experiment."
        actions={<Button variant="agent" loading={action.pending === "generate"} onClick={generate}>
          <Lightbulb className="h-4 w-4" aria-hidden />Generate hypotheses</Button>} />
      {formula.data && <p className="mb-4 rounded-panel border border-line bg-panel px-4 py-2.5 text-xs text-ink-muted">
        How ranking works: {formula.data.formula}.</p>}
      {action.error && <div className="mb-4"><ErrorState error={action.error} /></div>}
      <div className="mb-4 flex flex-wrap gap-1.5" role="group" aria-label="Filter by status">
        {STATUSES.map((s) => (
          <button key={s || "all"} onClick={() => setStatus(s)} aria-pressed={status === s}
            className={clsx("rounded-control px-3 py-1.5 text-sm capitalize",
              status === s ? "bg-panel-raised text-ink" : "text-ink-muted hover:text-ink")}>{s || "All"}</button>
        ))}
      </div>
      {list.error ? <ErrorState error={list.error} onRetry={list.reload} /> : !list.data ? <LoadingBlock rows={5} /> :
        list.data.items.length === 0 ? (
          <Panel><EmptyState title="No hypotheses here" action={<Button variant="agent" onClick={generate}>Generate hypotheses</Button>}>
            The strategist reads the latest analysis and past lessons, then proposes three experiments.</EmptyState></Panel>
        ) : (
          <div className="space-y-3">
            {list.data.items.map((h) => {
              const expanded = open === h.id;
              return (
                <Panel key={h.id} tone={expanded ? "raised" : "flat"}>
                  <div className="flex flex-wrap items-start gap-x-6 gap-y-4">
                    <div className="min-w-[260px] flex-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <Badge>{h.status}</Badge>
                        <span className="text-xs text-ink-faint">Primary KPI: {metricLabel(h.primary_kpi)}</span>
                        <span className="text-xs text-ink-faint">Cost: {h.estimated_cost}</span>
                        <span className="text-xs text-ink-faint">Confidence: {(h.confidence * 100).toFixed(0)}%</span>
                      </div>
                      <h3 className="mt-2 font-medium">{h.title}</h3>
                      <p className="mt-1 text-sm text-ink-muted">{h.problem}</p>
                    </div>
                    <div className="w-56"><ImpactRange low={h.expected_impact.relative_lift_low_pct} high={h.expected_impact.relative_lift_high_pct} /></div>
                    <IceScore h={h} />
                  </div>
                  <button onClick={() => setOpen(expanded ? null : h.id)} aria-expanded={expanded}
                    className="mt-3 inline-flex items-center gap-1 text-sm text-signal">
                    <ChevronDown className={clsx("h-4 w-4 transition-transform", expanded && "rotate-180")} aria-hidden />
                    {expanded ? "Hide details" : "Evidence and validation plan"}
                  </button>
                  {expanded && (
                    <div className="mt-4 grid gap-6 border-t border-line pt-4 lg:grid-cols-2">
                      <div className="space-y-4 text-sm">
                        <div><p className="text-xs text-ink-faint">Proposed change</p><p className="mt-1">{h.proposed_change}</p></div>
                        <div><p className="text-xs text-ink-faint">Uncertainty</p><p className="mt-1 text-ink-muted">{h.expected_impact.uncertainty_note}</p></div>
                        <div><p className="text-xs text-ink-faint">Cost rationale</p><p className="mt-1 text-ink-muted">{h.expected_impact.cost_rationale ?? h.estimated_cost}</p></div>
                        <div><p className="text-xs text-ink-faint">Validation method</p><p className="mt-1 text-ink-muted">{h.validation_method}</p></div>
                        {h.lessons_used.length > 0 && <div><p className="text-xs text-ink-faint">Lessons considered</p>
                          <ul className="mt-1 list-disc pl-4 text-ink-muted">{h.lessons_used.map((l) => <li key={l}>{l}</li>)}</ul></div>}
                        <AgentMark label="Written by the Growth Strategist" />
                      </div>
                      <div>
                        <p className="text-xs text-ink-faint">Evidence from the data (verified against the fact sheet)</p>
                        <table className="num mt-2 w-full text-sm">
                          <tbody>{h.evidence.map((e, i) => (
                            <tr key={i} className="border-b border-line/60">
                              <td className="py-1.5 text-ink-muted">{e.campaign_external_id === "BENCHMARK" ? "Portfolio median"
                                : e.campaign_external_id === "PORTFOLIO" ? "Portfolio" : e.campaign_external_id}{e.date ? `, ${e.date}` : ""}</td>
                              <td className="text-ink-muted">{metricLabel(e.metric)}</td>
                              <td className="text-right font-medium">{kpi(e.metric, e.value)}</td>
                            </tr>))}</tbody>
                        </table>
                        {h.status === "proposed" && (
                          <div className="mt-5">
                            <label className="label" htmlFor={`note-${h.id}`}>Reviewer note (optional)</label>
                            <textarea id={`note-${h.id}`} className="input" rows={2} value={notes[h.id] ?? ""}
                              onChange={(e) => setNotes({ ...notes, [h.id]: e.target.value })} />
                          </div>
                        )}
                      </div>
                    </div>
                  )}
                  {h.status === "proposed" && (
                    <div className="mt-4 flex flex-wrap justify-end gap-2">
                      <Button variant="ghost" loading={action.pending === h.id} onClick={() => review(h, false)}>
                        <X className="h-4 w-4" aria-hidden />Reject</Button>
                      <Button variant="primary" loading={action.pending === h.id} onClick={() => review(h, true)}>
                        <Check className="h-4 w-4" aria-hidden />Approve and create experiment</Button>
                    </div>
                  )}
                  {h.reviewer_note && <p className="mt-3 text-xs text-ink-faint">Reviewer note: {h.reviewer_note}</p>}
                </Panel>
              );
            })}
          </div>
        )}
      {toast && <Toast message={toast.msg} onClose={() => setToast(null)} />}
      {toast?.href && <Link href={toast.href} className="fixed bottom-20 right-5 z-50 text-sm text-signal">Open Experiment Hub</Link>}
    </>
  );
}
