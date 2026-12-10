"use client";
import clsx from "clsx";
import { Copy, PenLine } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { AgentMark, Badge, Button, EmptyState, ErrorState, PageHeader, Panel, Toast } from "@/components/ui";
import { useAction, useApi } from "@/hooks/useApi";
import { api } from "@/lib/api";
import type { BrandVoice, Creative } from "@/types";

export const DEFAULT_VOICE: BrandVoice = {
  product: "Brightdesk", audience: "small agency owners", tone: "confident, clear and helpful",
  value_proposition: "plan client work without spreadsheet chaos", banned_words: ["guaranteed", "risk-free", "best ever"],
  must_include: [], reading_level: "plain English",
};
const CLAIMS = ["guaranteed", "100%", "#1", "risk-free", "best ever", "no risk"];

/** Client-side mirror of the backend compliance rules, so edits are re-checked live. */
export function checkCopy(c: Creative, voice: BrandVoice): string[] {
  const texts: [string, string][] = [
    ...c.hooks.map((t, i) => [`Hook ${i + 1}`, t] as [string, string]),
    ...c.headlines.map((t, i) => [`Headline ${i + 1}`, t] as [string, string]),
    ...c.ctas.map((t, i) => [`CTA ${i + 1}`, t] as [string, string]),
    ...c.ad_copies.flatMap((a, i) => [[`Ad ${i + 1} headline`, a.headline], [`Ad ${i + 1} body`, a.body], [`Ad ${i + 1} CTA`, a.cta]] as [string, string][]),
    ["Landing headline", c.landing_page.headline], ["Landing subheadline", c.landing_page.subheadline],
  ];
  const issues: string[] = [];
  for (const [field, text] of texts) {
    const low = text.toLowerCase();
    for (const w of voice.banned_words) if (w && low.includes(w.toLowerCase())) issues.push(`${field} uses the banned word "${w}"`);
    for (const w of CLAIMS) if (low.includes(w) && !voice.banned_words.includes(w)) issues.push(`${field} makes an unverifiable claim ("${w}")`);
    const f = field.toLowerCase();
    if (f.includes("headline") && !f.includes("sub") && text.length > 60) issues.push(`${field} is ${text.length} characters (aim for 60 or fewer)`);
    if (f.includes("cta") && text.length > 25) issues.push(`${field} is longer than 25 characters`);
  }
  const all = texts.map((t) => t[1].toLowerCase()).join(" ");
  for (const m of voice.must_include) if (m && !all.includes(m.toLowerCase())) issues.push(`Missing the required phrase "${m}"`);
  return issues;
}

function ListEditor({ label, items, onChange, max }: { label: string; items: string[]; onChange: (v: string[]) => void; max?: number }) {
  return (
    <div>
      <p className="mb-2 text-sm font-medium">{label}</p>
      <div className="space-y-2">{items.map((t, i) => (
        <div key={i} className="flex items-center gap-2">
          <input className="input" value={t} aria-label={`${label} ${i + 1}`}
            onChange={(e) => onChange(items.map((x, j) => (j === i ? e.target.value : x)))} />
          {max && <span className={clsx("num w-8 text-right text-xs", t.length > max ? "text-warn" : "text-ink-faint")}>{t.length}</span>}
        </div>))}</div>
    </div>
  );
}

export default function CreativePage() {
  const settings = useApi(() => api.autonomy());
  const hyps = useApi(() => api.hypotheses("?page_size=30"));
  const [voice, setVoice] = useState<BrandVoice>(DEFAULT_VOICE);
  const [brief, setBrief] = useState("Spring campaign for agencies that juggle many client projects.");
  const [hypothesisId, setHypothesisId] = useState("");
  const [copy, setCopy] = useState<Creative | null>(null);
  const [serverCheck, setServerCheck] = useState<{ compliant: boolean } | null>(null);
  const action = useAction();
  const [toast, setToast] = useState<string | null>(null);

  useEffect(() => {
    const bv = settings.data?.brand_voice;
    if (bv && Object.keys(bv).length) setVoice({ ...DEFAULT_VOICE, ...bv } as BrandVoice);
  }, [settings.data]);

  const issues = useMemo(() => (copy ? checkCopy(copy, voice) : []), [copy, voice]);

  async function generate() {
    const r = await action.run("gen", () => api.creative({ brief, brand_voice: voice, hypothesis_id: hypothesisId || undefined }));
    if (r) { setCopy(r.output.creative); setServerCheck(r.output.compliance); }
  }
  async function saveVoice() {
    const r = await action.run("voice", () => api.updateAutonomy({ brand_voice: voice }));
    if (r) setToast("Brand voice saved as the default");
  }
  const list = (s: string) => s.split(",").map((x) => x.trim()).filter(Boolean);

  return (
    <>
      <PageHeader title="Creative Studio" description="Generate hooks, headlines, CTAs and ad copy in your brand voice. Everything stays editable, and edits are re-checked against your rules as you type." />
      <div className="grid gap-6 xl:grid-cols-[380px_1fr]">
        <div className="space-y-4">
          <Panel title="Brief">
            <label className="label" htmlFor="brief">What is this campaign for?</label>
            <textarea id="brief" rows={4} className="input" value={brief} onChange={(e) => setBrief(e.target.value)} />
            <label className="label mt-4" htmlFor="hyp">Hypothesis being tested (optional)</label>
            <select id="hyp" className="input" value={hypothesisId} onChange={(e) => setHypothesisId(e.target.value)}>
              <option value="">None</option>
              {hyps.data?.items.map((h) => <option key={h.id} value={h.id}>{h.title}</option>)}
            </select>
            <Button variant="agent" className="mt-4 w-full" loading={action.pending === "gen"} disabled={brief.trim().length < 5}
              onClick={generate}><PenLine className="h-4 w-4" aria-hidden />{copy ? "Generate new variants" : "Generate copy"}</Button>
          </Panel>
          <Panel title="Brand voice" action={<Button variant="ghost" loading={action.pending === "voice"} onClick={saveVoice}>Save as default</Button>}>
            <div className="space-y-3">
              {([["product", "Product name"], ["audience", "Audience"], ["tone", "Tone"], ["value_proposition", "Value proposition"]] as const).map(([k, l]) => (
                <div key={k}><label className="label" htmlFor={`v-${k}`}>{l}</label>
                  <input id={`v-${k}`} className="input" value={voice[k]} onChange={(e) => setVoice({ ...voice, [k]: e.target.value })} /></div>))}
              <div><label className="label" htmlFor="v-banned">Banned words (comma separated)</label>
                <input id="v-banned" className="input" value={voice.banned_words.join(", ")} onChange={(e) => setVoice({ ...voice, banned_words: list(e.target.value) })} /></div>
              <div><label className="label" htmlFor="v-must">Must include (comma separated)</label>
                <input id="v-must" className="input" value={voice.must_include.join(", ")} onChange={(e) => setVoice({ ...voice, must_include: list(e.target.value) })} /></div>
            </div>
          </Panel>
        </div>

        <div className="space-y-4">
          {action.error && <ErrorState error={action.error} />}
          {!copy ? (
            <Panel><EmptyState title="No copy yet">Write a brief, check the brand voice, then generate. The Creative Agent returns five hooks, three headlines, three CTAs, two ad versions and landing page copy.</EmptyState></Panel>
          ) : (
            <>
              <div className={clsx("rounded-panel border p-4 text-sm", issues.length ? "border-warn/40 bg-warn/5" : "border-good/40 bg-good/5")} role="status">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-medium">{issues.length ? `${issues.length} thing${issues.length > 1 ? "s" : ""} to fix before using this copy` : "Copy follows the brand voice rules"}</span>
                  {serverCheck && <Badge tone={serverCheck.compliant ? "good" : "warn"}>agent output {serverCheck.compliant ? "passed" : "failed"} the server check</Badge>}
                  <AgentMark label="Drafted by the Creative Agent, edited by you" />
                </div>
                {issues.length > 0 && <ul className="mt-2 list-disc pl-5 text-ink-muted">{issues.map((i) => <li key={i}>{i}</li>)}</ul>}
              </div>
              <Panel title="Ad copy comparison">
                <div className="grid gap-4 md:grid-cols-2">
                  {copy.ad_copies.map((a, i) => (
                    <div key={i} className="space-y-2">
                      <p className="text-sm text-ink-muted">Version {String.fromCharCode(65 + i)}</p>
                      <AdPreview product={voice.product} {...a} />
                      <input className="input" aria-label={`Version ${i + 1} headline`} value={a.headline}
                        onChange={(e) => setCopy({ ...copy, ad_copies: copy.ad_copies.map((x, j) => j === i ? { ...x, headline: e.target.value } : x) })} />
                      <textarea className="input" rows={3} aria-label={`Version ${i + 1} body`} value={a.body}
                        onChange={(e) => setCopy({ ...copy, ad_copies: copy.ad_copies.map((x, j) => j === i ? { ...x, body: e.target.value } : x) })} />
                      <input className="input" aria-label={`Version ${i + 1} CTA`} value={a.cta}
                        onChange={(e) => setCopy({ ...copy, ad_copies: copy.ad_copies.map((x, j) => j === i ? { ...x, cta: e.target.value } : x) })} />
                      <p className="num text-xs text-ink-faint">{a.headline.length} / 60 headline, {a.body.length} body characters</p>
                    </div>))}
                </div>
              </Panel>
              <Panel title="Hooks, headlines and calls to action" action={<Button variant="ghost" onClick={() => {
                void navigator.clipboard?.writeText(JSON.stringify(copy, null, 2)); setToast("Copied all copy as JSON"); }}>
                <Copy className="h-4 w-4" aria-hidden />Copy all</Button>}>
                <div className="grid gap-6 lg:grid-cols-2">
                  <ListEditor label="Hooks" items={copy.hooks} onChange={(v) => setCopy({ ...copy, hooks: v })} />
                  <div className="space-y-6">
                    <ListEditor label="Headlines" max={60} items={copy.headlines} onChange={(v) => setCopy({ ...copy, headlines: v })} />
                    <ListEditor label="Calls to action" max={25} items={copy.ctas} onChange={(v) => setCopy({ ...copy, ctas: v })} />
                  </div>
                </div>
              </Panel>
              <Panel title="Landing page copy">
                <div className="grid gap-4 lg:grid-cols-2">
                  <div className="space-y-3">
                    <input className="input" aria-label="Landing headline" value={copy.landing_page.headline}
                      onChange={(e) => setCopy({ ...copy, landing_page: { ...copy.landing_page, headline: e.target.value } })} />
                    <textarea className="input" rows={2} aria-label="Landing subheadline" value={copy.landing_page.subheadline}
                      onChange={(e) => setCopy({ ...copy, landing_page: { ...copy.landing_page, subheadline: e.target.value } })} />
                    <ListEditor label="Bullets" items={copy.landing_page.bullets}
                      onChange={(v) => setCopy({ ...copy, landing_page: { ...copy.landing_page, bullets: v } })} />
                  </div>
                  <div className="rounded-panel border border-line bg-navy-deep p-6">
                    <p className="text-xl font-semibold">{copy.landing_page.headline}</p>
                    <p className="mt-2 text-ink-muted">{copy.landing_page.subheadline}</p>
                    <ul className="mt-4 space-y-1.5 text-sm">{copy.landing_page.bullets.map((b) => <li key={b} className="flex gap-2"><span className="text-good">✓</span>{b}</li>)}</ul>
                    <span className="mt-5 inline-block rounded-control bg-signal px-4 py-2 text-sm font-medium text-white">{copy.landing_page.cta}</span>
                  </div>
                </div>
              </Panel>
              <Panel title="Messaging suggestions">
                <ul className="list-disc space-y-1 pl-5 text-sm text-ink-muted">{copy.messaging_improvements.map((m) => <li key={m}>{m}</li>)}</ul>
              </Panel>
            </>
          )}
        </div>
      </div>
      {toast && <Toast message={toast} onClose={() => setToast(null)} />}
    </>
  );
}

function AdPreview({ product, headline, body, cta }: { product: string; headline: string; body: string; cta: string }) {
  return (
    <div className="rounded-panel border border-line bg-navy-deep p-4" aria-label="Ad preview">
      <div className="flex items-center gap-2 text-xs text-ink-faint">
        <span className="flex h-6 w-6 items-center justify-center rounded-full bg-panel-raised text-ink">{product.slice(0, 1)}</span>
        {product}, sponsored
      </div>
      <p className="mt-3 font-medium">{headline}</p>
      <p className="mt-1 text-sm text-ink-muted">{body}</p>
      <span className="mt-3 inline-block rounded-control border border-line-strong px-3 py-1.5 text-xs">{cta}</span>
    </div>
  );
}
