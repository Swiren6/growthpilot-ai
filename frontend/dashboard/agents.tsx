"use client";
import clsx from "clsx";
import { BarChart3, FlaskConical, Lightbulb, PenLine, Play, X } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { AgentMark, Badge, Button, EmptyState, ErrorState, LoadingBlock, PageHeader, Panel, Toast } from "@/components/ui";
import { useAction, useApi } from "@/hooks/useApi";
import { api } from "@/lib/api";
import { timeAgo } from "@/lib/format";
import type { AgentInfo } from "@/types";

const META: Record<string, { title: string; icon: typeof BarChart3; consumes: string; produces: string }> = {
  analyst: { title: "Campaign Analyst", icon: BarChart3, consumes: "Campaign metrics and deterministic KPIs",
    produces: "Diagnosis, problems and opportunities, each backed by numbers from the data" },
  strategist: { title: "Growth Strategist", icon: Lightbulb, consumes: "Analyst findings and past lessons",
    produces: "Three hypotheses ranked by ICE score" },
  creative: { title: "Creative Agent", icon: PenLine, consumes: "A brief, the brand voice and the hypothesis being tested",
    produces: "Hooks, headlines, CTAs, ad copy and landing page copy" },
  evaluator: { title: "Experiment Evaluator", icon: FlaskConical, consumes: "Simulated results and statistical tests",
    produces: "Evaluation report and a lesson for the knowledge base" },
};

export default function AgentsPage() {
  const agents = useApi(() => api.agents());
  const [filter, setFilter] = useState("");
  const [page, setPage] = useState(1);
  const runs = useApi(() => api.runs(`?page=${page}&page_size=15${filter ? `&agent=${filter}` : ""}`), [filter, page]);
  const [openRun, setOpenRun] = useState<string | null>(null);
  const action = useAction();
  const [toast, setToast] = useState<string | null>(null);

  async function trigger(name: string) {
    const fn = name === "analyst" ? api.analyze : name === "strategist" ? api.hypothesize : null;
    if (!fn) return;
    const r = await action.run(name, fn);
    if (r) {
      setToast(`${META[name].title} finished: ${r.run.output_summary ?? r.run.status}`);
      await Promise.all([agents.reload(), runs.reload()]);
    }
  }

  return (
    <>
      <PageHeader title="AI Agent Center"
        description="Four specialized agents work as a growth team. Every run is logged with its inputs, outputs, model and prompt version."
        actions={agents.data && <Badge tone={agents.data.provider === "mock" ? "warn" : "agent"}>
          Provider: {agents.data.provider} ({agents.data.model})</Badge>} />
      {action.error && <div className="mb-4"><ErrorState error={action.error} /></div>}
      {agents.error ? <ErrorState error={agents.error} onRetry={agents.reload} /> : !agents.data ? <LoadingBlock rows={4} /> : (
        <div className="grid gap-4 md:grid-cols-2">
          {agents.data.agents.map((a) => <AgentCard key={a.name} agent={a} pending={action.pending === a.name}
            onRun={() => trigger(a.name)} />)}
        </div>
      )}

      <Panel className="mt-6" title="Execution history" action={
        <select className="input w-44" value={filter} onChange={(e) => { setFilter(e.target.value); setPage(1); }}
          aria-label="Filter runs by agent">
          <option value="">All agents</option>
          {Object.entries(META).map(([k, v]) => <option key={k} value={k}>{v.title}</option>)}
        </select>}>
        {runs.error ? <ErrorState error={runs.error} onRetry={runs.reload} /> : !runs.data ? <LoadingBlock /> :
          runs.data.items.length === 0 ? <EmptyState title="No runs yet">Run an agent above to see its log here.</EmptyState> : (
            <>
              <div className="-mx-5 overflow-x-auto">
                <table className="w-full min-w-[760px] text-sm">
                  <thead><tr className="border-b border-line text-left text-xs text-ink-muted">
                    <th className="py-2 pl-5 font-normal">Agent</th><th className="font-normal">Status</th>
                    <th className="font-normal">Input</th><th className="font-normal">Output</th>
                    <th className="font-normal">Level</th><th className="font-normal">Duration</th><th className="pr-5 font-normal">When</th>
                  </tr></thead>
                  <tbody>{runs.data.items.map((r) => (
                    <tr key={r.id} className="cursor-pointer border-b border-line/60 hover:bg-panel-hover"
                      onClick={() => setOpenRun(r.id)} tabIndex={0} onKeyDown={(e) => e.key === "Enter" && setOpenRun(r.id)}>
                      <td className="py-2.5 pl-5 font-medium">{META[r.agent_name]?.title ?? r.agent_name}</td>
                      <td><Badge>{r.status}</Badge></td>
                      <td className="max-w-[220px] truncate pr-3 text-ink-muted">{r.input_summary}</td>
                      <td className="max-w-[280px] truncate pr-3 text-ink-muted">{r.output_summary ?? r.error}</td>
                      <td className="num">{r.autonomy_level}</td>
                      <td className="num text-ink-muted">{r.duration_ms != null ? `${r.duration_ms} ms` : "n/a"}</td>
                      <td className="pr-5 text-ink-muted">{timeAgo(r.created_at)}</td>
                    </tr>))}</tbody>
                </table>
              </div>
              <div className="mt-4 flex items-center justify-between text-sm text-ink-muted">
                <span>{runs.data.total} runs</span>
                <div className="flex gap-2">
                  <Button variant="ghost" disabled={page === 1} onClick={() => setPage(page - 1)}>Previous</Button>
                  <Button variant="ghost" disabled={page * 15 >= runs.data.total} onClick={() => setPage(page + 1)}>Next</Button>
                </div>
              </div>
            </>
          )}
      </Panel>
      {openRun && <RunDrawer id={openRun} onClose={() => setOpenRun(null)} />}
      {toast && <Toast message={toast} onClose={() => setToast(null)} />}
    </>
  );
}

function AgentCard({ agent, onRun, pending }: { agent: AgentInfo; onRun: () => void; pending: boolean }) {
  const m = META[agent.name];
  const Icon = m.icon;
  const total = Object.values(agent.run_counts).reduce((a, b) => a + b, 0);
  return (
    <Panel tone="raised">
      <div className="flex items-start gap-4">
        <div className="rounded-control bg-agent-soft p-2.5 text-agent"><Icon className="h-5 w-5" aria-hidden /></div>
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <h3 className="font-medium">{m.title}</h3>
            <Badge tone={pending ? "agent" : "neutral"}>{pending ? "running" : agent.status}</Badge>
          </div>
          <dl className="mt-3 grid gap-2 text-sm">
            <div><dt className="text-xs text-ink-faint">Reads</dt><dd className="text-ink-muted">{m.consumes}</dd></div>
            <div><dt className="text-xs text-ink-faint">Returns</dt><dd className="text-ink-muted">{m.produces}</dd></div>
          </dl>
          <p className="mt-3 text-xs text-ink-faint">
            Last run {timeAgo(agent.last_run?.created_at)}
            {agent.last_run && <> ({agent.last_run.status})</>}, {total} runs total, output schema {agent.output_schema}
          </p>
        </div>
      </div>
      <div className="mt-4 flex justify-end">
        {agent.name === "analyst" || agent.name === "strategist" ? (
          <Button variant="agent" loading={pending} onClick={onRun}><Play className="h-4 w-4" aria-hidden />
            {agent.name === "analyst" ? "Run analysis" : "Generate hypotheses"}</Button>
        ) : agent.name === "creative" ? (
          <Link href="/creative"><Button>Open Creative Studio</Button></Link>
        ) : (
          <Link href="/experiments"><Button>Evaluate in Experiment Hub</Button></Link>
        )}
      </div>
    </Panel>
  );
}

function RunDrawer({ id, onClose }: { id: string; onClose: () => void }) {
  const { data: r, error } = useApi(() => api.run(id), [id]);
  const [tab, setTab] = useState<"logs" | "output" | "input">("logs");
  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-black/50" onClick={onClose}>
      <aside role="dialog" aria-modal="true" aria-label="Agent run detail" onClick={(e) => e.stopPropagation()}
        className="h-full w-full max-w-2xl overflow-y-auto border-l border-line bg-navy-deep p-6">
        <div className="flex items-start justify-between">
          <div>
            <h2 className="text-lg font-medium">{r ? META[r.agent_name]?.title : "Agent run"}</h2>
            {r && <p className="mt-1 text-xs text-ink-faint">{r.provider} / {r.model}, prompt v{r.prompt_version},
              {" "}autonomy level {r.autonomy_level}, {r.duration_ms} ms</p>}
          </div>
          <button onClick={onClose} aria-label="Close"><X className="h-5 w-5" /></button>
        </div>
        {error && <div className="mt-4"><ErrorState error={error} /></div>}
        {!r ? <div className="mt-6"><LoadingBlock /></div> : (
          <>
            <div className="mt-4 space-y-2 text-sm">
              <p><span className="text-ink-faint">Input:</span> {r.input_summary}</p>
              <p><span className="text-ink-faint">Output:</span> {r.output_summary ?? "none"}</p>
              {r.error && <p className="text-bad">Error: {r.error}</p>}
              <AgentMark />
            </div>
            <div className="mt-5 flex gap-1 border-b border-line" role="tablist">
              {(["logs", "output", "input"] as const).map((t) => (
                <button key={t} role="tab" aria-selected={tab === t} onClick={() => setTab(t)}
                  className={clsx("px-3 py-2 text-sm capitalize", tab === t ? "border-b-2 border-signal text-ink" : "text-ink-muted")}>{t}</button>))}
            </div>
            {tab === "logs" ? (
              <ol className="mt-4 space-y-2 text-sm">{r.logs.map((l, i) => (
                <li key={i} className="flex gap-3">
                  <span className="num w-16 shrink-0 text-right text-xs text-ink-faint">{l.t_ms} ms</span>
                  <span className={clsx(l.level === "error" ? "text-bad" : l.level === "warning" ? "text-warn" : "text-ink-muted")}>
                    {l.message}{l.data && <span className="ml-1 text-xs text-ink-faint">{JSON.stringify(l.data).slice(0, 160)}</span>}</span>
                </li>))}</ol>
            ) : (
              <pre className="mt-4 max-h-[60vh] overflow-auto rounded-panel border border-line bg-panel p-4 text-xs leading-relaxed text-ink-muted">
                {JSON.stringify(tab === "output" ? r.output : r.input, null, 2)}</pre>
            )}
          </>
        )}
      </aside>
    </div>
  );
}
