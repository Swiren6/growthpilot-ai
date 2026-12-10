"use client";
import clsx from "clsx";
import { OctagonAlert, ShieldCheck } from "lucide-react";
import { useEffect, useState } from "react";
import { Badge, Button, ErrorState, LoadingBlock, PageHeader, Panel, Toast } from "@/components/ui";
import { useAction, useApi } from "@/hooks/useApi";
import { api, type EvalReport } from "@/lib/api";
import { timeAgo } from "@/lib/format";
import type { Autonomy } from "@/types";

const LEVELS = [
  { level: 1, name: "Suggest", detail: "Agents analyze and recommend. Nothing is executed." },
  { level: 2, name: "Human approval", detail: "Agents prepare experiments. You approve each one before it runs in simulation." },
  { level: 3, name: "Controlled autonomy", detail: "Allowed low-risk simulated actions run automatically within the limits below. Every action is logged." },
] as const;
const AUTO = [
  { key: "auto_approve_experiment", label: "Approve experiments automatically" },
  { key: "auto_run_simulation", label: "Run simulations automatically" },
  { key: "auto_evaluate_experiment", label: "Evaluate results automatically" },
];

export default function SettingsPage() {
  const s = useApi(() => api.autonomy());
  const [form, setForm] = useState<Autonomy | null>(null);
  useEffect(() => { if (s.data) setForm(s.data); }, [s.data]);
  const action = useAction();
  const [toast, setToast] = useState<string | null>(null);

  async function save(patch: Partial<Omit<Autonomy, "brand_voice">>, msg: string) {
    const r = await action.run("save", () => api.updateAutonomy(patch));
    if (r) { setForm(r); setToast(msg); await s.reload(); }
  }
  async function toggleStop() {
    if (!form) return;
    const r = await action.run("stop", () => api.emergencyStop(!form.emergency_stop));
    if (r) { setForm(r); setToast(r.emergency_stop ? "Emergency stop activated" : "Emergency stop released"); }
  }

  return (
    <>
      <PageHeader title="Settings" description="Control how much the agents may do on their own, check the evaluation suite and review the audit log." />
      {s.error ? <ErrorState error={s.error} onRetry={s.reload} /> : !form ? <LoadingBlock rows={5} /> : (
        <div className="space-y-6">
          {action.error && <ErrorState error={action.error} />}
          <Panel title="Autonomy level">
            <div className="grid gap-3 md:grid-cols-3" role="radiogroup" aria-label="Autonomy level">
              {LEVELS.map((l) => (
                <button key={l.level} role="radio" aria-checked={form.level === l.level}
                  onClick={() => save({ level: l.level }, `Autonomy set to level ${l.level}`)}
                  className={clsx("rounded-panel border p-4 text-left",
                    form.level === l.level ? "border-signal bg-signal-soft" : "border-line bg-panel-raised hover:border-line-strong")}>
                  <div className="flex items-center gap-2">
                    <span className="flex gap-0.5" aria-hidden>{[1, 2, 3].map((x) => (
                      <span key={x} className={clsx("h-3 w-1.5 rounded-sm", x <= l.level ? "bg-signal" : "bg-line-strong")} />))}</span>
                    <span className="font-medium">Level {l.level}: {l.name}</span>
                  </div>
                  <p className="mt-2 text-sm text-ink-muted">{l.detail}</p>
                </button>))}
            </div>
            <p className="mt-3 text-xs text-ink-faint">At every level, actions involving real money, real ad accounts or code written by a model are permanently disabled.</p>
          </Panel>

          <section className={clsx("flex flex-wrap items-center gap-4 rounded-panel border p-5",
            form.emergency_stop ? "border-bad bg-bad/10" : "border-line bg-panel")}>
            {form.emergency_stop ? <OctagonAlert className="h-8 w-8 text-bad" aria-hidden /> : <ShieldCheck className="h-8 w-8 text-good" aria-hidden />}
            <div className="flex-1">
              <h2 className="font-medium">{form.emergency_stop ? "Emergency stop is active" : "Emergency stop"}</h2>
              <p className="text-sm text-ink-muted">{form.emergency_stop
                ? "All approvals, simulations and automatic actions are blocked. Analysis and recommendations still work."
                : "Immediately halt every approval, simulation and automatic action."}</p>
            </div>
            <Button variant={form.emergency_stop ? "secondary" : "danger"} loading={action.pending === "stop"} onClick={toggleStop}>
              {form.emergency_stop ? "Release emergency stop" : "Activate emergency stop"}</Button>
          </section>

          <div className="grid gap-6 lg:grid-cols-2">
            <Panel title="Level 3 limits">
              <div className="space-y-4">
                <div><label className="label" htmlFor="max-exp">Automatic experiments per day</label>
                  <input id="max-exp" type="number" min={0} max={20} className="input w-32" value={form.max_auto_experiments_per_day}
                    onChange={(e) => setForm({ ...form, max_auto_experiments_per_day: Number(e.target.value) })} /></div>
                <div><label className="label" htmlFor="max-vis">Maximum simulated visitors per variant</label>
                  <input id="max-vis" type="number" min={200} max={5000000} className="input w-40" value={form.max_simulated_visitors_per_variant}
                    onChange={(e) => setForm({ ...form, max_simulated_visitors_per_variant: Number(e.target.value) })} /></div>
                <fieldset><legend className="label">Actions allowed without approval</legend>
                  {AUTO.map((a) => (
                    <label key={a.key} className="flex items-center gap-2 py-1 text-sm">
                      <input type="checkbox" className="accent-[#5B8CFF]" checked={form.allowed_auto_actions.includes(a.key)}
                        onChange={(e) => setForm({ ...form, allowed_auto_actions: e.target.checked
                          ? [...form.allowed_auto_actions, a.key] : form.allowed_auto_actions.filter((x) => x !== a.key) })} />
                      {a.label}</label>))}
                </fieldset>
                <Button variant="primary" loading={action.pending === "save"} onClick={() => save({
                  max_auto_experiments_per_day: form.max_auto_experiments_per_day,
                  max_simulated_visitors_per_variant: form.max_simulated_visitors_per_variant,
                  allowed_auto_actions: form.allowed_auto_actions }, "Limits saved")}>Save limits</Button>
              </div>
            </Panel>
            <Panel title="Language model">
              <dl className="grid grid-cols-[140px_1fr] gap-y-2 text-sm">
                <dt className="text-ink-muted">Provider</dt><dd><Badge tone={form.llm_provider === "mock" ? "warn" : "agent"}>{form.llm_provider}</Badge></dd>
                <dt className="text-ink-muted">Model</dt><dd>{form.llm_model}</dd>
              </dl>
              <p className="mt-4 text-sm text-ink-muted">The provider is set on the server with <code>LLM_PROVIDER</code> and an API key in the
                environment (anthropic, openai or openrouter). Keys stay on the server and are never sent to the browser. Without a key, a deterministic mock provider is used.</p>
            </Panel>
          </div>
          <EvalPanel />
          <AuditPanel />
        </div>
      )}
      {toast && <Toast message={toast} onClose={() => setToast(null)} />}
    </>
  );
}

function EvalPanel() {
  const latest = useApi(() => api.latestEvals());
  const action = useAction();
  const [report, setReport] = useState<EvalReport | null>(null);
  const r: EvalReport | null = report ?? (latest.data?.available ? latest.data : null);
  return (
    <Panel title="Agent evaluation suite" action={<Button variant="primary" loading={action.pending === "eval"}
      onClick={async () => { const x = await action.run("eval", api.runEvals); if (x) setReport(x); }}>Run evaluations</Button>}>
      {action.error && <ErrorState error={action.error} />}
      {!r ? <p className="text-sm text-ink-muted">No evaluation has been run yet. Run the suite to check KPI accuracy, schema validity,
        grounding, relevance, creative compliance, safety permissions and retrieval.</p> : (
        <>
          <p className="text-sm"><span className={clsx("font-medium", r.failed ? "text-bad" : "text-good")}>{r.passed} of {r.total} checks passed</span>
            <span className="text-ink-muted">, run {timeAgo(r.executed_at)} with the {r.provider} provider</span></p>
          <div className="mt-3 flex flex-wrap gap-2">{Object.entries(r.categories).map(([k, v]) => (
            <Badge key={k} tone={v.failed ? "bad" : "good"}>{k.replace(/_/g, " ")} {v.passed}/{v.passed + v.failed}</Badge>))}</div>
          <details className="mt-4"><summary className="cursor-pointer text-sm text-signal">Show all {r.total} results</summary>
            <div className="mt-2 max-h-80 overflow-auto"><table className="w-full text-sm"><tbody>{r.results.map((x) => (
              <tr key={x.test_name} className="border-b border-line/60">
                <td className="py-1.5 pr-3">{x.passed ? <span className="text-good">Pass</span> : <span className="text-bad">Fail</span>}</td>
                <td className="pr-3">{x.test_name}</td><td className="text-xs text-ink-muted">{x.failure_explanation}</td></tr>))}</tbody></table></div>
          </details>
        </>
      )}
    </Panel>
  );
}

function AuditPanel() {
  const [outcome, setOutcome] = useState("");
  const logs = useApi(() => api.auditLogs(`?page_size=30${outcome ? `&outcome=${outcome}` : ""}`), [outcome]);
  return (
    <Panel title="Audit log" action={<select className="input w-36" value={outcome} onChange={(e) => setOutcome(e.target.value)} aria-label="Filter audit log">
      <option value="">All outcomes</option><option value="denied">Denied</option><option value="executed">Executed</option><option value="allowed">Allowed</option></select>}>
      {logs.error ? <ErrorState error={logs.error} /> : !logs.data ? <LoadingBlock /> : logs.data.items.length === 0 ? <p className="text-sm text-ink-muted">No entries.</p> : (
        <div className="-mx-5 max-h-96 overflow-auto"><table className="w-full min-w-[640px] text-sm">
          <thead className="sticky top-0 bg-panel"><tr className="border-b border-line text-left text-xs text-ink-muted">
            <th className="py-2 pl-5 font-normal">When</th><th className="font-normal">Actor</th><th className="font-normal">Action</th>
            <th className="font-normal">Outcome</th><th className="pr-5 font-normal">Detail</th></tr></thead>
          <tbody>{logs.data.items.map((l) => (
            <tr key={l.id} className="border-b border-line/60">
              <td className="py-1.5 pl-5 text-ink-muted">{timeAgo(l.created_at)}</td><td>{l.actor}</td>
              <td>{l.action.replace(/_/g, " ")}</td><td><Badge>{l.outcome}</Badge></td>
              <td className="max-w-[320px] truncate pr-5 text-xs text-ink-faint">{String((l.details as { reason?: string })?.reason ?? "")}</td>
            </tr>))}</tbody></table></div>)}
    </Panel>
  );
}
