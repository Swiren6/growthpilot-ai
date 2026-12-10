"use client";
import clsx from "clsx";
import { ArrowDown, ArrowUp, Trash2, Upload, X } from "lucide-react";
import Link from "next/link";
import { useRef, useState } from "react";
import { BarCompare, C, TrendChart } from "@/components/charts";
import {
  Badge, Button, EmptyState, ErrorState, LoadingBlock, PageHeader, Panel, Stat, SyntheticNote, Toast,
} from "@/components/ui";
import { useAction, useApi } from "@/hooks/useApi";
import { api } from "@/lib/api";
import { CHANNEL_LABEL, count, kpi, metricLabel, money, pct, shortDate } from "@/lib/format";
import type { Campaign, UploadReport } from "@/types";

const COLUMNS: { key: string; label: string; numeric?: boolean }[] = [
  { key: "name", label: "Campaign" }, { key: "channel", label: "Channel" },
  { key: "spend", label: "Spend", numeric: true }, { key: "ctr", label: "CTR", numeric: true },
  { key: "cpc", label: "CPC", numeric: true }, { key: "cpl", label: "CPL", numeric: true },
  { key: "conversion_rate", label: "Conv. rate", numeric: true }, { key: "roas", label: "ROAS", numeric: true },
];

export function UploadPanel({ onDone }: { onDone: () => void }) {
  const input = useRef<HTMLInputElement>(null);
  const [report, setReport] = useState<UploadReport | null>(null);
  const [drag, setDrag] = useState(false);
  const action = useAction();

  async function send(file: File | undefined) {
    if (!file) return;
    if (!file.name.toLowerCase().endsWith(".csv")) {
      setReport(null);
      action.clearError();
      return action.run("upload", () => Promise.reject(new Error("Choose a .csv file.")));
    }
    const r = await action.run("upload", () => api.upload(file));
    if (r) {
      setReport(r);
      onDone();
    }
    if (input.current) input.current.value = "";
  }

  const details = action.error?.details as UploadReport | undefined;
  return (
    <Panel title="Upload campaign data">
      <div
        onDragOver={(e) => { e.preventDefault(); setDrag(true); }}
        onDragLeave={() => setDrag(false)}
        onDrop={(e) => { e.preventDefault(); setDrag(false); void send(e.dataTransfer.files[0]); }}
        className={clsx("flex flex-wrap items-center gap-4 rounded-panel border border-dashed px-5 py-4",
          drag ? "border-signal bg-signal-soft" : "border-line-strong")}
      >
        <Upload className="h-5 w-5 shrink-0 text-ink-faint" aria-hidden />
        <div className="min-w-[240px] flex-1">
          <p className="text-sm">Drop a CSV here or choose a file. One row per campaign per day, up to 5 MB.</p>
          <p className="mt-1 text-xs text-ink-faint">
            Required columns: campaign_name, date, impressions, clicks, spend, leads, conversions, revenue.
            Optional: campaign_id, channel, objective. Try <code>backend/data/sample_upload.csv</code>.
          </p>
        </div>
        <Button variant="primary" loading={action.pending === "upload"} onClick={() => input.current?.click()}>
          Choose file
        </Button>
        <input ref={input} type="file" accept=".csv,text/csv" className="sr-only" aria-label="Campaign CSV file"
          onChange={(e) => void send(e.target.files?.[0])} />
      </div>
      {action.error && (
        <div className="mt-4 space-y-2"><ErrorState error={action.error} />
          {details?.errors?.length ? <ul className="max-h-40 overflow-auto text-xs text-ink-muted">
            {details.errors.map((e) => <li key={e.line}>Line {e.line}: {e.error}</li>)}</ul> : null}
        </div>
      )}
      {report && (
        <div className="mt-4 rounded-panel border border-good/40 bg-good/5 p-4 text-sm" role="status">
          <p className="font-medium text-good">Imported {report.rows_imported} rows</p>
          <p className="mt-1 text-ink-muted">{report.campaigns_created} new campaigns, {report.campaigns_updated} updated,
            {" "}{report.rows_rejected} rows rejected.</p>
          {report.errors.length > 0 && <ul className="mt-2 text-xs text-ink-muted">
            {report.errors.slice(0, 5).map((e) => <li key={e.line}>Line {e.line}: {e.error}</li>)}</ul>}
          {report.warnings.map((w) => <p key={w} className="mt-1 text-xs text-warn">{w}</p>)}
        </div>
      )}
    </Panel>
  );
}

export default function CampaignsPage() {
  const [channel, setChannel] = useState("");
  const [search, setSearch] = useState("");
  const [sort, setSort] = useState("spend");
  const [order, setOrder] = useState<"asc" | "desc">("desc");
  const [selected, setSelected] = useState<string[]>([]);
  const [confirmDelete, setConfirmDelete] = useState<Campaign | null>(null);
  const [toast, setToast] = useState<string | null>(null);
  const q = `?sort=${sort}&order=${order}&page_size=200${channel ? `&channel=${channel}` : ""}${search ? `&search=${encodeURIComponent(search)}` : ""}`;
  const list = useApi(() => api.campaigns(q), [q]);
  const channels = useApi(() => api.channels());
  const del = useAction();

  function toggleSort(key: string) {
    if (sort === key) setOrder(order === "asc" ? "desc" : "asc");
    else { setSort(key); setOrder(key === "name" || key === "channel" ? "asc" : "desc"); }
  }
  function toggleSelect(id: string) {
    setSelected((s) => s.includes(id) ? s.filter((x) => x !== id) : s.length >= 4 ? s : [...s, id]);
  }
  async function doDelete(c: Campaign) {
    await del.run("delete", () => api.deleteCampaign(c.id));
    setConfirmDelete(null);
    setSelected((s) => s.filter((x) => x !== c.id));
    setToast(`Deleted ${c.name}`);
    await list.reload();
  }

  const compared = (list.data?.items ?? []).filter((c) => selected.includes(c.id));

  return (
    <>
      <PageHeader title="Campaigns" description={<>Every campaign with KPIs calculated from its daily metrics. <SyntheticNote className="ml-1 align-middle" /></>} />
      <div className="space-y-6">
        <UploadPanel onDone={() => { void list.reload(); void channels.reload(); }} />

        <Panel title={`All campaigns${list.data ? ` (${list.data.total})` : ""}`}>
          <div className="mb-4 flex flex-wrap gap-3">
            <input className="input max-w-xs" placeholder="Search by name or ID" value={search}
              onChange={(e) => setSearch(e.target.value)} aria-label="Search campaigns" />
            <select className="input max-w-[180px]" value={channel} onChange={(e) => setChannel(e.target.value)}
              aria-label="Filter by channel">
              <option value="">All channels</option>
              {channels.data?.map((c) => <option key={c} value={c}>{CHANNEL_LABEL[c] ?? c}</option>)}
            </select>
            <p className="ml-auto self-center text-xs text-ink-faint">Select up to 4 campaigns to compare.</p>
          </div>
          {list.error ? <ErrorState error={list.error} onRetry={list.reload} /> : list.loading && !list.data ? <LoadingBlock rows={6} /> :
            !list.data?.items.length ? <EmptyState title="No campaigns match">Clear the filters or upload a CSV.</EmptyState> : (
              <div className="-mx-5 overflow-x-auto">
                <table className="w-full min-w-[860px] text-sm">
                  <thead>
                    <tr className="border-b border-line text-left text-xs text-ink-muted">
                      <th className="w-10 pl-5"><span className="sr-only">Compare</span></th>
                      {COLUMNS.map((c) => (
                        <th key={c.key} className={clsx("py-2 pr-4 font-normal", c.numeric && "text-right")}
                          aria-sort={sort === c.key ? (order === "asc" ? "ascending" : "descending") : "none"}>
                          <button onClick={() => toggleSort(c.key)} className="inline-flex items-center gap-1 hover:text-ink">
                            {c.label}
                            {sort === c.key && (order === "asc" ? <ArrowUp className="h-3 w-3" /> : <ArrowDown className="h-3 w-3" />)}
                          </button>
                        </th>
                      ))}
                      <th className="pr-5"><span className="sr-only">Actions</span></th>
                    </tr>
                  </thead>
                  <tbody className="num">
                    {list.data.items.map((c) => (
                      <tr key={c.id} className={clsx("border-b border-line/60 hover:bg-panel-hover",
                        selected.includes(c.id) && "bg-signal-soft")}>
                        <td className="pl-5"><input type="checkbox" checked={selected.includes(c.id)}
                          onChange={() => toggleSelect(c.id)} aria-label={`Compare ${c.name}`} className="accent-[#5B8CFF]" /></td>
                        <td className="py-2.5 pr-4">
                          <Link href={`/campaigns/${c.id}`} className="font-medium hover:text-signal">{c.name}</Link>
                          <span className="ml-2 text-xs text-ink-faint">{c.external_id}</span>
                        </td>
                        <td className="pr-4 text-ink-muted">{CHANNEL_LABEL[c.channel] ?? c.channel}</td>
                        <td className="pr-4 text-right">{money(c.totals?.spend, true)}</td>
                        <td className="pr-4 text-right">{pct(c.kpis?.ctr)}</td>
                        <td className="pr-4 text-right">{money(c.kpis?.cpc)}</td>
                        <td className="pr-4 text-right">{money(c.kpis?.cpl)}</td>
                        <td className="pr-4 text-right">{pct(c.kpis?.conversion_rate)}</td>
                        <td className={clsx("pr-4 text-right font-medium",
                          (c.kpis?.roas ?? 0) < 1 ? "text-bad" : (c.kpis?.roas ?? 0) > 5 ? "text-good" : "")}>
                          {kpi("roas", c.kpis?.roas)}</td>
                        <td className="pr-5 text-right">
                          <button onClick={() => setConfirmDelete(c)} className="text-ink-faint hover:text-bad"
                            aria-label={`Delete ${c.name}`}><Trash2 className="h-4 w-4" /></button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
        </Panel>

        {compared.length >= 2 && <Comparison campaigns={compared} onClear={() => setSelected([])} />}
      </div>

      {confirmDelete && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4" role="dialog" aria-modal="true"
          aria-labelledby="del-title">
          <div className="w-full max-w-md rounded-panel border border-line bg-panel-raised p-5">
            <h2 id="del-title" className="font-medium">Delete {confirmDelete.name}?</h2>
            <p className="mt-2 text-sm text-ink-muted">This removes the campaign and all of its daily metrics. Hypotheses and
              experiments that reference it are kept.</p>
            <div className="mt-5 flex justify-end gap-2">
              <Button variant="ghost" onClick={() => setConfirmDelete(null)}>Keep campaign</Button>
              <Button variant="danger" loading={del.pending === "delete"} onClick={() => doDelete(confirmDelete)}>Delete campaign</Button>
            </div>
          </div>
        </div>
      )}
      {toast && <Toast message={toast} onClose={() => setToast(null)} />}
    </>
  );
}

function Comparison({ campaigns, onClear }: { campaigns: Campaign[]; onClear: () => void }) {
  const metrics = ["spend", "ctr", "cpc", "cpl", "conversion_rate", "roas", "click_to_lead_rate", "lead_to_conversion_rate"];
  const value = (c: Campaign, m: string) =>
    m === "spend" ? c.totals?.spend : m in (c.funnel ?? {}) ? (c.funnel as Record<string, number | null>)[m]
      : (c.kpis as Record<string, number | null> | null | undefined)?.[m];
  const palette = [C.signal, C.agent, C.good, C.warn];
  return (
    <Panel title="Campaign comparison" action={<Button variant="ghost" onClick={onClear}><X className="h-4 w-4" />Clear</Button>}>
      <div className="grid gap-6 lg:grid-cols-[1fr_1fr]">
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead><tr className="text-left text-xs text-ink-muted"><th className="py-1 font-normal">Metric</th>
              {campaigns.map((c, i) => <th key={c.id} className="py-1 text-right font-normal">
                <span className="mr-1.5 inline-block h-2 w-2 rounded-full" style={{ background: palette[i] }} />{c.external_id}</th>)}</tr></thead>
            <tbody className="num">{metrics.map((m) => (
              <tr key={m} className="border-t border-line"><td className="py-1.5 text-ink-muted">{metricLabel(m)}</td>
                {campaigns.map((c) => <td key={c.id} className="text-right">{kpi(m, value(c, m) ?? null)}</td>)}</tr>))}</tbody>
          </table>
        </div>
        <BarCompare xKey="metric" height={260}
          data={["ctr", "conversion_rate", "roas"].map((m) => ({ metric: metricLabel(m),
            ...Object.fromEntries(campaigns.map((c) => [c.external_id, value(c, m) ?? 0])) }))}
          series={campaigns.map((c, i) => ({ key: c.external_id, name: c.name, color: palette[i] }))} />
      </div>
    </Panel>
  );
}

export function CampaignDetailPage({ id }: { id: string }) {
  const { data: c, error, loading, reload } = useApi(() => api.campaign(id), [id]);
  if (error) return <ErrorState error={error} onRetry={reload} />;
  if (loading || !c) return <LoadingBlock rows={8} />;
  return (
    <>
      <PageHeader title={c.name}
        description={<>{c.external_id}, {CHANNEL_LABEL[c.channel] ?? c.channel}, {c.objective}
          {c.start_date && <>, {shortDate(c.start_date)} to {shortDate(c.end_date ?? c.start_date)}</>}
          {c.is_synthetic && <SyntheticNote className="ml-2 align-middle" />}</>}
        actions={<Link href="/campaigns"><Button variant="ghost">Back to campaigns</Button></Link>} />
      <div className="space-y-6">
        <Panel>
          <div className="grid grid-cols-2 gap-5 sm:grid-cols-4 lg:grid-cols-8">
            <Stat label="Spend" value={money(c.totals?.spend, true)} />
            <Stat label="Revenue" value={money(c.totals?.revenue, true)} />
            <Stat label="Clicks" value={count(c.totals?.clicks, true)} />
            <Stat label="CTR" value={pct(c.kpis?.ctr)} />
            <Stat label="CPC" value={money(c.kpis?.cpc)} />
            <Stat label="CPL" value={money(c.kpis?.cpl)} />
            <Stat label="Conversion rate" value={pct(c.kpis?.conversion_rate)} />
            <Stat label="ROAS" value={kpi("roas", c.kpis?.roas)} />
          </div>
        </Panel>
        <Panel title="Funnel">
          <Funnel totals={c.totals!} />
        </Panel>
        <div className="grid gap-6 xl:grid-cols-2">
          <Panel title="Spend and revenue">
            <TrendChart data={c.daily as unknown as Record<string, unknown>[]} xKey="date" xFormat={shortDate} area series={[
              { key: "revenue", name: "Revenue", color: C.good, format: (v) => money(v, true) },
              { key: "spend", name: "Spend", color: C.signal, format: (v) => money(v, true) }]} />
          </Panel>
          <Panel title="CTR and conversion rate">
            <TrendChart data={c.daily as unknown as Record<string, unknown>[]} xKey="date" xFormat={shortDate} series={[
              { key: "ctr", name: "CTR", color: C.signal, format: (v) => pct(v) },
              { key: "conversion_rate", name: "Conversion rate", color: C.warn, axis: "right", format: (v) => pct(v) }]} />
          </Panel>
        </div>
        <Panel title="Daily metrics">
          <div className="-mx-5 max-h-96 overflow-auto">
            <table className="num w-full min-w-[720px] text-sm">
              <thead className="sticky top-0 bg-panel"><tr className="border-b border-line text-right text-xs text-ink-muted">
                {["Date", "Impressions", "Clicks", "Spend", "Leads", "Conversions", "Revenue", "CTR", "ROAS"].map((h, i) =>
                  <th key={h} className={clsx("py-2 pr-5 font-normal", i === 0 && "pl-5 text-left")}>{h}</th>)}</tr></thead>
              <tbody>{[...c.daily].reverse().map((d) => (
                <tr key={d.date} className="border-b border-line/50 text-right">
                  <td className="py-1.5 pl-5 text-left">{d.date}</td><td className="pr-5">{count(d.impressions)}</td>
                  <td className="pr-5">{count(d.clicks)}</td><td className="pr-5">{money(d.spend)}</td><td className="pr-5">{d.leads}</td>
                  <td className="pr-5">{d.conversions}</td><td className="pr-5">{money(d.revenue)}</td>
                  <td className="pr-5">{pct(d.ctr)}</td><td className="pr-5">{kpi("roas", d.roas)}</td>
                </tr>))}</tbody>
            </table>
          </div>
        </Panel>
      </div>
    </>
  );
}

function Funnel({ totals }: { totals: { impressions: number; clicks: number; leads: number; conversions: number } }) {
  const steps = [
    { label: "Impressions", v: totals.impressions }, { label: "Clicks", v: totals.clicks },
    { label: "Leads", v: totals.leads }, { label: "Conversions", v: totals.conversions },
  ];
  return (
    <div className="grid gap-3 sm:grid-cols-4">
      {steps.map((s, i) => {
        const rate = i === 0 ? null : steps[i - 1].v ? (s.v / steps[i - 1].v) * 100 : null;
        return (
          <div key={s.label}>
            <p className="text-sm text-ink-muted">{s.label}</p>
            <p className="num text-lg font-semibold">{count(s.v)}</p>
            <div className="mt-2 h-1.5 rounded bg-line"><div className="h-1.5 rounded bg-signal"
              style={{ width: `${Math.max(2, (Math.log10(s.v + 1) / Math.log10(steps[0].v + 1)) * 100)}%` }} /></div>
            {rate !== null && <p className="num mt-1 text-xs text-ink-faint">{pct(rate)} of {steps[i - 1].label.toLowerCase()}</p>}
          </div>
        );
      })}
      <p className="text-xs text-ink-faint sm:col-span-4"><Badge tone="neutral">log scale</Badge> Bar length uses a log scale so later stages stay visible.</p>
    </div>
  );
}
