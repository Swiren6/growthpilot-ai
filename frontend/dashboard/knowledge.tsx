"use client";
import clsx from "clsx";
import { Search } from "lucide-react";
import { useState } from "react";
import { Badge, Button, EmptyState, ErrorState, LoadingBlock, PageHeader, Panel, Toast } from "@/components/ui";
import { useAction, useApi } from "@/hooks/useApi";
import { api } from "@/lib/api";
import { CHANNEL_LABEL, metricLabel, pct, timeAgo } from "@/lib/format";
import type { Lesson } from "@/types";

const TYPES = [
  { key: "", label: "All lessons" }, { key: "success", label: "Successful approaches" },
  { key: "failure", label: "Failed hypotheses" }, { key: "inconclusive", label: "Inconclusive tests" },
  { key: "insight", label: "Insights" }, { key: "feedback", label: "Reviewer feedback" },
  { key: "recommendation", label: "Recommendations" },
];

function LessonItem({ l }: { l: Lesson }) {
  const o = l.outcome as { decision?: string; relative_lift_pct?: number; p_value?: number } | null;
  return (
    <li className="border-b border-line/60 py-4 last:border-0">
      <div className="flex flex-wrap items-center gap-2">
        <Badge>{l.lesson_type}</Badge>
        <span className="text-xs text-ink-faint">
          {[l.channel && (CHANNEL_LABEL[l.channel] ?? l.channel), l.kpi && metricLabel(l.kpi), `source: ${l.source.replace("_", " ")}`,
            timeAgo(l.created_at)].filter(Boolean).join(", ")}
        </span>
        {l.relevance !== undefined && <span className="num text-xs text-signal">relevance {l.relevance.toFixed(2)}</span>}
      </div>
      <h3 className="mt-1.5 font-medium">{l.title}</h3>
      <p className="mt-1 max-w-3xl text-sm text-ink-muted">{l.content}</p>
      <div className="mt-2 flex flex-wrap items-center gap-3 text-xs text-ink-faint">
        {o?.decision && <span>Outcome: {o.decision.replace("_", " ")}, lift {pct(o.relative_lift_pct ?? null, 1)}, p = {o.p_value}</span>}
        <span>Used by the strategist {l.times_retrieved} time{l.times_retrieved === 1 ? "" : "s"}</span>
        {l.tags.map((t) => <span key={t} className="rounded bg-line px-1.5 py-0.5">{t}</span>)}
      </div>
    </li>
  );
}

export default function KnowledgePage() {
  const [type, setType] = useState("");
  const [query, setQuery] = useState("");
  const [submitted, setSubmitted] = useState("");
  const lessons = useApi(() => api.lessons(`?page_size=100${type ? `&lesson_type=${type}` : ""}`), [type]);
  const results = useApi(() => (submitted ? api.searchLessons(submitted) : Promise.resolve(null)), [submitted]);
  const history = useApi(() => api.experiments("?status=evaluated&page_size=20"));
  const [form, setForm] = useState({ title: "", content: "", lesson_type: "insight", channel: "", kpi: "", tags: "" });
  const action = useAction();
  const [toast, setToast] = useState<string | null>(null);

  async function add(e: React.FormEvent) {
    e.preventDefault();
    const r = await action.run("add", () => api.addLesson({
      title: form.title, content: form.content, lesson_type: form.lesson_type, channel: form.channel || undefined,
      kpi: form.kpi || undefined, tags: form.tags.split(",").map((t) => t.trim()).filter(Boolean),
    }));
    if (r) {
      setForm({ ...form, title: "", content: "", tags: "" });
      setToast("Lesson added");
      await lessons.reload();
    }
  }
  const counts = lessons.data?.counts_by_type ?? {};

  return (
    <>
      <PageHeader title="Knowledge Center"
        description="What the team has learned. Evaluated experiments and reviewer feedback land here, and the strategist retrieves relevant lessons before proposing new hypotheses." />
      <div className="grid gap-6 xl:grid-cols-[1fr_340px]">
        <div className="space-y-6">
          <Panel>
            <form onSubmit={(e) => { e.preventDefault(); setSubmitted(query.trim()); }} className="flex gap-2">
              <div className="relative flex-1">
                <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-ink-faint" aria-hidden />
                <input className="input pl-9" placeholder="Search lessons, e.g. landing page video leads" value={query}
                  onChange={(e) => setQuery(e.target.value)} aria-label="Search lessons" />
              </div>
              <Button type="submit" variant="primary">Search</Button>
              {submitted && <Button type="button" variant="ghost" onClick={() => { setQuery(""); setSubmitted(""); }}>Clear</Button>}
            </form>
            {submitted && (
              <div className="mt-4">
                <p className="text-sm text-ink-muted">Ranked by relevance (keyword match plus channel and KPI boosts).</p>
                {results.error ? <ErrorState error={results.error} /> : !results.data ? <LoadingBlock rows={2} /> :
                  results.data.results.length === 0 ? <p className="mt-3 text-sm">No lessons match &ldquo;{submitted}&rdquo;.</p> :
                    <ul>{results.data.results.map((l) => <LessonItem key={l.id} l={l} />)}</ul>}
              </div>
            )}
          </Panel>

          <Panel>
            <div className="-mt-1 mb-2 flex flex-wrap gap-1.5" role="group" aria-label="Filter lessons">
              {TYPES.map((t) => (
                <button key={t.key || "all"} onClick={() => setType(t.key)} aria-pressed={type === t.key}
                  className={clsx("rounded-control px-3 py-1.5 text-sm", type === t.key ? "bg-panel-raised text-ink" : "text-ink-muted hover:text-ink")}>
                  {t.label}{t.key && counts[t.key] ? <span className="num ml-1.5 text-ink-faint">{counts[t.key]}</span> : null}
                </button>))}
            </div>
            {lessons.error ? <ErrorState error={lessons.error} onRetry={lessons.reload} /> : !lessons.data ? <LoadingBlock rows={4} /> :
              lessons.data.items.length === 0 ? <EmptyState title="Nothing stored here yet">Evaluate an experiment or add a lesson manually.</EmptyState> :
                <ul>{lessons.data.items.map((l) => <LessonItem key={l.id} l={l} />)}</ul>}
          </Panel>
        </div>

        <div className="space-y-6">
          <Panel title="Add a lesson">
            <form onSubmit={add} className="space-y-3">
              <div><label className="label" htmlFor="l-title">Title</label>
                <input id="l-title" required minLength={3} className="input" value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} /></div>
              <div><label className="label" htmlFor="l-content">What happened, and what to do next time</label>
                <textarea id="l-content" required minLength={10} rows={4} className="input" value={form.content} onChange={(e) => setForm({ ...form, content: e.target.value })} /></div>
              <div className="grid grid-cols-2 gap-3">
                <div><label className="label" htmlFor="l-type">Type</label>
                  <select id="l-type" className="input" value={form.lesson_type} onChange={(e) => setForm({ ...form, lesson_type: e.target.value })}>
                    {TYPES.slice(1).map((t) => <option key={t.key} value={t.key}>{t.key}</option>)}</select></div>
                <div><label className="label" htmlFor="l-kpi">KPI</label>
                  <select id="l-kpi" className="input" value={form.kpi} onChange={(e) => setForm({ ...form, kpi: e.target.value })}>
                    <option value="">Any</option>{["ctr", "cpc", "cpl", "conversion_rate", "roas"].map((k) => <option key={k} value={k}>{metricLabel(k)}</option>)}</select></div>
              </div>
              <div><label className="label" htmlFor="l-channel">Channel</label>
                <select id="l-channel" className="input" value={form.channel} onChange={(e) => setForm({ ...form, channel: e.target.value })}>
                  <option value="">Any</option>{Object.entries(CHANNEL_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></div>
              <div><label className="label" htmlFor="l-tags">Tags (comma separated)</label>
                <input id="l-tags" className="input" value={form.tags} onChange={(e) => setForm({ ...form, tags: e.target.value })} /></div>
              {action.error && <ErrorState error={action.error} />}
              <Button type="submit" variant="primary" className="w-full" loading={action.pending === "add"}>Add lesson</Button>
            </form>
          </Panel>
          <Panel title="Previous experiments">
            {!history.data ? <LoadingBlock rows={2} /> : history.data.items.length === 0 ? <p className="text-sm text-ink-muted">No evaluated experiments yet.</p> : (
              <ul className="space-y-3 text-sm">{history.data.items.map((e) => (
                <li key={e.id}><div className="flex justify-between gap-2"><span className="line-clamp-2">{e.name}</span>
                  <Badge>{e.evaluation?.stats.decision ?? e.status}</Badge></div></li>))}</ul>)}
          </Panel>
        </div>
      </div>
      {toast && <Toast message={toast} onClose={() => setToast(null)} />}
    </>
  );
}
