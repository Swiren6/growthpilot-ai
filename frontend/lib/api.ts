/** Typed client. All calls go to the Next.js proxy at /api/*, which forwards
 * to the FastAPI backend server-side; no secrets ever reach the browser. */
import type {
  AgentInfo, AgentRun, AgentRunDetail, Autonomy, BrandVoice, Campaign, CampaignDetail, Creative, Experiment,
  Hypothesis, Lesson, Overview, Page, UploadReport,
} from "@/types";

export class ApiError extends Error {
  constructor(public status: number, public code: string, message: string, public details?: unknown) {
    super(message);
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`/api${path}`, {
      ...init,
      headers: init?.body instanceof FormData ? init.headers : { "Content-Type": "application/json", ...init?.headers },
      cache: "no-store",
    });
  } catch {
    throw new ApiError(0, "network_error", "Can't reach the GrowthPilot API. Check that the backend is running.");
  }
  if (res.status === 204) return undefined as T;
  const body = await res.json().catch(() => null);
  if (!res.ok) {
    const e = body?.error;
    throw new ApiError(res.status, e?.code ?? "http_error", e?.message ?? `Request failed (${res.status})`, e?.details);
  }
  return body as T;
}

const post = <T,>(path: string, data?: unknown) =>
  request<T>(path, { method: "POST", body: data === undefined ? "{}" : JSON.stringify(data) });

export const api = {
  health: () => request<{ status: string; database: string; llm_provider: string }>("/health"),
  overview: () => request<Overview>("/analytics/overview"),
  campaigns: (q = "") => request<Page<Campaign>>(`/campaigns${q}`),
  channels: () => request<string[]>("/campaigns/channels"),
  campaign: (id: string) => request<CampaignDetail>(`/campaigns/${id}`),
  deleteCampaign: (id: string) => request<void>(`/campaigns/${id}`, { method: "DELETE" }),
  upload: (file: File) => {
    const fd = new FormData();
    fd.append("file", file);
    return request<UploadReport>("/campaigns/upload", { method: "POST", body: fd });
  },
  agents: () => request<{ agents: AgentInfo[]; provider: string; model: string }>("/agents"),
  runs: (q = "") => request<Page<AgentRun>>(`/agents/runs${q}`),
  run: (id: string) => request<AgentRunDetail>(`/agents/runs/${id}`),
  analyze: () => post<{ run: AgentRun; output: Record<string, unknown> }>("/agents/analyze"),
  hypothesize: () => post<{ run: AgentRun; output: Record<string, unknown> }>("/agents/hypothesize"),
  creative: (body: { brief: string; brand_voice?: BrandVoice; campaign_id?: string; hypothesis_id?: string }) =>
    post<{ run: AgentRun; output: { creative: Creative; compliance: { compliant: boolean;
      issues: { field: string; issue: string }[]; warnings: { field: string; issue: string }[] } } }>(
      "/agents/creative", body),
  pipeline: () => post<{ autonomy_level: number; experiment_id: string | null;
    steps: { step: string; status: string; summary?: string }[] }>("/agents/pipeline"),
  hypotheses: (q = "") => request<Page<Hypothesis>>(`/hypotheses${q}`),
  approveHypothesis: (id: string, note?: string) =>
    post<{ hypothesis: Hypothesis; experiment_id: string | null }>(`/hypotheses/${id}/approve`, { note }),
  rejectHypothesis: (id: string, note?: string) => post<Hypothesis>(`/hypotheses/${id}/reject`, { note }),
  experiments: (q = "") => request<Page<Experiment>>(`/experiments${q}`),
  experiment: (id: string) => request<Experiment>(`/experiments/${id}`),
  editVariant: (eid: string, vid: string, content: Record<string, string>) =>
    request<Experiment>(`/experiments/${eid}/variants/${vid}`, { method: "PATCH", body: JSON.stringify({ content }) }),
  approveExperiment: (id: string) => post<Experiment>(`/experiments/${id}/approve`),
  cancelExperiment: (id: string) => post<Experiment>(`/experiments/${id}/cancel`),
  simulate: (id: string, body: { visitors_per_variant?: number; seed?: number } = {}) =>
    post<Experiment>(`/experiments/${id}/simulate`, body),
  evaluate: (id: string) => post<Experiment>(`/experiments/${id}/evaluate`),
  lessons: (q = "") => request<Page<Lesson> & { counts_by_type: Record<string, number> }>(`/knowledge/lessons${q}`),
  searchLessons: (q: string) => request<{ results: Lesson[] }>(`/knowledge/search?q=${encodeURIComponent(q)}`),
  addLesson: (body: { title: string; content: string; lesson_type: string; tags: string[]; channel?: string;
    kpi?: string }) => post<Lesson>("/knowledge/lessons", body),
  autonomy: () => request<Autonomy>("/settings/autonomy"),
  updateAutonomy: (body: Partial<Omit<Autonomy, "brand_voice">> & { brand_voice?: BrandVoice }) =>
    request<Autonomy>("/settings/autonomy", { method: "PUT", body: JSON.stringify(body) }),
  emergencyStop: (active: boolean) => post<Autonomy>("/settings/emergency-stop", { active }),
  auditLogs: (q = "") => request<Page<{ id: string; actor: string; action: string; outcome: string;
    entity_type: string | null; details: Record<string, unknown> | null; created_at: string }>>(`/audit-logs${q}`),
  runEvals: () => post<EvalReport>("/evals/run"),
  latestEvals: () => request<EvalReport & { available: boolean }>("/evals/latest"),
};

export interface EvalReport {
  executed_at: string; provider: string; model: string; total: number; passed: number; failed: number;
  categories: Record<string, { passed: number; failed: number }>;
  results: { test_name: string; category: string; passed: boolean; executed_at: string;
             failure_explanation: string | null }[];
}
