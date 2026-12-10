export type KpiKey = "ctr" | "cpc" | "cpl" | "conversion_rate" | "roas";
export type Kpis = Record<KpiKey, number | null>;
export interface Totals {
  impressions: number; clicks: number; spend: number; leads: number; conversions: number; revenue: number;
}
export interface Page<T> { items: T[]; total: number; page: number; page_size: number }

export interface Campaign {
  id: string; external_id: string; name: string; channel: string; objective: string; status: string;
  start_date: string | null; end_date: string | null; is_synthetic: boolean; source: string; created_at: string;
  totals?: Totals | null; kpis?: Kpis | null;
  funnel?: { click_to_lead_rate: number | null; lead_to_conversion_rate: number | null } | null;
}
export interface DailyMetric extends Totals, Partial<Kpis> { date: string }
export interface CampaignDetail extends Campaign { daily: DailyMetric[] }

export interface Overview {
  totals: Totals; kpis: Kpis; campaign_count: number; includes_synthetic_data: boolean;
  date_range: { start: string; end: string } | null;
  channels: { channel: string; campaigns: number; totals: Totals; kpis: Kpis }[];
  daily: { date: string; spend: number; revenue: number; clicks: number; conversions: number; leads: number;
           ctr: number | null; conversion_rate: number | null; roas: number | null }[];
}

export interface AgentRun {
  id: string; agent_name: string; status: string; provider: string; model: string | null;
  prompt_version: string | null; autonomy_level: number; campaign_id: string | null;
  input_summary: string | null; output_summary: string | null; error: string | null;
  duration_ms: number | null; created_at: string; finished_at: string | null;
}
export interface AgentRunDetail extends AgentRun {
  input: Record<string, unknown> | null; output: Record<string, unknown> | null;
  logs: { t_ms: number; level: string; message: string; data?: Record<string, unknown> }[];
}
export interface AgentInfo {
  name: string; description: string; prompt: string; output_schema: string; status: string;
  last_run: AgentRun | null; run_counts: Record<string, number>;
}

export interface Evidence {
  campaign_external_id: string | null; metric: string; value: number; date?: string | null; context?: string | null;
}
export interface Hypothesis {
  id: string; campaign_id: string | null; agent_run_id: string | null; title: string; problem: string;
  evidence: Evidence[]; proposed_change: string;
  expected_impact: { kpi: string; relative_lift_low_pct: number; relative_lift_high_pct: number;
                     uncertainty_note: string; cost_rationale?: string };
  estimated_cost: "low" | "medium" | "high"; confidence: number; primary_kpi: string; validation_method: string;
  impact_score: number; confidence_score: number; ease_score: number; priority_score: number;
  status: string; reviewer_note: string | null; lessons_used: string[]; created_at: string;
}

export interface Variant { id: string; name: string; is_control: boolean; content: Record<string, string>; source: string }
export interface ExperimentStats {
  method: string; alpha: number; mde_relative_pct: number;
  control: { visitors: number; conversions: number; rate_pct: number };
  variant: { visitors: number; conversions: number; rate_pct: number };
  absolute_diff_pct_points: number; relative_lift_pct: number | null; ci_95_absolute_pct: [number, number];
  z_score: number; p_value: number; prob_variant_better: number; required_sample_size_per_arm: number | null;
  adequately_powered: boolean; statistically_significant: boolean;
  decision: "supported" | "not_supported" | "inconclusive"; reason: string;
}
export interface Experiment {
  id: string; hypothesis_id: string | null; campaign_id: string | null; name: string; status: string;
  primary_kpi: string; approved_at: string | null; approved_by: string | null; created_by: string;
  simulation_config: Record<string, unknown>;
  evaluation: (Record<string, unknown> & { stats: ExperimentStats; summary: string; recommendation: string;
                lesson_id?: string }) | null;
  created_at: string; variants: Variant[];
  results: { variant_id: string; visitors: number; conversions: number; conversion_rate: number;
             is_simulated: boolean; simulation_seed: number | null }[];
  hypothesis_title: string | null;
}

export interface Lesson {
  id: string; title: string; content: string; lesson_type: string; tags: string[]; channel: string | null;
  kpi: string | null; source: string; experiment_id: string | null; hypothesis_id: string | null;
  outcome: Record<string, unknown> | null; times_retrieved: number; created_at: string; relevance?: number;
}

export interface BrandVoice {
  tone: string; audience: string; product: string; value_proposition: string;
  banned_words: string[]; must_include: string[]; reading_level: string;
}
export interface Creative {
  hooks: string[]; headlines: string[]; ctas: string[];
  ad_copies: { headline: string; body: string; cta: string }[];
  landing_page: { headline: string; subheadline: string; bullets: string[]; cta: string };
  messaging_improvements: string[];
}
export interface Autonomy {
  level: 1 | 2 | 3; emergency_stop: boolean; max_auto_experiments_per_day: number;
  max_simulated_visitors_per_variant: number; allowed_auto_actions: string[]; brand_voice: Partial<BrandVoice>;
  level_descriptions: Record<string, string>; llm_provider: string; llm_model: string | null;
}
export interface UploadReport {
  rows_received: number; rows_imported: number; rows_rejected: number; campaigns_created: number;
  campaigns_updated: number; errors: { line: number; error: string }[]; warnings: string[];
}
